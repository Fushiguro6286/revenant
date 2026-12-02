"""GEN-1.2 / GEN-1.3 for the MQTT component. Spec: necromancer-codegen (task 4).

Written ahead of the implementation. Assumed contract of generated `mqtt.py`:
`SUBSCRIPTIONS` (MQTT filters), `STATE`, and `dispatch(topic, raw) -> list[(topic, payload)]`.
No broker is needed: `run()` (aiomqtt) is the only part that touches the network.

**Validates: Requirements GEN-1.2, GEN-1.3**
"""

import ast
import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from necro.contracts.grave import GraveModel

_counter = 0


def _prov() -> dict[str, Any]:
    return {"event_ids": ["e1"], "confidence": 1.0, "source": "observed"}


def _grave() -> GraveModel:
    def rule(kind: str, path: str, **extra: Any) -> dict[str, Any]:
        return {"kind": kind, "path": path, "provenance": _prov(), **extra}

    req_schema = {
        "type": "object",
        "properties": {"seq": {"type": "integer"}, "power": {"type": "boolean"}},
        "required": ["seq", "power"],
    }
    resp_schema = {
        "type": "object",
        "properties": {"u": {"examples": ["old", "last"]}},
    }
    return GraveModel.model_validate(
        {
            "grave_version": 1,
            "device": {"vendor": "ghostcorp", "model": "specterbulb", "label": "SpecterBulb"},
            "mode": "pre-mortem",
            "transports": ["mqtt"],
            "endpoints": [
                {
                    "id": "ep_cmd",
                    "transport": "mqtt",
                    "template": "gc/{serial}/up",
                    "params": ["serial"],
                    "provenance": _prov(),
                },
                {
                    "id": "ep_ack",
                    "transport": "mqtt",
                    "template": "gc/{serial}/down",
                    "params": ["serial"],
                    "provenance": _prov(),
                },
            ],
            "message_types": [
                {
                    "id": "mt_req",
                    "endpoint_id": "ep_cmd",
                    "direction": "device->cloud",
                    "key_set": ["power", "seq"],
                    "body_schema": req_schema,
                    "sample_count": 2,
                    "provenance": _prov(),
                },
                {
                    "id": "mt_resp",
                    "endpoint_id": "ep_ack",
                    "direction": "cloud->device",
                    "key_set": ["id", "n", "power", "seq", "u", "v"],
                    "body_schema": resp_schema,
                    "sample_count": 2,
                    "provenance": _prov(),
                },
            ],
            "response_rules": [
                {
                    "request_type": "mt_req",
                    "response_type": "mt_resp",
                    "fields": [
                        rule("echo", "payload.seq", source="request.payload.seq"),
                        rule("derived", "payload.n", expr="seq + 1"),
                        rule("state", "payload.power", var="power"),
                        rule("constant", "payload.v", value="ok"),
                        rule("volatile", "payload.id", format="uuid"),
                        rule("unknown", "payload.u"),
                    ],
                }
            ],
            "state_vars": [
                {
                    "name": "power",
                    "json_type": "boolean",
                    "values_seen": [True, False],
                    "set_by": [{"message_type": "mt_req", "path": "payload.power"}],
                    "reported_by": [],
                    "provenance": _prov(),
                }
            ],
            "timing": {},
            "split": {
                "train_events": 2,
                "heldout_events": 0,
                "heldout_from": "2025-01-01T00:00:00Z",
            },
        }
    )


@pytest.fixture(scope="module")
def mqtt_mod(tmp_path_factory: pytest.TempPathFactory) -> ModuleType:
    from necro.codegen import generate

    out_dir = tmp_path_factory.mktemp("generated_mqtt")
    files = generate(_grave(), out_dir)
    assert Path(out_dir, "mqtt.py") in files
    spec = importlib.util.spec_from_file_location("generated_gen12_mqtt", out_dir / "mqtt.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_subscribes_to_every_device_to_cloud_topic(mqtt_mod: ModuleType) -> None:
    assert mqtt_mod.SUBSCRIPTIONS == ["gc/+/up"]


def test_rules_are_applied_and_response_published(mqtt_mod: ModuleType) -> None:
    mqtt_mod.STATE.clear()
    out = mqtt_mod.dispatch("gc/abc/up", json.dumps({"seq": 4, "power": True}).encode())
    assert len(out) == 1
    topic, payload = out[0]
    assert topic == "gc/abc/down"
    body = json.loads(payload)
    assert body["seq"] == 4 and body["n"] == 5 and body["power"] is True
    assert body["v"] == "ok" and body["u"] == "last"
    assert isinstance(body["id"], str) and len(body["id"]) == 36
    assert mqtt_mod.STATE == {"serial=abc": {"power": True}}


@settings(deadline=None, max_examples=60)
@given(seq=st.integers(min_value=-(2**40), max_value=2**40), power=st.booleans())
def test_echo_derived_and_state_hold_for_all_requests(
    mqtt_mod: ModuleType, seq: int, power: bool
) -> None:
    """Echo copies the request field, derived is exact, state reflects the last set value."""
    out = mqtt_mod.dispatch("gc/z/up", json.dumps({"seq": seq, "power": power}).encode())
    body = json.loads(out[0][1])
    assert (body["seq"], body["n"], body["power"]) == (seq, seq + 1, power)


bad_payloads = st.one_of(
    st.sampled_from([b"", b"{", b"[]", b"null", b"42", b'{"seq": "1", "power": true}', b"{}"]),
    st.binary(max_size=40),
    st.just(b'{"seq": 1, "power": true, "pad": "' + b"x" * 70000 + b'"}'),
)


@pytest.mark.prop("PROP-GEN-5")
@settings(deadline=None, max_examples=60)
@given(raw=bad_payloads)
def test_invalid_payloads_publish_nothing_and_keep_state(mqtt_mod: ModuleType, raw: bytes) -> None:
    """Invalid, oversized or non-matching payloads yield no reply and no state change."""
    mqtt_mod.STATE.clear()
    mqtt_mod.STATE["serial=q"] = {"power": False}
    assert mqtt_mod.dispatch("gc/q/up", raw) == []
    assert mqtt_mod.STATE == {"serial=q": {"power": False}}


@pytest.mark.parametrize("topic", ["gc/q/other", "gc/up", "x/q/up", "gc/q/up/extra", "gc//up"])
def test_non_matching_topics_are_ignored(mqtt_mod: ModuleType, topic: str) -> None:
    assert mqtt_mod.dispatch(topic, b'{"seq": 1, "power": true}') == []


def test_generated_source_parses_and_avoids_dynamic_execution(tmp_path: Path) -> None:
    from necro.codegen import generate

    generate(_grave(), tmp_path)
    tree = ast.parse((tmp_path / "mqtt.py").read_text(encoding="utf-8"))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    assert not names & {"eval", "exec", "compile", "__import__", "subprocess"}
    assert "unknown" in (tmp_path / "mqtt.py").read_text(encoding="utf-8").lower()
