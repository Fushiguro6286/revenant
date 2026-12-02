"""Task 3.1: the rendered Hypothesis RuleBasedStateMachine (POL-2.1, POL-2.2).

Written ahead of the implementation. `necro.proof.render` must also emit `test_stateful.py`
whenever the Grave Model has request types with response rules on HTTP endpoints, and
`support.schema_strategy(schema)` must draw values that respect enums and ranges.

**Validates: Requirements POL-2.1, POL-2.2**
"""

import importlib.util
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from necro.codegen import generate
from necro.contracts.grave import GraveModel
from necro.proof import render

IDS = {"mt_cmd": "REQ-CMD-1", "mt_hb": "REQ-HB-1"}
CMD_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "nonce": {"type": "integer"},
        "power": {"type": "string", "enum": ["on", "off"]},
        "level": {"type": "integer", "minimum": 5, "maximum": 9},
        "ratio": {"type": "number", "minimum": 0.5, "maximum": 1.5},
    },
    "required": ["nonce", "power", "level", "ratio"],
}


def _prov() -> dict[str, Any]:
    return {"event_ids": ["e000001"], "confidence": 1.0, "source": "observed"}


def _mt(mt_id: str, ep: str, direction: str, props: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": mt_id,
        "endpoint_id": ep,
        "direction": direction,
        "key_set": sorted(props),
        "body_schema": {"type": "object", "properties": props, "required": sorted(props)},
        "sample_count": 3,
        "provenance": _prov(),
    }


def _grave(powers: list[str] | None = None, lo: int = 5, hi: int = 9) -> GraveModel:
    powers = powers or ["on", "off"]
    cmd_props = {
        **CMD_SCHEMA["properties"],
        "power": {"type": "string", "enum": powers},
        "level": {"type": "integer", "minimum": lo, "maximum": hi},
    }

    def ep(i: str, t: str) -> dict[str, Any]:
        return {
            "id": i,
            "transport": "http",
            "template": t,
            "method": "POST",
            "params": ["serial"],
            "provenance": _prov(),
        }

    return GraveModel.model_validate(
        {
            "grave_version": 1,
            "device": {"vendor": "synthetic", "model": "m1", "label": "Synthetic"},
            "mode": "pre-mortem",
            "transports": ["http"],
            "endpoints": [
                ep("ep_cmd", "/v1/devices/{serial}/cmd"),
                ep("ep_hb", "/v1/devices/{serial}/heartbeat"),
            ],
            "message_types": [
                {**_mt("mt_cmd", "ep_cmd", "device->cloud", cmd_props)},
                _mt("mt_ack", "ep_cmd", "cloud->device", {"nonce": {"type": "integer"}}),
                _mt("mt_hb", "ep_hb", "device->cloud", {"seq": {"type": "integer"}}),
                _mt(
                    "mt_hb_resp",
                    "ep_hb",
                    "cloud->device",
                    {"seq": {"type": "integer"}, "power": {"type": "string"}},
                ),
            ],
            "response_rules": [
                {
                    "request_type": "mt_cmd",
                    "response_type": "mt_ack",
                    "fields": [
                        {
                            "kind": "echo",
                            "path": "body.nonce",
                            "source": "request.body.nonce",
                            "provenance": _prov(),
                        }
                    ],
                },
                {
                    "request_type": "mt_hb",
                    "response_type": "mt_hb_resp",
                    "fields": [
                        {
                            "kind": "echo",
                            "path": "body.seq",
                            "source": "request.body.seq",
                            "provenance": _prov(),
                        },
                        {
                            "kind": "state",
                            "path": "body.power",
                            "var": "power",
                            "provenance": _prov(),
                        },
                    ],
                },
            ],
            "state_vars": [
                {
                    "name": "power",
                    "json_type": "string",
                    "values_seen": powers,
                    "set_by": [{"message_type": "mt_cmd", "path": "body.power"}],
                    "reported_by": [{"message_type": "mt_hb_resp", "path": "body.power"}],
                    "provenance": _prov(),
                }
            ],
            "timing": {},
            "split": {
                "train_events": 3,
                "heldout_events": 0,
                "heldout_from": "2025-01-01T00:00:00Z",
            },
        }
    )


def _recipe(root: Path) -> Path:
    grave = _grave()
    generate(grave, root / "server")
    render(grave, [], IDS, root / "proof")
    return root


