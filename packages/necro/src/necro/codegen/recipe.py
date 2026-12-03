"""Recipe packaging (GEN-4.1, GEN-4.2, GEN-2.3, GRD-3).

`package_recipe` writes `<recipes_root>/<vendor>-<model>/` deterministically. Compose is rendered
from a fixed template whose only variable parts are booleans, so no captured string can reach it;
captured strings in the README are collapsed to one line and escaped. Nothing here evaluates,
executes or shells out.
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from necro.codegen.ha import build_ha_plan
from necro.codegen.mqtt import build_mqtt_plan
from necro.codegen.power import recipe_power_files
from necro.codegen.render import generate, make_env
from necro.contracts.grave import GraveModel, UnknownRule
from necro.epitaph.render import render_epitaph
from necro.seance.label import is_reconstructed

_NON_SLUG = re.compile(r"[^a-z0-9]+")
_SPACE = re.compile(r"\s+")
_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]<>()#+!|~])")
_MAX_LINE = 200

_REQUIREMENTS = "fastapi>=0.110\nuvicorn>=0.29\npydantic>=2.9\naiomqtt>=2.0\n"
_MOSQUITTO_CONF = "listener 1883\nallow_anonymous true\n"
_PROOF_README = (
    "# Proof of Life\n\n"
    "No property tests have been generated for this recipe yet. `proof.json` records that the\n"
    "proof has not run; it does not claim the recipe is proven.\n"
)


@dataclass
class _ReadmePlan:
    label: str
    seance: bool
    mqtt: bool
    proof_note: str
    unknowns: list[str] = field(default_factory=list)


def _slug(text: str) -> str:
    return _NON_SLUG.sub("-", text.lower()).strip("-") or "device"


def _md(text: str) -> str:
    """One line of inert Markdown text from an untrusted string."""
    clean = "".join(c if c.isprintable() else " " for c in text)
    clean = _SPACE.sub(" ", clean).strip()[:_MAX_LINE]
    return _MD_SPECIAL.sub(r"\\\1", clean)


def _json(data: Any) -> bytes:
    return (json.dumps(data, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode("utf-8")


def _unknown_warnings(grave: GraveModel) -> list[str]:
    found: set[str] = set()
    for rr in grave.response_rules:
        for rule in rr.fields:
            if isinstance(rule, UnknownRule):
                found.add(f"`{_md(rr.request_type)}` response field `{_md(rule.path)}`: no rule")
    for u in grave.unknowns:
        found.add(f"`{_md(u.message_type)}` field `{_md(u.path)}`: {_md(u.reason)}")
    return sorted(found)


PROOF_NOT_RUN = "not run yet (placeholder)"


def render_readme(grave: GraveModel, proof_note: str) -> str:
    """The owner-facing README. `proof_note` is one line describing the proof state."""
    plan = _ReadmePlan(
        label=_md(grave.device.label),
        seance=is_reconstructed(grave),
        mqtt=bool(build_mqtt_plan(grave).endpoints),
        proof_note=_md(proof_note),
        unknowns=_unknown_warnings(grave),
    )
    return make_env().get_template("README.md.j2").render(plan=plan)


def package_recipe(grave: GraveModel, recipes_root: Path, *, epitaph: str | None = None) -> Path:
    """Write the recipe folder for `grave` and return its path.

    `epitaph` defaults to the deterministic rendering of the Grave Model. `proof/` and
    `proof.json` are honest placeholders until the proof harness writes real ones.
    """
    recipe_id = f"{_slug(grave.device.vendor)}-{_slug(grave.device.model)}"
    root = recipes_root / recipe_id
    server_dir = root / "server"
    (root / "proof").mkdir(parents=True, exist_ok=True)
    generate(grave, server_dir)

    mqtt = bool(build_mqtt_plan(grave).endpoints)
    ha = build_ha_plan(grave) is not None
    seance = is_reconstructed(grave)
    env = make_env()

    files: dict[Path, bytes] = {
        root / "grave.json": _json(grave.model_dump(mode="json")),
        root / "epitaph.md": (
            epitaph if epitaph is not None else render_epitaph(grave, grave.semantics)
        ).encode("utf-8"),
        root / "docker-compose.yml": env.get_template("docker-compose.yml.j2")
        .render(plan={"mqtt": mqtt, "ha": ha and mqtt})
        .encode("utf-8"),
        root / "proof" / "README.md": _PROOF_README.encode("utf-8"),
        root / "proof.json": _json(
            {
                "proof_version": 1,
                "recipe_id": recipe_id,
                "status": "not-run",
                "confidence": "seance-reconstructed" if seance else "unproven",
            }
        ),
        server_dir / "Dockerfile": env.get_template("Dockerfile.j2").render().encode("utf-8"),
        server_dir / "requirements.txt": _REQUIREMENTS.encode("utf-8"),
    }
    if mqtt:
        files[root / "mosquitto.conf"] = _MOSQUITTO_CONF.encode("utf-8")
    for rel, data in recipe_power_files(recipe_id, grave.device.label, seance=seance).items():
        files[root / rel] = data
    files[root / "README.md"] = render_readme(grave, PROOF_NOT_RUN).encode()
    for path in sorted(files):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(files[path])  # bytes: no newline translation
    return root
