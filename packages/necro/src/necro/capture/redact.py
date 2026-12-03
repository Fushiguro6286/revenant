"""necro.capture.redact — consistent, typed secret redaction.

Spec: .kiro/specs/exhume-capture (CAP-3.1, CAP-3.2, CAP-3.3). Guardrails: GRD-4.

Secrets are replaced with typed placeholders of the form ``<TYPE_n>`` before any
event reaches disk.  The same secret value always maps to the same placeholder
within a Redactor instance; two different values never share a placeholder.

Map persistence (CAP-3.3)
--------------------------
After redacting a capture, call ``save_map(redactor, capture_id)`` to write the
redaction map to ``~/.revenant/maps/<capture_id>.json``.  The map file is stored
*outside* ``captures/`` and is never committed to the repo (GRD-4).  Only the
SHA-256 digest of the serialised map is written into ``CaptureHeader.redaction_map_sha256``.

If the map file is missing on a re-run, ``Redactor`` creates a fresh map; placeholders
restart at ``_1`` and the header digest changes (documented, not an error).

Supported placeholder types (CAP-3.1):
  TOKEN    — Bearer tokens, JWTs, high-entropy auth header values, token/session/cookie/auth keys
  PASSWORD — values of password / passwd / passcode / pin / secret keys
  APIKEY   — values of apikey / clientsecret keys
  WIFI     — values of ssid / psk / wifipass / passphrase keys
  EMAIL    — strings matching the email pattern
  LOCATION — lat/lon float strings or numbers under lat/lng/lon/latitude/longitude keys
  MAC      — strings matching MAC-address patterns
  SERIAL   — values of serial / sn / deviceid keys (exact normalized match),
             plus any re-appearance of those values anywhere in the event
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import string
from pathlib import Path
from typing import Any

from necro.contracts.capture import (
    BinaryBody,
    CaptureEvent,
    HttpEvent,
    JsonBody,
    MqttEvent,
)

# ---------------------------------------------------------------------------
# Word-split helper (for _classify_key)
# ---------------------------------------------------------------------------


def _split_words(key: str) -> list[str]:
    """Split a snake_case, kebab-case, or camelCase key into lowercase words."""
    # Insert a boundary before every uppercase letter run (camelCase → camel_Case)
    key = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key)
    key = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", key)
    # Split on non-alphanumeric separators
    return [w.lower() for w in re.split(r"[^a-zA-Z0-9]+", key) if w]


# ---------------------------------------------------------------------------
# Pattern constants
# ---------------------------------------------------------------------------

_EMAIL_RE = re.compile(
    r"[a-zA-Z0-9_.+\-]+@[a-zA-Z0-9\-]+\.[a-zA-Z]{2,}",
    re.ASCII,
)

# MAC addresses: colon- or hyphen-separated hex octets, e.g. aa:bb:cc:dd:ee:ff
_MAC_RE = re.compile(
    r"\b(?:[0-9a-fA-F]{2}(?:[:\-])){5}[0-9a-fA-F]{2}\b",
)

# Latitude or longitude with more than 2 decimal places
_LOCATION_RE = re.compile(
    r"-?\d{1,3}\.\d{3,}",
)

# JWT: three base64url segments separated by dots
_JWT_RE = re.compile(
    r"[A-Za-z0-9\-_]{16,}\.[A-Za-z0-9\-_]{16,}\.[A-Za-z0-9\-_]{16,}",
)

# High-entropy base64url token (≥ 24 chars, no dots to avoid matching JWTs twice)
_B64URL_TOKEN_RE = re.compile(
    r"[A-Za-z0-9\-_]{24,}",
)

# Placeholder pattern — used to skip over already-redacted segments
_PLACEHOLDER_RE = re.compile(r"<[A-Z]+_\d+>")

# ---------------------------------------------------------------------------
# Key normalization
# ---------------------------------------------------------------------------


def _normalize_key(key: str) -> str:
    """Lowercase and strip all hyphens and underscores from a key name."""
    return key.lower().replace("-", "").replace("_", "")


# ---------------------------------------------------------------------------
# Key-name classifier
# Returns placeholder type or None
# ---------------------------------------------------------------------------

# SERIAL keys require exact normalized match only (to avoid false positives like "version")
_SERIAL_EXACT_KEYS = frozenset(
    {
        "serial",
        "serialno",
        "serialnumber",
        "sn",
        "deviceid",
        "deviceserial",
    }
)

# Word sets for each type (matched against words produced by _split_words)
_PASSWORD_WORDS = frozenset({"password", "passwd", "passcode", "pin", "secret"})
_TOKEN_WORDS = frozenset({"token", "jwt", "session", "cookie", "auth"})
_APIKEY_SUBSTRINGS = frozenset({"apikey", "appkey", "clientsecret"})  # checked on normalized key
_WIFI_WORDS = frozenset({"ssid", "psk", "wifipass", "passphrase"})
_LOCATION_WORDS = frozenset({"lat", "latitude", "lon", "lng", "longitude"})


def _classify_key(key: str) -> str | None:
    """Return the placeholder type for a field/header name, or None.

    Checks in order (first match wins):
    1. SERIAL: exact normalized match only
    2. APIKEY: normalized-key substring (handles api_key → "apikey")
    3. PASSWORD: last-word, first-word, or full-normalized-key match
    4. TOKEN: last-word or full-normalized-key match only (not first-word, avoids token_ttl)
    5. WIFI: last-word, first-word, or full-normalized-key match
    6. LOCATION: last-word or full-normalized-key match only
    """
    norm = _normalize_key(key)

    # 1. SERIAL exact match
    if norm in _SERIAL_EXACT_KEYS:
        return "SERIAL"

    # 2. APIKEY: normalized-key substring (api_key → "apikey", client_secret → "clientsecret")
    for sub in _APIKEY_SUBSTRINGS:
        if sub in norm:
            return "APIKEY"

    words = _split_words(key)
    if not words:
        return None
    last = words[-1]
    first = words[0]

    # 3. PASSWORD: last-word, first-word, single-word, or full normalized key
    if last in _PASSWORD_WORDS or first in _PASSWORD_WORDS or norm in _PASSWORD_WORDS:
        return "PASSWORD"

    # 4. TOKEN: last-word, single-word, or full normalized key
    #    (NOT first-word — avoids token_ttl, session_count)
    if last in _TOKEN_WORDS or norm in _TOKEN_WORDS:
        return "TOKEN"

    # 5. WIFI: last-word, first-word, or full normalized key
    if last in _WIFI_WORDS or first in _WIFI_WORDS or norm in _WIFI_WORDS:
        return "WIFI"

    # 6. LOCATION: last-word or full normalized key
    if last in _LOCATION_WORDS or norm in _LOCATION_WORDS:
        return "LOCATION"

    return None


# ---------------------------------------------------------------------------
# Always-redact header names (normalized)
# ---------------------------------------------------------------------------

# Headers that always get their value redacted as TOKEN regardless of value
_ALWAYS_TOKEN_HEADERS = frozenset({"cookie", "setcookie", "proxyauthorization"})

# Substrings in normalized header name that trigger TOKEN redaction
_HEADER_TOKEN_SUBSTRINGS = ("token", "key", "secret", "auth", "session")


def _header_placeholder_type(header_name: str) -> str | None:
    """Return the placeholder type to apply to a header value, or None.

    Headers in _ALWAYS_TOKEN_HEADERS always yield TOKEN.
    Headers whose normalized name contains a token-related substring yield TOKEN.
    Otherwise, falls through to key-based classification.
    """
    norm = _normalize_key(header_name)
    if norm in _ALWAYS_TOKEN_HEADERS:
        return "TOKEN"
    for sub in _HEADER_TOKEN_SUBSTRINGS:
        if sub in norm:
            return "TOKEN"
    # Delegate to key classifier for password, apikey, wifi, etc.
    return _classify_key(header_name)


# ---------------------------------------------------------------------------
# Entropy helper (for detecting opaque tokens in auth headers)
# ---------------------------------------------------------------------------

_B64URL_ALPHABET = frozenset(string.ascii_letters + string.digits + "-_")
_MIN_TOKEN_ENTROPY = 3.5  # bits per character threshold


def _shannon_entropy(s: str) -> float:
    """Return the Shannon entropy (bits/char) of the given string."""
    if not s:
        return 0.0
    freq: dict[str, int] = {}
    for ch in s:
        freq[ch] = freq.get(ch, 0) + 1
    n = len(s)
    return -sum((c / n) * math.log2(c / n) for c in freq.values())


def _looks_like_token(value: str) -> bool:
    """Return True if *value* looks like an opaque high-entropy auth token."""
    if len(value) < 20:
        return False
    # Must be mostly base64url characters
    b64url_ratio = sum(1 for c in value if c in _B64URL_ALPHABET) / len(value)
    if b64url_ratio < 0.90:
        return False
    return _shannon_entropy(value) >= _MIN_TOKEN_ENTROPY


# ---------------------------------------------------------------------------
# Device-ID heuristic (for learn() path/topic segment detection)
# ---------------------------------------------------------------------------


def _looks_like_device_id(segment: str) -> bool:
    """Return True if a path/topic segment resembles a device identifier.

    Criteria (conservative — avoids swallowing real path words):
    - 8–32 characters
    - Alphanumeric (no spaces, slashes, or most punctuation)
    - Has at least one digit  OR  is mixed case (camel/upper)
    - Not a pure lowercase dictionary-ish word (all lower, no digit)
    """
    if not (8 <= len(segment) <= 32):
        return False
    if not re.fullmatch(r"[A-Za-z0-9]+", segment):
        return False
    has_digit = any(c.isdigit() for c in segment)
    has_upper = any(c.isupper() for c in segment)
    has_lower = any(c.islower() for c in segment)
    # Must have a digit or be mixed-case — pure lowercase words are skipped
    return has_digit or (has_upper and has_lower)


# ---------------------------------------------------------------------------
# Redactor
# ---------------------------------------------------------------------------


class Redactor:
    """Redact secrets from CaptureEvent objects with consistent typed placeholders.

    One Redactor instance spans an entire capture session so that the same
    secret always maps to the same placeholder (CAP-3.2).

    Usage::

        r = Redactor()
        r.learn(events)              # optional first-pass to collect device IDs
        redacted_events = [r.redact(e) for e in events]
        digest = r.map_digest()      # SHA-256 hex of the serialised map (CAP-3.3)
        public_map = r.map()         # copy of internal map
    """

    def __init__(self) -> None:
        # secret value → placeholder string, e.g. "s3cr3t" -> "<TOKEN_1>"
        self._map: dict[str, str] = {}
        # per-type counter, so TOKEN_1, TOKEN_2, … are assigned in order
        self._counters: dict[str, int] = {}
        # serial/device-id values seen so far — their raw value is tracked so
        # it can be replaced wherever it re-appears (including paths/topics)
        self._serial_values: set[str] = set()
        # owner-registered secrets of non-serial types: value -> type name
        self._known_secrets: dict[str, str] = {}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def learn(self, events: list[CaptureEvent]) -> None:
        """First-pass over *events* to collect serial / device-ID values.

        Collects serials from:
        - JSON body fields whose key is a SERIAL key (§1 exact match)
        - MQTT ``client_id`` field
        - Path and topic segments that look like device IDs (8–32 alphanum, mixed)

        Call this before ``redact()`` so that subsequent redaction can replace
        device IDs wherever they appear in paths, topics and body strings.
        """
        for event in events:
            if isinstance(event, HttpEvent):
                self._learn_from_http(event)
            elif isinstance(event, MqttEvent):
                self._learn_from_mqtt(event)

    def register_secret(self, value: str, type_name: str) -> str:
        """Register a secret the owner already knows (e.g. the serial printed on the device
        or a token seen in the vendor app) so it is replaced wherever it appears, even under
        a generic key that no detector recognises.  Returns its placeholder.

        Call before ``redact()``; registration order fixes placeholder numbering.
        """
        if not value:
            raise ValueError("cannot register an empty secret")
        if type_name == "SERIAL":
            self._serial_values.add(value)
        else:
            self._known_secrets[value] = type_name
        return self._placeholder(type_name, value)

    def redact(self, event: CaptureEvent) -> CaptureEvent:
        """Return a copy of *event* with all detected secrets replaced by
        typed placeholders.  The original event is not mutated."""
        if isinstance(event, HttpEvent):
            return self._redact_http(event)
        if isinstance(event, MqttEvent):
            return self._redact_mqtt(event)
        # Exhaustive match; CaptureEvent is a discriminated union of the two.
        raise TypeError(f"Unknown event type: {type(event)!r}")  # pragma: no cover

    def map_digest(self) -> str:
        """Return the SHA-256 hex digest of the serialised redaction map (CAP-3.3).

        The map itself is never stored in the capture file; only this digest
        goes into ``CaptureHeader.redaction_map_sha256``.
        """
        serialised = json.dumps(self._map, sort_keys=True, ensure_ascii=True)
        return hashlib.sha256(serialised.encode()).hexdigest()

    def map(self) -> dict[str, str]:
        """Return a copy of the internal redaction map (secret → placeholder)."""
        return dict(self._map)

    # ------------------------------------------------------------------
    # Learn helpers
    # ------------------------------------------------------------------

    def _learn_from_http(self, event: HttpEvent) -> None:
        msg = event.http
        if msg.body and isinstance(msg.body, JsonBody):
            self._learn_from_json(msg.body.value)
        # Path segments that look like device IDs
        path = msg.path or ""
        for seg in path.split("/"):
            if seg and _looks_like_device_id(seg):
                self._serial_values.add(seg)

    def _learn_from_mqtt(self, event: MqttEvent) -> None:
        msg = event.mqtt
        # client_id treated as SERIAL
        if msg.client_id:
            self._serial_values.add(msg.client_id)
        if msg.payload and isinstance(msg.payload, JsonBody):
            self._learn_from_json(msg.payload.value)
        # Topic segments that look like device IDs
        topic = msg.topic or ""
        for seg in topic.split("/"):
            if seg and _looks_like_device_id(seg):
                self._serial_values.add(seg)

    def _learn_from_json(self, value: Any) -> None:
        """Walk a JSON tree; collect values under SERIAL keys."""
        if isinstance(value, dict):
            for k, v in value.items():
                if _classify_key(k) == "SERIAL" and isinstance(v, str) and v:
                    self._serial_values.add(v)
                self._learn_from_json(v)
        elif isinstance(value, list):
            for item in value:
                self._learn_from_json(item)

    # ------------------------------------------------------------------
    # HTTP redaction
    # ------------------------------------------------------------------

    def _redact_http(self, event: HttpEvent) -> HttpEvent:
        msg = event.http

        # 1. Scan body first so serial/device_id values are known before we
        #    process path and query strings.
        redacted_body = self._redact_body(msg.body, context_key=None)

        # 2. Headers (may contain Authorization / X-Api-Key / Cookie / etc.)
        redacted_headers = self._redact_headers(msg.headers)

        # 3. Query params
        redacted_query = self._redact_query(msg.query)

        # 4. Path — replace known serial values that appear as whole segments
        path = msg.path  # may be None
        redacted_path = (
            self._redact_path_or_topic(path, separator="/") if path is not None else None
        )

        return HttpEvent(
            kind=event.kind,
            id=event.id,
            ts=event.ts,
            direction=event.direction,
            peer=self._redact_string_values(event.peer),
            annotation=self._redact_annotation(event.annotation),
            transport=event.transport,
            http=msg.model_copy(
                update={
                    "headers": redacted_headers,
                    "query": redacted_query,
                    "path": redacted_path,
                    "body": redacted_body,
                }
            ),
        )

    def _redact_annotation(self, note: str | None) -> str | None:
        """Owner notes are free text: redact like any string (CAP-2.4, GRD-4).

        Placeholders can be longer than the secret they replace, so the result is clipped to
        the contract limit rather than failing validation.
        """
        if note is None:
            return None
        return self._redact_string_values(note)[:500]

    def _redact_headers(self, headers: dict[str, str]) -> dict[str, str]:
        result: dict[str, str] = {}
        for k, v in headers.items():
            k_low = k.lower()
            if k_low == "authorization":
                result[k] = self._redact_auth_header(v)
            else:
                ptype = _header_placeholder_type(k)
                if ptype is not None:
                    result[k] = self._placeholder(ptype, v)
                else:
                    result[k] = self._redact_string_values(v)
        return result

    def _redact_auth_header(self, value: str) -> str:
        """Handle Authorization: Bearer <token> and similar schemes."""
        # Bearer token
        if value.lower().startswith("bearer "):
            token_part = value[7:]
            return "Bearer " + self._placeholder("TOKEN", token_part)
        # Basic auth (base64 user:pass)
        if value.lower().startswith("basic "):
            encoded = value[6:]
            return "Basic " + self._placeholder("TOKEN", encoded)
        # JWT or high-entropy token without a scheme prefix
        if _JWT_RE.fullmatch(value) or _looks_like_token(value):
            return self._placeholder("TOKEN", value)
        return self._redact_string_values(value)

    def _redact_query(self, query: dict[str, list[str]]) -> dict[str, list[str]]:
        result: dict[str, list[str]] = {}
        for k, vals in query.items():
            redacted_vals = [self._redact_string_in_context(v, context_key=k) for v in vals]
            result[k] = redacted_vals
        return result

    # ------------------------------------------------------------------
    # MQTT redaction
    # ------------------------------------------------------------------

    def _redact_mqtt(self, event: MqttEvent) -> MqttEvent:
        msg = event.mqtt

        # Register serial values from this event BEFORE redacting topic/body,
        # so a client_id that equals a topic segment is caught even without learn().
        if msg.client_id:
            self._serial_values.add(msg.client_id)
        if msg.payload and isinstance(msg.payload, JsonBody):
            self._learn_from_json(msg.payload.value)

        # Now redact payload, topic, client_id
        redacted_payload = self._redact_body(msg.payload, context_key=None)

        # Topic — replace known serial/MAC values in path segments (None stays None)
        topic = msg.topic  # may be None
        redacted_topic = (
            self._redact_path_or_topic(topic, separator="/") if topic is not None else None
        )

        # client_id — treat as SERIAL (None stays None)
        client_id = msg.client_id
        if client_id is not None:
            client_id = self._placeholder("SERIAL", client_id)

        return MqttEvent(
            kind=event.kind,
            id=event.id,
            ts=event.ts,
            direction=event.direction,
            peer=self._redact_string_values(event.peer),
            annotation=self._redact_annotation(event.annotation),
            transport=event.transport,
            mqtt=msg.model_copy(
                update={
                    "topic": redacted_topic,
                    "payload": redacted_payload,
                    "client_id": client_id,
                }
            ),
        )

    # ------------------------------------------------------------------
    # Body / JSON tree redaction
    # ------------------------------------------------------------------

    def _redact_body(
        self,
        body: JsonBody | BinaryBody | None,
        context_key: str | None,
    ) -> JsonBody | BinaryBody | None:
        if body is None:
            return None
        if isinstance(body, BinaryBody):
            return body  # binary blobs are not examined for text secrets
        # JsonBody
        redacted_value = self._redact_json_value(body.value, context_key=None)
        return JsonBody(encoding="json", value=redacted_value)

    def _redact_json_value(self, value: Any, context_key: str | None) -> Any:
        """Recursively walk a JSON value tree and redact secrets."""
        if isinstance(value, dict):
            return {k: self._redact_json_value(v, context_key=k) for k, v in value.items()}
        if isinstance(value, list):
            return [self._redact_json_value(item, context_key=context_key) for item in value]
        if isinstance(value, str):
            return self._redact_string_in_context(value, context_key)
        # bool must be checked before int — isinstance(True, int) is True in Python
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)) and context_key is not None:
            return self._redact_numeric_in_context(value, context_key)
        # bool, None — not redacted
        return value

    def _redact_numeric_in_context(self, value: int | float, context_key: str) -> Any:
        """Redact a numeric value if its key classifies it as sensitive."""
        ptype = _classify_key(context_key)
        if ptype in ("SERIAL", "LOCATION", "PASSWORD"):
            return self._placeholder(ptype, str(value))
        return value

    def _redact_string_in_context(self, value: str, context_key: str | None) -> str:
        """Redact a string value given the JSON key it was found under."""
        if not value:
            return value

        # --- Field-name based detectors (highest priority) ---
        if context_key is not None:
            ptype = _classify_key(context_key)
            if ptype == "SERIAL":
                # Register the raw value so it can be found in paths/topics later
                if value:
                    self._serial_values.add(value)
                return self._placeholder("SERIAL", value)
            if ptype is not None:
                return self._placeholder(ptype, value)

        # --- Pattern-based detectors ---
        # Try JWT / token patterns on the whole string
        if _JWT_RE.fullmatch(value):
            return self._placeholder("TOKEN", value)
        if _EMAIL_RE.fullmatch(value):
            return self._placeholder("EMAIL", value)
        if _MAC_RE.fullmatch(value):
            return self._placeholder("MAC", value)

        # Scan for embedded patterns within the string
        return self._redact_string_values(value)

    def _redact_path_or_topic(self, text: str, separator: str) -> str:
        """Replace known serial values and device-IDs in path/topic segments.

        Only replaces whole segments (split by *separator*); never touches
        content inside an existing ``<TYPE_n>`` placeholder.
        None is handled at the call site; this method always receives a str.
        """
        if not text:
            return text
        segments = text.split(separator)
        result: list[str] = []
        for seg in segments:
            if not seg:
                result.append(seg)
                continue
            # Already a placeholder — leave alone
            if _PLACEHOLDER_RE.fullmatch(seg):
                result.append(seg)
                continue
            if seg in self._serial_values:
                result.append(self._placeholder("SERIAL", seg))
            else:
                # Apply general string-level redaction for MACs, emails, etc.
                result.append(self._redact_string_values(seg))
        return separator.join(result)

    def _redact_string_values(self, text: str) -> str:
        """Replace all secret patterns found inside an arbitrary string.

        Processes patterns in a fixed order to avoid double-substitution:
        JWT → MAC → EMAIL → LOCATION → known serial values → high-entropy tokens.

        Skips regions that are already ``<TYPE_n>`` placeholders.
        """
        if not text:
            return text

        # 1. Known serial values that appear verbatim (whole-word or whole-segment)
        for serial_val in sorted(self._serial_values, key=len, reverse=True):
            if not serial_val:
                continue
            # Only replace as whole words using \b boundaries
            escaped = re.escape(serial_val)
            replacement = self._placeholder("SERIAL", serial_val)
            text = re.sub(
                r"(?<![A-Za-z0-9_])" + escaped + r"(?![A-Za-z0-9_])",
                replacement,
                text,
            )

        # 1b. Owner-registered secrets of other types
        for secret, type_name in sorted(self._known_secrets.items(), key=lambda kv: -len(kv[0])):
            text = re.sub(
                r"(?<![A-Za-z0-9_])" + re.escape(secret) + r"(?![A-Za-z0-9_])",
                self._placeholder(type_name, secret),
                text,
            )

        # 2. JWT (before generic token scan so the dot-separated structure is handled)
        text = _JWT_RE.sub(lambda m: self._placeholder("TOKEN", m.group(0)), text)

        # 3. MAC addresses
        text = _MAC_RE.sub(lambda m: self._placeholder("MAC", m.group(0)), text)

        # 4. Email addresses
        text = _EMAIL_RE.sub(lambda m: self._placeholder("EMAIL", m.group(0)), text)

        # 5. Location coordinates with > 2 decimal places
        text = _LOCATION_RE.sub(lambda m: self._placeholder("LOCATION", m.group(0)), text)

        # 6. High-entropy base64url tokens (remaining long alphanum runs)
        # Skip over existing placeholders
        def _replace_token(m: re.Match[str]) -> str:
            s = m.group(0)
            # Don't re-redact placeholder content
            if _PLACEHOLDER_RE.fullmatch(s):
                return s
            if _looks_like_token(s):
                return self._placeholder("TOKEN", s)
            return s

        text = _B64URL_TOKEN_RE.sub(_replace_token, text)

        return text

    # ------------------------------------------------------------------
    # Placeholder allocation
    # ------------------------------------------------------------------

    def _placeholder(self, type_name: str, value: str) -> str:
        """Return the placeholder for *value* under *type_name*, allocating a
        new one if this value hasn't been seen before (CAP-3.2)."""
        if value in self._map:
            return self._map[value]
        n = self._counters.get(type_name, 0) + 1
        self._counters[type_name] = n
        placeholder = f"<{type_name}_{n}>"
        self._map[value] = placeholder
        return placeholder


