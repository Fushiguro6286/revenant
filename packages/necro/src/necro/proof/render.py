"""Render the Proof of Life pytest package for a recipe (POL-1.1, POL-4.3).

All captured data (held-out requests, rules, schemas) is written to `data.json`, never
interpolated into Python source. The only values that reach rendered code are requirement
ids and sample indices, both emitted through `lit()`. Output is deterministic.
"""

import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import quote

import jinja2

from necro.codegen.render import make_env
from necro.contracts.capture import HttpEvent, JsonBody
from necro.contracts.grave import Endpoint, GraveModel, MessageType
from necro.seance.label import is_reconstructed

_STATIC = ("conftest.py", "support.py")
#: Requests that reach the cloud: from the device itself or from its companion app. The
#: generated server answers both, so both are replayed.
_REQUEST_DIRECTIONS = ("device->cloud", "app->cloud")


def _env() -> jinja2.Environment:
    env = make_env()
    env.loader = jinja2.PackageLoader("necro.proof", "templates")
    return env


def _template_regex(template: str) -> re.Pattern[str]:
    parts = re.split(r"(\{[^{}/]+\})", template)
    out = "".join(
        f"(?P<p{i}>[^/]+)" if p.startswith("{") and p.endswith("}") else re.escape(p)
        for i, p in enumerate(parts)
    )
    return re.compile(f"^{out}$")


def _match_endpoint(
    endpoints: list[Endpoint], method: str, path: str
) -> tuple[Endpoint, dict[str, str]] | None:
    for ep in endpoints:
        if ep.transport != "http" or (ep.method or "POST").upper() != method.upper():
            continue
        parts = re.split(r"(\{[^{}/]+\})", ep.template)
        names = [p[1:-1] for p in parts if p.startswith("{") and p.endswith("}")]
        m = _template_regex(ep.template).match(path)
        if m:
            return ep, {n: m.group(f"p{parts.index('{' + n + '}')}") for n in names}
    return None


def _match_type(types: list[MessageType], endpoint_id: str, body: Any) -> MessageType | None:
    keys = sorted(body) if isinstance(body, dict) else []
    for mt in types:
        if (
            mt.endpoint_id == endpoint_id
            and mt.direction in _REQUEST_DIRECTIONS
            and sorted(mt.key_set) == keys
        ):
            return mt
    return None


def _json(body: Any) -> Any:
    return body.value if isinstance(body, JsonBody) else None


def _pairs(heldout: Iterable[Any]) -> list[tuple[HttpEvent, HttpEvent]]:
    requests: list[HttpEvent] = []
    responses: dict[str, HttpEvent] = {}
    for ev in heldout:
        if not isinstance(ev, HttpEvent):
            continue
        if ev.http.method is not None and ev.http.path is not None:
            requests.append(ev)
        elif ev.http.status is not None:
            responses[ev.http.pair_id] = ev
    requests.sort(key=lambda e: (e.ts, e.id))
    return [(r, responses[r.http.pair_id]) for r in requests if r.http.pair_id in responses]