def _run(recipe: Path) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "HYPOTHESIS_PROFILE": "dev", "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("PYTEST_ADDOPTS", None)
    return subprocess.run(  # noqa: S603 - fixed argv
        [sys.executable, "-m", "pytest", "proof", "-p", "no:cacheprovider", "-q"],
        cwd=recipe,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def _patch(recipe: Path, old: str, new: str) -> None:
    app = recipe / "server" / "app.py"
    text = app.read_text(encoding="utf-8")
    assert old in text
    app.write_text(text.replace(old, new), encoding="utf-8")


def test_render_emits_stateful_machine_deterministically() -> None:
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        _recipe(Path(a))
        _recipe(Path(b))
        fa = (Path(a) / "proof" / "test_stateful.py").read_bytes()
        assert fa == (Path(b) / "proof" / "test_stateful.py").read_bytes()
        text = fa.decode("utf-8")
        assert "RuleBasedStateMachine" in text
        assert "REQ-CMD-1" in text and "REQ-HB-1" in text
        assert "def send_0" in text and "def send_1" in text


def test_no_stateful_machine_without_commands() -> None:
    grave = _grave().model_copy(update={"response_rules": []})
    with tempfile.TemporaryDirectory() as d:
        files = render(grave, [], IDS, Path(d))
        assert "test_stateful.py" not in {f.name for f in files}


def test_faithful_server_passes_stateful_machine() -> None:
    with tempfile.TemporaryDirectory() as d:
        result = _run(_recipe(Path(d)))
        assert result.returncode == 0, result.stdout + result.stderr
        assert "passed" in result.stdout


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("_get(req_body, ['nonce'])", "-1", "echo"),
        ("    status = 200\n", "    status = 500\n", "5xx"),
        ("    status = 200\n", "    status = 200\n    time.sleep(0.25)\n", "200 ms"),
        ("state.get('power')", "'off'", "state"),
    ],
    ids=["drop-nonce-echo", "server-error", "slow", "stale-state"],
)
def test_stateful_machine_catches_broken_server(old: str, new: str, expected: str) -> None:
    with tempfile.TemporaryDirectory() as d:
        recipe = _recipe(Path(d))
        _patch(recipe, old, new)
        result = _run(recipe)
        assert result.returncode != 0
        assert expected in result.stdout


def _support() -> ModuleType:
    d = tempfile.mkdtemp()
    render(_grave(), [], IDS, Path(d))
    spec = importlib.util.spec_from_file_location("rendered_support", Path(d) / "support.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SUPPORT = _support()


@pytest.mark.prop("PROP-POL-1")
@settings(deadline=None, max_examples=50)
@given(body=SUPPORT.schema_strategy(CMD_SCHEMA))
def test_generated_commands_respect_enums_and_ranges(body: dict[str, Any]) -> None:
    """For any schema, every drawn command is valid: enums and ranges are respected."""
    assert set(body) == set(CMD_SCHEMA["properties"])
    assert isinstance(body["nonce"], int) and not isinstance(body["nonce"], bool)
    assert body["power"] in ("on", "off")
    assert 5 <= body["level"] <= 9
    assert 0.5 <= body["ratio"] <= 1.5


@pytest.mark.prop("PROP-POL-1")
@settings(deadline=None, max_examples=30)
@given(
    data=st.data(),
    lo=st.integers(-50, 50),
    span=st.integers(0, 20),
    options=st.lists(st.text(alphabet="abc", min_size=1, max_size=3), min_size=1, max_size=4),
)
def test_integer_ranges_and_enums_hold_for_any_bounds(
    data: st.DataObject, lo: int, span: int, options: list[str]
) -> None:
    """For any bounds and enum, drawn integers stay in range and drawn strings in the enum."""
    schema = {
        "type": "object",
        "properties": {
            "n": {"type": "integer", "minimum": lo, "maximum": lo + span},
            "e": {"enum": options},
        },
    }
    body = data.draw(SUPPORT.schema_strategy(schema))
    assert lo <= body["n"] <= lo + span
    assert body["e"] in options


@pytest.mark.prop("PROP-POL-1")
@settings(deadline=None, max_examples=5)
@given(
    powers=st.lists(
        st.text(alphabet="abcdefgh", min_size=1, max_size=5), min_size=1, max_size=3, unique=True
    ),
    lo=st.integers(-20, 20),
    span=st.integers(0, 10),
)
def test_faithful_server_passes_stateful_machine_for_any_model(
    powers: list[str], lo: int, span: int
) -> None:
    """For any valid Grave Model, the generated server passes the stateful machine."""
    grave = _grave(powers, lo, lo + span)
    with tempfile.TemporaryDirectory() as d:
        recipe = Path(d)
        generate(grave, recipe / "server")
        files = render(grave, [], IDS, recipe / "proof")
        assert "test_stateful.py" in {f.name for f in files}
        result = _run(recipe)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "passed" in result.stdout