# ---------------------------------------------------------------------------
# Map persistence (CAP-3.3, GRD-4)
# ---------------------------------------------------------------------------

#: Default directory for redaction maps — outside ``captures/``, local only.
MAPS_DIR: Path = Path.home() / ".revenant" / "maps"

# Valid capture_id pattern (blocks path traversal via "../")
_CAPTURE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def save_map(redactor: Redactor, capture_id: str, maps_dir: Path | None = None) -> str:
    """Persist *redactor*'s map to ``<maps_dir>/<capture_id>.json`` and return
    its SHA-256 hex digest (suitable for ``CaptureHeader.redaction_map_sha256``).

    The map file is written outside ``captures/`` and is never committed to the
    repository (GRD-4).  Only the returned digest goes into the capture header.

    Args:
        redactor:   The ``Redactor`` instance that processed the capture.
        capture_id: A short identifier for the capture (e.g. the capture filename
                    stem).  Must match ``^[A-Za-z0-9][A-Za-z0-9._-]*$``.
        maps_dir:   Override directory; defaults to ``~/.revenant/maps/``.

    Returns:
        The SHA-256 hex digest of the serialised map (64 hex characters).

    Raises:
        ValueError: If *capture_id* does not match the allowed pattern
                    (blocks path traversal attacks like ``../x``).
    """
    if not _CAPTURE_ID_RE.fullmatch(capture_id):
        raise ValueError(
            f"capture_id {capture_id!r} is invalid. "
            "It must match ^[A-Za-z0-9][A-Za-z0-9._-]*$ "
            "(no path separators, dots-only names, or traversal sequences)."
        )

    target_dir = maps_dir if maps_dir is not None else MAPS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    map_path = target_dir / f"{capture_id}.json"
    # Use the same serialisation as map_digest() so the stored file's SHA-256
    # matches what goes into CaptureHeader.redaction_map_sha256 (CAP-3.3).
    serialised = json.dumps(redactor.map(), sort_keys=True, ensure_ascii=True)
    map_path.write_text(serialised, encoding="utf-8")

    return hashlib.sha256(serialised.encode()).hexdigest()


def load_map(capture_id: str, maps_dir: Path | None = None) -> dict[str, str] | None:
    """Load a previously saved redaction map for *capture_id*.

    Returns the map dict on success, or ``None`` if no map file exists.
    When ``None`` is returned the caller should start a fresh ``Redactor``;
    placeholders will restart at ``_1`` and the capture-header digest will
    differ from the original (documented behaviour, not an error).

    Args:
        capture_id: The identifier used when ``save_map`` was called.
        maps_dir:   Override directory; defaults to ``~/.revenant/maps/``.
    """
    target_dir = maps_dir if maps_dir is not None else MAPS_DIR
    map_path = target_dir / f"{capture_id}.json"
    if not map_path.exists():
        return None
    return json.loads(map_path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
