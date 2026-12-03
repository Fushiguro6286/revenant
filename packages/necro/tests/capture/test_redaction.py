"""Property-based tests for necro.capture.redact.

PROP-CAP-2: No secret survives redaction.
  For any event into which secrets of every supported type are injected at
  arbitrary JSON paths, headers, query strings, paths and topics, the redacted
  event contains none of the injected secret strings.
  Validates: CAP-3.1

PROP-CAP-3: Placeholders are consistent.
  For any capture in which a secret value appears k >= 1 times, all k
  occurrences map to the same placeholder, and two different secret values
  never share a placeholder.
  Validates: CAP-3.2
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st
from necro.capture.redact import Redactor, save_map
from necro.contracts.capture import (
    CaptureEvent,
    HttpEvent,
    HttpMessage,
    JsonBody,
    MqttEvent,
    MqttMessage,
)

from .strategies import (
    all_secret_strategies,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_PLACEHOLDER_RE = re.compile(r"<[A-Z]+_\d+>")

_TS = datetime(2024, 1, 1, tzinfo=UTC)

# Placeholder type names that must not be used as raw secret values
_PLACEHOLDER_TYPE_NAMES = frozenset(
    {"TOKEN", "PASSWORD", "APIKEY", "WIFI", "EMAIL", "MAC", "SERIAL", "LOCATION"}
)


def _all_strings_in(obj: Any) -> list[str]:
    """Recursively collect every string value from a JSON-serialisable object."""
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        result: list[str] = []
        for k, v in obj.items():
            result.extend(_all_strings_in(k))
            result.extend(_all_strings_in(v))
        return result
    if isinstance(obj, list):
        result = []
        for item in obj:
            result.extend(_all_strings_in(item))
        return result
    return []


def _serialise_event(event: CaptureEvent) -> str:
    """Serialise a CaptureEvent to a compact JSON string for secret-scanning."""
    return json.dumps(event.model_dump(mode="json"), ensure_ascii=False)


def _key_names(obj: Any) -> set[str]:
    """Return every dict key in *obj*, recursing into nested dicts and lists."""
    if isinstance(obj, dict):
        names = set(obj)
        for value in obj.values():
            names |= _key_names(value)
        return names
    if isinstance(obj, list):
        return set().union(*(_key_names(v) for v in obj))
    return set()


def _build_http_event(
    event_id: str,
    pair_id: str,
    secret_headers: dict[str, str],
    secret_body: dict[str, Any],
    secret_path: str,
    secret_query: dict[str, list[str]],
) -> HttpEvent:
    return HttpEvent(
        kind="event",
        id=event_id,
        ts=_TS,
        direction="app->cloud",
        peer="api.example.com",
        transport="http",
        http=HttpMessage(
            pair_id=pair_id,
            method="POST",
            path=secret_path,
            query=secret_query,
            headers=secret_headers,
            body=JsonBody(encoding="json", value=secret_body),
        ),
    )


def _build_mqtt_event(
    event_id: str,
    topic: str,
    payload: dict[str, Any],
    client_id: str | None = None,
) -> MqttEvent:
    return MqttEvent(
        kind="event",
        id=event_id,
        ts=_TS,
        direction="device->cloud",
        peer="mqtt.example.com",
        transport="mqtt",
        mqtt=MqttMessage(
            packet_type="PUBLISH",
            topic=topic,
            qos=0,
            retain=False,
            payload=JsonBody(encoding="json", value=payload),
            client_id=client_id,
        ),
    )


# ---------------------------------------------------------------------------
# Key-name variant strategies
# ---------------------------------------------------------------------------

# Strategies for key spelling variants that all normalize to the same SERIAL key
_SERIAL_KEY_VARIANTS = st.sampled_from(
    [
        "serial",
        "serial_no",
        "serialNumber",
        "SERIAL",
        "Serial_No",
        "device_id",
        "deviceId",
        "DEVICE_ID",
        "DeviceID",
        "sn",
        "SN",
        "s_n",
    ]
)

_TOKEN_KEY_VARIANTS = st.sampled_from(
    [
        "token",
        "access_token",
        "accessToken",
        "ACCESS_TOKEN",
        "x_auth_token",
        "xAuthToken",
        "x-auth-token",
        "X_AUTH_TOKEN",
        "auth_token",
        "AuthToken",
        "session_token",
        "sessionToken",
        "id_token",
        "idToken",
        "bearer_token",
    ]
)

_PASSWORD_KEY_VARIANTS = st.sampled_from(
    [
        "password",
        "Password",
        "PASSWORD",
        "user_password",
        "userPassword",
        "new_password",
        "newPassword",
        "passwd",
        "PASSWD",
        "pin",
        "PIN",
        "pin_code",
        "pinCode",
        "PIN_CODE",
        "passcode",
        "passCode",
        "PASSCODE",
    ]
)

_APIKEY_KEY_VARIANTS = st.sampled_from(
    [
        "api_key",
        "apiKey",
        "API_KEY",
        "ApiKey",
        "app_key",
        "appKey",
        "APP_KEY",
        "client_secret",
        "clientSecret",
        "CLIENT_SECRET",
    ]
)

_LOCATION_KEY_VARIANTS = st.sampled_from(
    [
        "lat",
        "LAT",
        "latitude",
        "Latitude",
        "LATITUDE",
        "lon",
        "LON",
        "lng",
        "LNG",
        "longitude",
        "Longitude",
        "LONGITUDE",
    ]
)

# Header name variants for token-related headers
_TOKEN_HEADER_VARIANTS = st.sampled_from(
    [
        "x-auth-token",
        "X-Auth-Token",
        "X_AUTH_TOKEN",
        "x-access-token",
        "X-Access-Token",
        "x-session-token",
        "X-Session-Token",
        "x-api-key",
        "X-Api-Key",
        "X-API-KEY",
        "cookie",
        "Cookie",
        "COOKIE",
        "set-cookie",
        "Set-Cookie",
    ]
)


# ---------------------------------------------------------------------------
# PROP-CAP-2: No secret survives redaction
# ---------------------------------------------------------------------------


@pytest.mark.prop("PROP-CAP-2")
@given(
    token=all_secret_strategies()["TOKEN"],
    password=all_secret_strategies()["PASSWORD"],
    api_key=all_secret_strategies()["APIKEY"],
    wifi=all_secret_strategies()["WIFI"],
    email=all_secret_strategies()["EMAIL"],
    mac=all_secret_strategies()["MAC"],
    serial=all_secret_strategies()["SERIAL"],
    token_key=_TOKEN_KEY_VARIANTS,
    password_key=_PASSWORD_KEY_VARIANTS,
    apikey_key=_APIKEY_KEY_VARIANTS,
    header_name=_TOKEN_HEADER_VARIANTS,
)
@settings(deadline=None)
def test_no_secret_survives_redaction(
    token: str,
    password: str,
    api_key: str,
    wifi: str,
    email: str,
    mac: str,
    serial: str,
    token_key: str,
    password_key: str,
    apikey_key: str,
    header_name: str,
) -> None:
    """For any event injected with secrets of every supported type, the redacted
    event contains none of the injected secret strings (PROP-CAP-2)."""
    secrets_injected = [token, password, api_key, wifi, email, mac, serial]

    # Filter out degenerate inputs where the secret value itself is a placeholder type name
    for s in secrets_injected:
        assume(s not in _PLACEHOLDER_TYPE_NAMES)

    # Build an HTTP event with secrets injected at multiple locations and
    # random key spellings (snake_case, camelCase, kebab-case, UPPER_CASE)
    secret_headers = {
        "Authorization": f"Bearer {token}",
        "X-Api-Key": api_key,
        header_name: token,
    }
    secret_body: dict[str, Any] = {
        password_key: password,
        "wifi_psk": wifi,
        "email": email,
        "device": {
            "mac": mac,
            "serial": serial,
        },
        token_key: token,
        apikey_key: api_key,
    }
    secret_query = {"token": [token], "access_token": [token]}

    # Key names legitimately survive redaction, so a secret equal to one of them
    # (e.g. password="password") is a false positive for the substring check.
    key_names = _key_names(secret_headers) | _key_names(secret_body) | _key_names(secret_query)
    for s in secrets_injected:
        assume(s not in key_names)

    event = _build_http_event(
        event_id="e000001",
        pair_id="p000001",
        secret_headers=secret_headers,
        secret_body=secret_body,
        secret_path=f"/api/devices/{serial}/status",
        secret_query=secret_query,
    )

    redactor = Redactor()
    redacted = redactor.redact(event)
    serialised = _serialise_event(redacted)

    for secret in secrets_injected:
        assert secret not in serialised, (
            f"Secret {secret!r} survived redaction.\nRedacted event: {serialised}"
        )


@pytest.mark.prop("PROP-CAP-2")
@given(
    lat=st.floats(min_value=-89.0, max_value=89.0, allow_nan=False, allow_infinity=False),
    lon=st.floats(min_value=-179.0, max_value=179.0, allow_nan=False, allow_infinity=False),
    lat_key=_LOCATION_KEY_VARIANTS,
    pin=st.integers(min_value=1000, max_value=999999),
    pin_key=_PASSWORD_KEY_VARIANTS,
)
@settings(deadline=None)
def test_numeric_secrets_are_redacted(
    lat: float,
    lon: float,
    lat_key: str,
    pin: int,
    pin_key: str,
) -> None:
    """Numeric lat/lon and numeric PINs under key-name matched fields are redacted (PROP-CAP-2)."""
    # Only lat_key values that normalize to location
    assume(
        any(
            sub in lat_key.lower().replace("-", "").replace("_", "")
            for sub in ("lat", "lng", "lon", "latitude", "longitude")
        )
    )
    assume(
        any(
            sub in pin_key.lower().replace("-", "").replace("_", "")
            for sub in ("password", "passwd", "passcode", "pin", "secret")
        )
    )

    event = _build_http_event(
        event_id="e000001",
        pair_id="p000001",
        secret_headers={},
        secret_body={
            lat_key: lat,
            "longitude": lon,
            pin_key: pin,
        },
        secret_path="/api/status",
        secret_query={},
    )

    redactor = Redactor()
    redacted = redactor.redact(event)

    # Numeric values should not appear verbatim — they must be placeholders
    # We check by ensuring the serialised output has no raw number at those positions
    dumped = redacted.model_dump(mode="json")
    body_val = dumped["http"]["body"]["value"]
    # The key's value should now be a placeholder string, not a number
    for k, v in body_val.items():
        if k == lat_key or k == "longitude":
            assert isinstance(v, str) and _PLACEHOLDER_RE.fullmatch(v), (
                f"Numeric location value under {k!r} was not redacted: {v!r}"
            )
        if k == pin_key:
            assert isinstance(v, str) and _PLACEHOLDER_RE.fullmatch(v), (
                f"Numeric PIN value under {k!r} was not redacted: {v!r}"
            )


@pytest.mark.prop("PROP-CAP-2")
@given(
    token=all_secret_strategies()["TOKEN"],
    mac=all_secret_strategies()["MAC"],
    serial=all_secret_strategies()["SERIAL"],
    client_id=all_secret_strategies()["SERIAL"],
)
@settings(deadline=None)
def test_no_secret_survives_redaction_mqtt(
    token: str,
    mac: str,
    serial: str,
    client_id: str,
) -> None:
    """Secrets in MQTT topics, payloads, and client_id are also redacted (PROP-CAP-2)."""
    for s in [token, mac, serial, client_id]:
        assume(s not in _PLACEHOLDER_TYPE_NAMES)

    event = _build_mqtt_event(
        event_id="e000001",
        topic=f"devices/{serial}/telemetry",
        payload={"token": token, "mac": mac, "serial_no": serial},
        client_id=client_id,
    )

    redactor = Redactor()
    redacted = redactor.redact(event)
    serialised = _serialise_event(redacted)

    for secret in [token, mac, serial, client_id]:
        assert secret not in serialised, (
            f"Secret {secret!r} survived MQTT redaction.\nRedacted event: {serialised}"
        )


# ---------------------------------------------------------------------------
# PROP-CAP-3: Placeholders are consistent
# ---------------------------------------------------------------------------


@pytest.mark.prop("PROP-CAP-3")
@given(
    secret=all_secret_strategies()["TOKEN"],
    repeat_count=st.integers(min_value=2, max_value=5),
)
@settings(deadline=None)
def test_same_secret_always_gets_same_placeholder(
    secret: str,
    repeat_count: int,
) -> None:
    """All k occurrences of the same secret value map to the same placeholder (PROP-CAP-3)."""
    assume(secret not in _PLACEHOLDER_TYPE_NAMES)

    # Build multiple events each containing the same secret value
    redactor = Redactor()
    placeholders_seen: set[str] = set()

    for i in range(repeat_count):
        event = _build_http_event(
            event_id=f"e{i + 1:06d}",
            pair_id=f"p{i + 1:06d}",
            secret_headers={"Authorization": f"Bearer {secret}"},
            secret_body={"token": secret},
            secret_path="/api/status",
            secret_query={},
        )
        redacted = redactor.redact(event)
        serialised = _serialise_event(redacted)

        # The original secret must not appear
        assert secret not in serialised, f"Secret {secret!r} survived redaction on event {i + 1}"

        # Collect all placeholder tokens that appear in the output
        found = set(_PLACEHOLDER_RE.findall(serialised))
        if placeholders_seen:
            # Every new event should reuse the same placeholder for this secret
            assert found & placeholders_seen, (
                "Redactor produced disjoint placeholder sets across events for "
                f"the same secret value {secret!r}"
            )
        placeholders_seen.update(found)


@pytest.mark.prop("PROP-CAP-3")
@given(
    secret1=all_secret_strategies()["TOKEN"],
    secret2=all_secret_strategies()["PASSWORD"],
)
@settings(deadline=None)
def test_different_secrets_get_different_placeholders(
    secret1: str,
    secret2: str,
) -> None:
    """Two different secret values never share a placeholder (PROP-CAP-3)."""
    # Ensure the two secrets are distinct strings
    assume(secret1 != secret2)
    assume(secret1 not in _PLACEHOLDER_TYPE_NAMES)
    assume(secret2 not in _PLACEHOLDER_TYPE_NAMES)
    # Skip values that appear in the JSON envelope itself to avoid false
    # positives (e.g. "encoding", "json", "null", "true", "false").
    _JSON_ENVELOPE_WORDS = {
        "encoding",
        "json",
        "value",
        "null",
        "true",
        "false",
        "kind",
        "event",
        "header",
        "transport",
        "http",
        "mqtt",
        "direction",
        "peer",
        "annotation",
        "status",
        "method",
        "path",
        "query",
        "headers",
        "body",
        "pair_id",
    }
    assume(secret1.lower() not in _JSON_ENVELOPE_WORDS)
    assume(secret2.lower() not in _JSON_ENVELOPE_WORDS)

    # Redact both secrets with the same Redactor and verify different placeholders
    r = Redactor()
    r.redact(
        _build_http_event(
            event_id="e000001",
            pair_id="p000001",
            secret_headers={"Authorization": f"Bearer {secret1}"},
            secret_body={"password": secret2},
            secret_path="/api/status",
            secret_query={},
        )
    )
    ph1 = r.map().get(secret1)
    ph2 = r.map().get(secret2)
    if ph1 is not None and ph2 is not None:
        assert ph1 != ph2, (
            f"Different secrets {secret1!r} and {secret2!r} share placeholder {ph1!r}"
        )


# ---------------------------------------------------------------------------
# Example-based tests (non-property)
# ---------------------------------------------------------------------------


def test_numeric_lat_lon_under_latitude_longitude_keys_is_redacted() -> None:
    """Numeric lat/lon under 'latitude'/'longitude' keys is redacted."""
    event = _build_http_event(
        event_id="e000001",
        pair_id="p000001",
        secret_headers={},
        secret_body={"latitude": 51.509865, "longitude": -0.118092},
        secret_path="/api/location",
        secret_query={},
    )
    redactor = Redactor()
    redacted = redactor.redact(event)
    dumped = redacted.model_dump(mode="json")
    body = dumped["http"]["body"]["value"]
    assert _PLACEHOLDER_RE.fullmatch(str(body["latitude"])), (
        f"latitude not redacted: {body['latitude']!r}"
    )
    assert _PLACEHOLDER_RE.fullmatch(str(body["longitude"])), (
        f"longitude not redacted: {body['longitude']!r}"
    )


def test_serial_seen_in_path_is_replaced_in_later_body_field() -> None:
    """A serial seen first in a path segment is replaced in a later body field."""
    serial = "ABC123XYZ456"
    # First event: serial appears in path
    event1 = _build_http_event(
        event_id="e000001",
        pair_id="p000001",
        secret_headers={},
        secret_body={"status": "ok"},
        secret_path=f"/api/devices/{serial}/config",
        secret_query={},
    )
    # Second event: same serial now appears in body under a generic key
    event2 = _build_http_event(
        event_id="e000002",
        pair_id="p000002",
        secret_headers={},
        secret_body={"device_name": f"My device {serial}"},
        secret_path="/api/status",
        secret_query={},
    )

    redactor = Redactor()
    redactor.learn([event1, event2])
    out1 = _serialise_event(redactor.redact(event1))
    out2 = _serialise_event(redactor.redact(event2))

    assert serial not in out1, f"Serial {serial!r} survived in event1"
    assert serial not in out2, f"Serial {serial!r} survived in event2 body"


def test_save_map_raises_for_path_traversal_dotdot() -> None:
    """save_map raises ValueError for capture_id='../x'."""
    r = Redactor()
    with pytest.raises(ValueError, match="invalid"):
        save_map(r, "../x")


def test_save_map_raises_for_path_traversal_etc_passwd() -> None:
    """save_map raises ValueError for capture_id='../../etc/passwd'."""
    r = Redactor()
    with pytest.raises(ValueError, match="invalid"):
        save_map(r, "../../etc/passwd")


def test_save_map_raises_for_leading_dot() -> None:
    """save_map raises ValueError for capture_id starting with a dot."""
    r = Redactor()
    with pytest.raises(ValueError, match="invalid"):
        save_map(r, ".hidden")


def test_save_map_raises_for_slash_in_name() -> None:
    """save_map raises ValueError for capture_id containing a slash."""
    r = Redactor()
    with pytest.raises(ValueError, match="invalid"):
        save_map(r, "a/b")


def test_cookie_header_is_redacted() -> None:
    """The Cookie header value is always redacted as TOKEN."""
    event = _build_http_event(
        event_id="e000001",
        pair_id="p000001",
        secret_headers={"Cookie": "session=supersecret; other=value"},
        secret_body={},
        secret_path="/api/status",
        secret_query={},
    )
    redactor = Redactor()
    redacted = redactor.redact(event)
    dumped = redacted.model_dump(mode="json")
    cookie_val = dumped["http"]["headers"]["Cookie"]
    assert _PLACEHOLDER_RE.fullmatch(cookie_val), (
        f"Cookie header not fully redacted: {cookie_val!r}"
    )


def test_x_auth_token_header_is_redacted() -> None:
    """Headers with 'auth' or 'token' in name have their value redacted."""
    secret = "mysupersecrettoken123456789"
    event = _build_http_event(
        event_id="e000001",
        pair_id="p000001",
        secret_headers={"X-Auth-Token": secret, "x-access-token": secret},
        secret_body={},
        secret_path="/api/status",
        secret_query={},
    )
    redactor = Redactor()
    redacted = redactor.redact(event)
    serialised = _serialise_event(redacted)
    assert secret not in serialised, f"Token in header survived: {serialised}"


def test_public_map_method_returns_copy() -> None:
    """Redactor.map() returns a copy, not the internal dict."""
    r = Redactor()
    event = _build_http_event(
        event_id="e000001",
        pair_id="p000001",
        secret_headers={"Authorization": "Bearer tok123456789012345678901234"},
        secret_body={},
        secret_path="/api/status",
        secret_query={},
    )
    r.redact(event)
    m = r.map()
    assert isinstance(m, dict)
    # Mutating the copy does not affect the redactor
    m["fake"] = "<FAKE_1>"
    assert "fake" not in r.map()


# ---------------------------------------------------------------------------
# Unit tests for map persistence (CAP-3.3)
# ---------------------------------------------------------------------------


def test_save_map_writes_json_outside_captures(tmp_path: Path) -> None:
    """save_map writes the redaction map as JSON to the specified directory."""
    r = Redactor()
    event = _build_http_event(
        event_id="e000001",
        pair_id="p000001",
        secret_headers={"Authorization": "Bearer mysecrettoken123456789"},
        secret_body={"password": "hunter2!"},
        secret_path="/api/status",
        secret_query={},
    )
    r.redact(event)

    maps_dir = tmp_path / "maps"
    digest = save_map(r, "test-capture", maps_dir=maps_dir)

    map_file = maps_dir / "test-capture.json"
    assert map_file.exists(), "Map file must be created"
    assert len(digest) == 64, "Digest must be a 64-char hex string"

    # The map file must not be under captures/
    assert "captures" not in str(map_file)

    # The map file contains the secret → placeholder mapping
    written = json.loads(map_file.read_text())
    assert isinstance(written, dict)
    assert any(v.startswith("<TOKEN_") for v in written.values())
    assert any(v.startswith("<PASSWORD_") for v in written.values())


def test_save_map_digest_matches_map_digest_method(tmp_path: Path) -> None:
    """save_map returns the same digest as Redactor.map_digest()."""
    r = Redactor()
    event = _build_http_event(
        event_id="e000001",
        pair_id="p000001",
        secret_headers={"Authorization": "Bearer tok123456789012345678901234"},
        secret_body={},
        secret_path="/api/status",
        secret_query={},
    )
    r.redact(event)

    digest_from_save = save_map(r, "test-capture-2", maps_dir=tmp_path)
    assert digest_from_save == r.map_digest()


def test_load_map_returns_none_when_missing(tmp_path: Path) -> None:
    """load_map returns None when no map file exists for the given capture_id."""
    from necro.capture.redact import load_map

    result = load_map("nonexistent-capture", maps_dir=tmp_path)
    assert result is None


def test_load_map_returns_saved_map(tmp_path: Path) -> None:
    """load_map returns the same mapping that was saved by save_map."""
    from necro.capture.redact import load_map

    r = Redactor()
    event = _build_http_event(
        event_id="e000001",
        pair_id="p000001",
        secret_headers={"Authorization": "Bearer tok123456789012345678901234"},
        secret_body={"password": "mypassword123"},
        secret_path="/api/status",
        secret_query={},
    )
    r.redact(event)
    save_map(r, "roundtrip-capture", maps_dir=tmp_path)

    loaded = load_map("roundtrip-capture", maps_dir=tmp_path)
    assert loaded == r.map()


# ---------------------------------------------------------------------------
# New tests (Defect fixes)
# ---------------------------------------------------------------------------


def test_non_sensitive_fields_are_not_redacted() -> None:
    """authorized, author, session_count, token_ttl, seq, fw stay unchanged."""
    event = _build_http_event(
        event_id="e000001",
        pair_id="p000001",
        secret_headers={},
        secret_body={
            "authorized": True,
            "author": "app",
            "session_count": 3,
            "token_ttl": 3600,
            "seq": 7,
            "fw": "1.4.2",
        },
        secret_path="/api/status",
        secret_query={},
    )
    redactor = Redactor()
    redacted = redactor.redact(event)
    body = redacted.model_dump(mode="json")["http"]["body"]["value"]
    assert body["authorized"] is True
    assert body["author"] == "app"
    assert body["session_count"] == 3
    assert body["token_ttl"] == 3600
    assert body["seq"] == 7
    assert body["fw"] == "1.4.2"


def test_none_path_and_topic_stay_none() -> None:
    """A missing path (None) must not become '' after redaction."""
    # HTTP event with no path
    http_event = HttpEvent(
        kind="event",
        id="e000001",
        ts=_TS,
        direction="app->cloud",
        peer="api.example.com",
        transport="http",
        http=HttpMessage(
            pair_id="p000001",
            method="GET",
            path=None,
            query={},
            headers={},
            body=None,
        ),
    )
    r = Redactor()
    out = r.redact(http_event)
    assert isinstance(out, HttpEvent)
    assert out.http.path is None, f"path became {out.http.path!r} instead of None"

    # MQTT event with no topic
    mqtt_event = MqttEvent(
        kind="event",
        id="e000002",
        ts=_TS,
        direction="device->cloud",
        peer="mqtt.example.com",
        transport="mqtt",
        mqtt=MqttMessage(
            packet_type="CONNECT",
            topic=None,
            qos=0,
            retain=False,
            payload=None,
            client_id=None,
        ),
    )
    out2 = r.redact(mqtt_event)
    assert isinstance(out2, MqttEvent)
    assert out2.mqtt.topic is None, f"topic became {out2.mqtt.topic!r} instead of None"
    assert out2.mqtt.client_id is None, f"client_id became {out2.mqtt.client_id!r} instead of None"


def test_fixture_capture_re_redaction_is_stable() -> None:
    """Re-redacting the fixture capture after learn() leaves every event equal."""
    fixture = Path("contracts/fixtures/capture.rvc.jsonl")
    if not fixture.exists():
        pytest.skip("contracts/fixtures/capture.rvc.jsonl not found")

    from necro.capture.io import read_rvc

    _header, events = read_rvc(fixture)
    r = Redactor()
    r.learn(events)
    redacted = [r.redact(e) for e in events]

    # Re-redact with a fresh Redactor seeded from the same map
    r2 = Redactor()
    r2._map = r.map()
    # Restore counters from the map
    for placeholder in r._map.values():
        m = re.match(r"<([A-Z]+)_(\d+)>", placeholder)
        if m:
            ptype, n = m.group(1), int(m.group(2))
            r2._counters[ptype] = max(r2._counters.get(ptype, 0), n)
    r2._serial_values = set(r._serial_values)

    for i, (orig_redacted, _event) in enumerate(zip(redacted, events, strict=False)):
        re_redacted = r2.redact(orig_redacted)
        assert orig_redacted.model_dump() == re_redacted.model_dump(), (
            f"Event {i} changed on re-redaction"
        )


def test_single_mqtt_event_client_id_equals_topic_segment() -> None:
    """client_id == topic segment is caught in a single event without learn()."""
    serial = "ABC123XYZ456"
    event = _build_mqtt_event(
        event_id="e000001",
        topic=f"gc/{serial}/hb",
        payload={"status": "ok"},
        client_id=serial,
    )
    r = Redactor()
    redacted = r.redact(event)
    serialised = _serialise_event(redacted)
    assert serial not in serialised, (
        f"Serial {serial!r} leaked in single MQTT event without learn()"
    )


@pytest.mark.prop("PROP-CAP-2")
@given(
    value=st.text(alphabet="abcdef0123456789", min_size=6, max_size=12),
    key=st.sampled_from(["state", "level", "mode", "x"]),
)
@settings(max_examples=40)
def test_registered_secret_is_removed_under_any_key(value: str, key: str) -> None:
    """A secret the owner registered never survives redaction, even under a generic key."""
    r = Redactor()
    r.register_secret(value, "TOKEN")
    event = HttpEvent(
        kind="event",
        id="e000001",
        ts=datetime(2024, 1, 1, tzinfo=UTC),
        direction="device->cloud",
        peer="127.0.0.1:1",
        transport="http",
        http=HttpMessage(
            method="POST",
            path="/a/b",
            pair_id="p1",
            body=JsonBody(encoding="json", value={key: {"inner": value}}),
        ),
    )
    out = r.redact(event).model_dump_json()
    assert value not in out
    assert "<TOKEN_1>" in out
