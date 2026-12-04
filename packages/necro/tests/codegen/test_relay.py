"""PROP-GEN-6 / PROP-GEN-7 and GEN-1.7 for HTTP-to-MQTT relays. Spec: necromancer-codegen (task 8).

Written ahead of the implementation (task 8.1). Assumed contract of the generated server:
- `app.py` exposes `app`, `STATE`, `PUBLISHER` and `set_publisher(publisher)`; a publisher has
  `async publish(topic: str, payload: bytes) -> None`;
- when the Grave Model has relays, `mqtt.py` is generated beside it and owns the one `STATE`
  and the one connection (`CONNECTION`, which is also the default publisher of `app.py`);
- a relay handler validates the request, builds the topic and payload, publishes, and only then
  commits its state changes. Nothing here needs a broker: a recording fake stands in for it.

**Validates: Requirements GEN-1.5, GEN-1.6, GEN-1.7, GEN-2.1, GEN-1.3**
"""

import asyncio
import copy
import importlib.util
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import quote

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from necro.contracts.grave import GraveModel
from starlette.testclient import TestClient

HEX = re.compile(r"[0-9a-f]+")


def _prov() -> dict[str, Any]:
    return {"event_ids": ["e1"], "confidence": 1.0, "source": "observed"}


def relay_grave() -> GraveModel:
    """The device-command shape: POST /v1/devices/{serial}/command relays to gc/{serial}/cmd."""

    def rule(kind: str, path: str, **extra: Any) -> dict[str, Any]:
        return {"kind": kind, "path": path, "provenance": _prov(), **extra}

    return GraveModel.model_validate(
        {
            "grave_version": 1,
            "device": {"vendor": "ghostcorp", "model": "specterbulb", "label": "SpecterBulb"},
            "mode": "pre-mortem",
            "transports": ["http", "mqtt"],
            "endpoints": [
                {
                    "id": "ep_command",
                    "transport": "http",
                    "template": "/v1/devices/{serial}/command",
                    "method": "POST",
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
                    "id": "mt_command_req",
                    "endpoint_id": "ep_command",
                    "direction": "app->cloud",
                    "key_set": ["power"],
                    "body_schema": {
                        "type": "object",
                        "properties": {"power": {"type": "boolean"}},
                        "required": ["power"],
                    },
                    "sample_count": 2,
                    "provenance": _prov(),
                },
                {
                    "id": "mt_command_resp",
                    "endpoint_id": "ep_command",
                    "direction": "cloud->app",
                    "key_set": ["accepted"],
                    "body_schema": {
                        "type": "object",
                        "properties": {"accepted": {"type": "boolean"}},
                    },
                    "sample_count": 2,
                    "provenance": _prov(),
                },
                {
                    "id": "mt_cmd",
                    "endpoint_id": "ep_cmd",
                    "direction": "cloud->device",
                    "key_set": ["nonce", "set"],
                    "body_schema": {"type": "object"},
                    "sample_count": 2,
                    "provenance": _prov(),
                },
            ],
            "response_rules": [
                {
                    "request_type": "mt_command_req",
                    "response_type": "mt_command_resp",
                    "fields": [rule("constant", "body.accepted", value=True)],
                }
            ],
            "relays": [
                {
                    "id": "relay-command",
                    "http_type": "mt_command_req",
                    "mqtt_type": "mt_cmd",
                    "param_map": {"serial": "serial"},
                    "fields": [
                        rule("volatile", "payload.nonce", format="hex"),
                        rule("echo", "payload.set.power", source="request.body.power"),
                    ],
                    "provenance": _prov(),
                }
            ],
            "state_vars": [
                {
                    "name": "power",
                    "json_type": "boolean",
                    "values_seen": [True, False],
                    "set_by": [{"message_type": "mt_command_req", "path": "body.power"}],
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


class RecordingPublisher:
    """Stands in for the broker connection: records publishes, optionally fails."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, bytes]] = []
        self.fail = False

    async def publish(self, topic: str, payload: bytes) -> None:
        if self.fail:
            raise ConnectionError("broker unreachable")
        self.sent.append((topic, payload))


def _load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # pydantic resolves annotations through sys.modules
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def generated(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[ModuleType, ModuleType]]:
    """(app module, mqtt module) generated from the relay Grave Model, `mqtt` importable."""
    from necro.codegen import generate

    out = tmp_path_factory.mktemp("relay_server")
    files = generate(relay_grave(), out)
    assert {f.name for f in files} >= {"app.py", "mqtt.py"}
    sys.modules.pop("mqtt", None)
    sys.path.insert(0, str(out))
    try:
        app_mod = _load(out / "app.py", "generated_relay_app")
        yield app_mod, sys.modules["mqtt"]
    finally:
        sys.path.remove(str(out))
        sys.modules.pop("mqtt", None)
        sys.modules.pop("generated_relay_app", None)


@pytest.fixture
def fake(generated: tuple[ModuleType, ModuleType]) -> Iterator[RecordingPublisher]:
    app_mod, _ = generated
    original = app_mod.PUBLISHER
    app_mod.STATE.clear()
    publisher = RecordingPublisher()
    app_mod.set_publisher(publisher)
    yield publisher
    app_mod.set_publisher(original)
    app_mod.STATE.clear()


def _client(app_mod: ModuleType) -> TestClient:
    return TestClient(app_mod.app, raise_server_exceptions=False)


def _url(serial: str) -> str:
    return f"/v1/devices/{quote(serial, safe='')}/command"


safe_serials = st.text(
    alphabet=st.characters(
        categories=("Lu", "Ll", "Nd"), include_characters="-_.:", exclude_characters="/+#\x00"
    ),
    min_size=1,
    max_size=24,
).filter(lambda s: s not in {".", ".."})


@pytest.mark.prop("PROP-GEN-6")
@settings(
    deadline=None, max_examples=40, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(serial=safe_serials, power=st.booleans())
def test_relay_publishes_exactly_one_message_and_returns_the_endpoint_reply(
    generated: tuple[ModuleType, ModuleType], fake: RecordingPublisher, serial: str, power: bool
) -> None:
    """A valid request publishes one message to the substituted topic with the relay payload."""
    app_mod, _ = generated
    fake.sent.clear()
    app_mod.STATE.clear()
    response = _client(app_mod).post(_url(serial), json={"power": power})
    assert response.status_code == 200
    assert response.json() == {"accepted": True}
    assert len(fake.sent) == 1
    topic, payload = fake.sent[0]
    assert topic == f"gc/{serial}/cmd"
    body = json.loads(payload)
    assert body["set"] == {"power": power}
    assert isinstance(body["nonce"], str) and HEX.fullmatch(body["nonce"])
    assert set(body) == {"nonce", "set"}
    assert {f"serial={serial}": {"power": power}} == app_mod.STATE


@pytest.mark.prop("PROP-GEN-6")
@pytest.mark.parametrize(
    "body",
    [{}, {"power": "on"}, {"power": True, "extra": 1}, [], None],
)
def test_invalid_relay_requests_publish_nothing(
    generated: tuple[ModuleType, ModuleType], fake: RecordingPublisher, body: Any
) -> None:
    app_mod, _ = generated
    response = _client(app_mod).post(_url("dev1"), json=body)
    assert response.status_code == 422
    assert fake.sent == []
    assert app_mod.STATE == {}


@pytest.mark.prop("PROP-GEN-6")
def test_unreachable_broker_returns_503_and_leaves_state_unchanged(
    generated: tuple[ModuleType, ModuleType], fake: RecordingPublisher
) -> None:
    app_mod, _ = generated
    app_mod.STATE["serial=dev1"] = {"power": False}
    fake.fail = True
    response = _client(app_mod).post(_url("dev1"), json={"power": True})
    assert response.status_code == 503
    assert app_mod.STATE == {"serial=dev1": {"power": False}}


def test_default_publisher_without_a_connection_returns_503(
    generated: tuple[ModuleType, ModuleType],
) -> None:
    """With no broker connection (the server has not started the component) fail closed."""
    app_mod, mqtt_mod = generated
    app_mod.STATE.clear()
    assert app_mod.PUBLISHER is mqtt_mod.CONNECTION
    assert mqtt_mod.CONNECTION.client is None
    assert _client(app_mod).post(_url("dev1"), json={"power": True}).status_code == 503
    assert app_mod.STATE == {}


bad_chars = st.sampled_from(["/", "+", "#", "\x00"])
injected = st.one_of(
    st.just(""),
    st.builds(
        lambda a, c, b: a + c + b,
        st.text(alphabet="ab0-_.", max_size=6),
        bad_chars,
        st.text(alphabet="ab0-_.", max_size=6),
    ),
    st.sampled_from(["#", "+", "../x", "a/b", "a\x00b", "x/#", "+/+", "/"]),
)


@pytest.mark.prop("PROP-GEN-7")
@settings(
    deadline=None, max_examples=60, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(serial=injected, power=st.booleans())
def test_topic_injection_is_rejected_with_422_and_changes_nothing(
    generated: tuple[ModuleType, ModuleType], fake: RecordingPublisher, serial: str, power: bool
) -> None:
    """A path parameter that is empty or holds `/`, `+`, `#` or NUL never reaches a topic."""
    app_mod, _ = generated
    fake.sent.clear()
    app_mod.STATE.clear()
    app_mod.STATE["serial=dev1"] = {"power": False}
    before = copy.deepcopy(app_mod.STATE)
    response = _client(app_mod).post(_url(serial), json={"power": power})
    assert response.status_code == 422
    assert fake.sent == []
    assert before == app_mod.STATE


@pytest.mark.prop("PROP-GEN-7")
@pytest.mark.parametrize("value", ["", "a/b", "a+b", "a#", "a\x00b", "/", "+", "#"])
def test_segment_validator_rejects_every_unsafe_value(
    generated: tuple[ModuleType, ModuleType], value: str
) -> None:
    from fastapi import HTTPException

    app_mod, _ = generated
    with pytest.raises(HTTPException) as err:
        app_mod._segment(value)
    assert err.value.status_code == 422


def test_http_and_mqtt_share_one_state_store_and_one_connection(
    generated: tuple[ModuleType, ModuleType], fake: RecordingPublisher
) -> None:
    """GEN-1.7: a state change over HTTP is visible to the MQTT component, and vice versa."""
    app_mod, mqtt_mod = generated
    assert app_mod.STATE is mqtt_mod.STATE
    assert _client(app_mod).post(_url("dev9"), json={"power": True}).status_code == 200
    assert mqtt_mod.STATE == {"serial=dev9": {"power": True}}


def test_connection_suppresses_its_own_publishes(
    generated: tuple[ModuleType, ModuleType],
) -> None:
    """A relay publish on a topic the component also subscribes to must not loop back."""
    _, mqtt_mod = generated

    class Client:
        def __init__(self) -> None:
            self.published: list[tuple[str, bytes]] = []

        async def publish(self, topic: str, payload: bytes) -> None:
            self.published.append((topic, payload))

    conn = mqtt_mod.Connection()
    client = Client()
    conn.client = client
    asyncio.run(conn.publish("gc/x/cmd", b"{}"))
    assert client.published == [("gc/x/cmd", b"{}")]
    assert conn.is_own("gc/x/cmd", b"{}") is True
    assert conn.is_own("gc/x/cmd", b"{}") is False  # consumed once