def build_data(
    grave: GraveModel, heldout: Iterable[Any], epitaph_ids: Mapping[str, str]
) -> dict[str, Any]:
    """Assemble the JSON document the rendered properties read (sorted, deterministic)."""
    endpoints = sorted(grave.endpoints, key=lambda e: e.id)
    mts = sorted(grave.message_types, key=lambda m: m.id)
    by_id = {m.id: m for m in mts}
    rules = {r.request_type: r for r in sorted(grave.response_rules, key=lambda r: r.request_type)}
    history: list[dict[str, Any]] = []
    samples: dict[str, list[int]] = {}
    for req, resp in _pairs(heldout):
        assert req.http.method is not None and req.http.path is not None
        hit = _match_endpoint(endpoints, req.http.method, req.http.path)
        body = _json(req.http.body)
        mt = _match_type(mts, hit[0].id, body) if hit else None
        status = resp.http.status
        assert status is not None
        entry = {
            "type": mt.id if mt else None,
            "method": req.http.method.upper(),
            "path": req.http.path,
            "path_params": hit[1] if hit else {},
            "state_key": ",".join(f"{k}={v}" for k, v in sorted((hit[1] if hit else {}).items()))
            or "_",
            "query": {k: list(v) for k, v in sorted(req.http.query.items())},
            "headers": dict(sorted(req.http.headers.items())),
            "body": body,
            "status": status,
        }
        if mt is not None and mt.id in rules and mt.id in epitaph_ids:
            samples.setdefault(mt.id, []).append(len(history))
        history.append(entry)
    types: list[dict[str, Any]] = []
    for type_id in sorted(samples):
        rule = rules[type_id]
        types.append(
            {
                "id": type_id,
                "requirement": epitaph_ids[type_id],
                "response_schema": by_id[rule.response_type].body_schema,
                "rules": [
                    f.model_dump(mode="json", exclude={"provenance"})
                    for f in sorted(rule.fields, key=lambda f: f.path)
                ],
                "samples": samples[type_id],
            }
        )
    state_vars = [
        {
            "name": v.name,
            "set_by": [
                {"message_type": r.message_type, "path": r.path}
                for r in sorted(v.set_by, key=lambda r: (r.message_type, r.path))
            ],
        }
        for v in sorted(grave.state_vars, key=lambda v: v.name)
    ]
    commands = _commands(endpoints, mts, rules, epitaph_ids, history)
    return {"commands": commands, "history": history, "state_vars": state_vars, "types": types}


def _commands(
    endpoints: list[Endpoint],
    mts: list[MessageType],
    rules: Mapping[str, Any],
    epitaph_ids: Mapping[str, str],
    history: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """One stateful command per HTTP request type that has a response rule (POL-2.1)."""
    by_endpoint = {e.id: e for e in endpoints if e.transport == "http"}
    out: list[dict[str, Any]] = []
    for mt in mts:
        ep = by_endpoint.get(mt.endpoint_id)
        if ep is None or mt.direction not in _REQUEST_DIRECTIONS or mt.id not in rules:
            continue
        names = re.findall(r"\{([^{}/]+)\}", ep.template)
        seen: dict[str, str] = next((h["path_params"] for h in history if h["type"] == mt.id), {})
        params = {n: str(seen.get(n, "dev1")) for n in names}
        path = ep.template
        for n in names:
            path = path.replace("{" + n + "}", quote(params[n], safe=""))
        out.append(
            {
                "type": mt.id,
                "requirement": epitaph_ids.get(mt.id),
                "method": (ep.method or "POST").upper(),
                "path": path,
                "path_params": params,
                "state_key": ",".join(f"{k}={v}" for k, v in sorted(params.items())) or "_",
                "schema": mt.body_schema,
                "rules": [
                    f.model_dump(mode="json", exclude={"provenance"})
                    for f in sorted(rules[mt.id].fields, key=lambda f: f.path)
                ],
            }
        )
    return out


def render(
    grave: GraveModel,
    heldout: Iterable[Any],
    epitaph_ids: Mapping[str, str],
    out_dir: Path,
) -> list[Path]:
    """Write the proof/ pytest package into `out_dir`; returns the files in sorted order.

    One replay property is emitted per held-out request type that has a response rule and an
    Epitaph requirement id. A type without held-out traffic is left unproven (no test).
    """
    env = _env()
    data = build_data(grave, heldout, epitaph_ids)
    outputs: dict[str, str] = {name: env.get_template(f"{name}.j2").render() for name in _STATIC}
    outputs["data.json"] = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    if data["types"]:
        outputs["test_replay.py"] = env.get_template("test_replay.py.j2").render(
            types=data["types"]
        )
    if data["commands"]:
        outputs["test_stateful.py"] = env.get_template("test_stateful.py.j2").render(
            commands=data["commands"],
            requirements=sorted({c["requirement"] for c in data["commands"] if c["requirement"]}),
        )
    command_reqs = sorted({c["requirement"] for c in data["commands"] if c["requirement"]})
    if is_reconstructed(grave) and data["commands"] and command_reqs:  # SEA-3.1
        outputs["test_progress.py"] = env.get_template("test_progress.py.j2").render(
            requirements=command_reqs
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name in sorted(outputs):
        target = out_dir / name
        target.write_bytes(outputs[name].encode("utf-8"))
        written.append(target)
    return written
