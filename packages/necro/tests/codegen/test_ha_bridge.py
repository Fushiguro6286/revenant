"""GEN-3.1 / GEN-3.2 for the Home Assistant bridge. Spec: necromancer-codegen (task 5).

Assumed contract of generated `ha_bridge.py` (no broker needed):
`discovery_messages(device_id) -> [(topic, payload, retain)]`,
`state_messages(device_id, state) -> [(topic, payload, retain)]`,
`handle_command(topic, payload) -> [(device_topic, payload)]`,
`register(device_key) -> device_id`, and `sync(states, announced, last)`.

**Validates: Requirements GEN-3.1, GEN-3.2, GEN-1.4, GEN-2.2**
"""

import ast
import importlib.util
import json
import tempfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from necro.contracts.grave import GraveModel


def _prov() -> dict[str, Any]:
    return {"event_ids": ["e1"], "confidence": 1.0, "source": "observed"}


def _grave(
    entity: str | None = "light",
    model: str = "specterbulb",
    label: str = "SpecterBulb",
    var: str = "power",
) -> GraveModel:
    cmd_schema = {"type": "object", "properties": {var: {"type": "boolean"}}}
    return GraveModel.model_validate(
        {
            "grave_version": 1,
            "device": {"vendor": "ghostcorp", "model": model, "label": label},
            "mode": "pre-mortem",
            "transports": ["mqtt"],
            "endpoints": [
                {
                    "id": "ep_up",
                    "transport": "mqtt",
                    "template": "gc/{serial}/up",
                    "params": ["serial"],
                    "provenance": _prov(),
                },
                {
                    "id": "ep_cmd",
                    "transport": "mqtt",
                    "template": "gc/{serial}/cmd",
                    "params": ["serial"],
                    "provenance": _prov(),
                },
            ],
            "message_types": [
                {
                    "id": "mt_up",
                    "endpoint_id": "ep_up",
                    "direction": "device->cloud",
                    "key_set": [var],
                    "body_schema": cmd_schema,
                    "sample_count": 1,
                    "provenance": _prov(),
                },
                {
                    "id": "mt_cmd",
                    "endpoint_id": "ep_cmd",
                    "direction": "cloud->device",
                    "key_set": [var],
                    "body_schema": cmd_schema,
                    "sample_count": 1,
                    "provenance": _prov(),
                },
            ],
            "response_rules": [],
            "state_vars": [
                {
                    "name": var,
                    "json_type": "boolean",
                    "values_seen": [True, False],
                    "set_by": [{"message_type": "mt_up", "path": f"payload.{var}"}],
                    "reported_by": [],
                    "provenance": _prov(),
                },
                {
                    "name": "level",
                    "json_type": "integer",
                    "values_seen": [1, 2],
                    "set_by": [{"message_type": "mt_up", "path": "payload.level"}],
                    "reported_by": [],
                    "provenance": _prov(),
                },
            ],
            "timing": {},
            "semantics": (
                {"source": "user", "ha_entity": entity, "units": {"level": "%"}} if entity else None
            ),
            "split": {
                "train_events": 1,
                "heldout_events": 0,
                "heldout_from": "2025-01-01T00:00:00Z",
            },
        }
    )


def _load(grave: GraveModel, out_dir: Path) -> ModuleType:
    from necro.codegen import generate

    generate(grave, out_dir)
    spec = importlib.util.spec_from_file_location(
        f"gen_ha_{abs(hash(str(out_dir)))}", out_dir / "ha_bridge.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ha(tmp_path_factory: pytest.TempPathFactory) -> ModuleType:
    return _load(_grave(), tmp_path_factory.mktemp("ha"))


def test_discovery_configs_are_retained_under_homeassistant_prefix(ha: ModuleType) -> None:
    dev = ha.register("serial=abc")
    msgs = ha.discovery_messages(dev)
    assert {m[0].split("/")[1] for m in msgs} == {"light", "sensor"}
    for topic, payload, retain in msgs:
        assert retain is True
        parts = topic.split("/")
        assert parts[0] == "homeassistant" and parts[-1] == "config" and len(parts) == 4
        cfg = json.loads(payload)
        assert cfg["unique_id"] == parts[2]
        assert cfg["state_topic"].startswith("revenant/")
    light = next(json.loads(p) for t, p, _ in msgs if "/light/" in t)
    assert light["command_topic"].endswith("/set")
    sensor = next(json.loads(p) for t, p, _ in msgs if "/sensor/" in t)
    assert "command_topic" not in sensor and sensor["unit_of_measurement"] == "%"


def test_command_topic_maps_to_device_command(ha: ModuleType) -> None:
    dev = ha.register("serial=abc")
    light = next(json.loads(p) for t, p, _ in ha.discovery_messages(dev) if "/light/" in t)
    out = ha.handle_command(light["command_topic"], b"ON")
    assert out == [("gc/abc/cmd", b'{"power": true}')]
    assert ha.handle_command(light["command_topic"], b"off") == [
        ("gc/abc/cmd", b'{"power": false}')
    ]
    assert ha.handle_command(light["command_topic"], b"garbage") == []
    assert ha.handle_command("revenant/x/unknown/power/set", b"ON") == []
    assert ha.handle_command("homeassistant/light/x/config", b"ON") == []


def test_state_topics_publish_from_the_state_store(ha: ModuleType) -> None:
    dev = ha.register("serial=abc")
    msgs = ha.state_messages(dev, {"power": True, "level": 7, "other": 1})
    by_suffix = {t.split("/")[-2]: (p, r) for t, p, r in msgs}
    assert by_suffix["power"][0] == b"ON" and by_suffix["level"][0] == b"7"
    announced: set[str] = set()
    last: dict[str, dict[str, Any]] = {}
    first = ha.sync({"serial=abc": {"power": False}}, announced, last)
    assert any(m[0].startswith("homeassistant/") for m in first)
    assert ha.sync({"serial=abc": {"power": False}}, announced, last) == []
    again = ha.sync({"serial=abc": {"power": True}}, announced, last)
    assert [m[1] for m in again] == [b"ON"]


def test_no_entity_means_no_bridge(tmp_path: Path) -> None:
    from necro.codegen import generate

    files = generate(_grave(entity=None), tmp_path)
    assert not (tmp_path / "ha_bridge.py").exists()
    assert all(f.name != "ha_bridge.py" for f in files)


def test_generated_bridge_is_local_and_free_of_dynamic_execution(tmp_path: Path) -> None:
    from necro.codegen import generate

    generate(_grave(), tmp_path)
    src = (tmp_path / "ha_bridge.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    assert not names & {"eval", "exec", "compile", "__import__", "subprocess", "system"}
    assert '"127.0.0.1"' in src


hostile = st.lists(
    st.sampled_from(list("'\"\\\n{}%#+/ aZ0_-;()") + ["{{ 7*7 }}", "{% x %}", "\u2028"]),
    min_size=1,
    max_size=8,
).map("".join)


@pytest.mark.prop("PROP-GEN-1")
@settings(deadline=None, max_examples=40)
@given(model=hostile, label=hostile, var=hostile)
def test_hostile_strings_stay_inert_and_topics_stay_valid(model: str, label: str, var: str) -> None:
    """Hostile captured strings parse as literals and never yield wildcard or odd topics."""
    grave = _grave(model=model, label=label, var=var)
    with tempfile.TemporaryDirectory() as d:
        mod = _load(grave, Path(d))
        ast.parse((Path(d) / "ha_bridge.py").read_text(encoding="utf-8"))
        dev = mod.register("serial=a+b/#")
        for topic, payload, _ in mod.discovery_messages(dev):
            assert not set("+#\n ") & set(topic.replace("/", ""))
            assert topic.count("/") == 3
            cfg = json.loads(payload)
            assert cfg["device"]["name"] == label
            assert not set("+#") & set(cfg["state_topic"].replace("/", ""))


@pytest.mark.prop("PROP-GEN-2")
@settings(deadline=None, max_examples=15)
@given(entity=st.sampled_from(["light", "switch", "sensor", "fan"]))
def test_bridge_output_is_byte_identical(entity: str) -> None:
    """Generating the bridge twice yields byte-identical files."""
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        from necro.codegen import generate

        generate(_grave(entity=entity), Path(a))
        generate(_grave(entity=entity), Path(b))
        assert (Path(a) / "ha_bridge.py").read_bytes() == (Path(b) / "ha_bridge.py").read_bytes()
