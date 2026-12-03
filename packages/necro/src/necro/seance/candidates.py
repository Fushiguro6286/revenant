"""Candidate response generator for the séance (SEA-2.1).

``candidates(request_type, schema, hints)`` yields responses to try for one request type, in
prior order (most likely to work first):

1. ``ECHO``: a JSON object echoing the request's id/nonce-like fields (filled at serve time).
2. ``OK_TRUE``: ``{"ok": true}``.
3. ``EMPTY_200``: HTTP 200 with an empty body.
4. ``CONVENTION``: common cloud reply shapes, request-type specific ones first.
5. ``LLM_HINT``: JSON objects suggested by the LLM (redacted data only, GRD-4).
6. ``PASTED_DOC``: JSON examples extracted from community documentation the user pasted.

Hints and pasted documents are untrusted data: size-limited, parsed only with ``json.loads``
(never evaluated), required to be JSON objects, and dropped if they contain anything that looks
like an unredacted secret. Output is deterministic: same input, byte-identical candidates, and
exact duplicates are removed keeping the earliest (highest prior) one.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from necro.capture.redact import (
    _EMAIL_RE,
    _JWT_RE,
    _LOCATION_RE,
    _MAC_RE,
    _looks_like_token,
)

MAX_DOC_BYTES = 65_536
MAX_DOCS = 8
MAX_BODY_BYTES = 4_096
MAX_LLM_HINTS = 16
MAX_SCHEMA_FIELDS = 256

_ID_EXACT = frozenset({"nonce", "seq", "sequence", "challenge", "serial", "cookie"})
_WORD_RE = re.compile(r"[A-Za-z0-9_\-]{20,}")
_FENCE_RE = re.compile(r"```[A-Za-z0-9_-]*\n(.*?)```", re.DOTALL)


class CandidateSource(StrEnum):
    """Where a candidate came from; declaration order is the prior order."""

    ECHO = "echo"
    OK_TRUE = "ok_true"
    EMPTY_200 = "empty_200"
    CONVENTION = "convention"
    LLM_HINT = "llm_hint"
    PASTED_DOC = "pasted_doc"


@dataclass(frozen=True)
class Hints:
    """Extra inputs. ``llm`` entries must already be redacted JSON object strings."""

    llm: Sequence[str] = ()
    docs: Sequence[str] = ()


@dataclass(frozen=True)
class Candidate:
    source: CandidateSource
    status: int
    body: bytes
    echo: tuple[str, ...] = field(default=())

    def render(self, request: Mapping[str, Any] | None = None) -> bytes:
        """Response body to serve. Echo candidates copy their fields from the live request."""
        if not self.echo:
            return self.body
        req = request or {}
        try:
            return _canon({k: req[k] for k in self.echo if k in req}).encode()
        except (TypeError, ValueError):
            return b"{}"


def _canon(obj: object) -> str:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )


def _is_id_like(name: str) -> bool:
    norm = name.lower().replace("_", "").replace("-", "")
    return norm in _ID_EXACT or norm.endswith("id")


def _echo_fields(schema: Mapping[str, Any] | None) -> tuple[str, ...]:
    props = schema.get("properties") if schema else None
    if not isinstance(props, Mapping):
        return ()
    names = sorted(k for k in list(props)[:MAX_SCHEMA_FIELDS] if isinstance(k, str))
    return tuple(n for n in names if _is_id_like(n))


def _looks_secret(text: str) -> bool:
    if any(rx.search(text) for rx in (_JWT_RE, _EMAIL_RE, _MAC_RE, _LOCATION_RE)):
        return True
    return any(_looks_like_token(w) for w in _WORD_RE.findall(text))


def _reject_constant(name: str) -> object:
    raise ValueError(name)


def _safe_object(text: str) -> bytes | None:
    """Canonical bytes of ``text`` if it is a small, secret-free JSON object, else None."""
    if len(text) > MAX_BODY_BYTES:
        return None
    try:
        obj = json.loads(text, parse_constant=_reject_constant)
        if not isinstance(obj, dict):
            return None
        canon = _canon(obj)
    except (ValueError, RecursionError):
        return None
    if len(canon) > MAX_BODY_BYTES or _looks_secret(canon):
        return None
    return canon.encode()


def _doc_snippets(doc: str) -> Iterator[str]:
    if len(doc.encode("utf-8", "replace")) > MAX_DOC_BYTES:
        return
    yield doc.strip()
    for m in _FENCE_RE.finditer(doc):
        yield m.group(1).strip()
    for line in doc.splitlines():
        s = line.strip()
        if s.startswith("{"):
            yield s


_SPECIFIC: tuple[tuple[tuple[str, ...], tuple[dict[str, Any], ...]], ...] = (
    (
        ("regist", "activat", "bind", "provision", "pair", "login", "auth"),
        ({"status": "ok", "registered": True}, {"code": 0, "msg": "ok"}, {"result": "success"}),
    ),
    (
        ("heartbeat", "ping", "keepalive", "alive", "status", "report", "telemetry"),
        ({"status": "ok"}, {"code": 0}, {"success": True}),
    ),
    (("time", "ntp", "clock"), ({"time": 0}, {"timestamp": 0})),
    (("config", "setting"), ({"config": {}}, {"settings": {}})),
    (("firmware", "ota", "update", "upgrade"), ({"update": False}, {"upgrade": False})),
)
_GENERIC: tuple[dict[str, Any], ...] = (
    {"status": "ok"},
    {"success": True},
    {"code": 0, "msg": "ok"},
    {"result": "success"},
    {"error": 0},
    {"status": 200},
)


def _convention_bodies(request_type: str) -> Iterator[bytes]:
    rt = request_type.lower()
    for keys, bodies in _SPECIFIC:
        if any(k in rt for k in keys):
            for b in bodies:
                yield _canon(b).encode()
    for b in _GENERIC:
        yield _canon(b).encode()


def _raw(request_type: str, schema: Mapping[str, Any] | None, hints: Hints) -> Iterator[Candidate]:
    echo = _echo_fields(schema)
    if echo:
        yield Candidate(CandidateSource.ECHO, 200, b"{}", echo)
    yield Candidate(CandidateSource.OK_TRUE, 200, b'{"ok":true}')
    yield Candidate(CandidateSource.EMPTY_200, 200, b"")
    for body in _convention_bodies(request_type):
        yield Candidate(CandidateSource.CONVENTION, 200, body)
    for text in list(hints.llm)[:MAX_LLM_HINTS]:
        hint = _safe_object(text)
        if hint is not None:
            yield Candidate(CandidateSource.LLM_HINT, 200, hint)
    for doc in list(hints.docs)[:MAX_DOCS]:
        for snippet in _doc_snippets(doc):
            example = _safe_object(snippet)
            if example is not None:
                yield Candidate(CandidateSource.PASTED_DOC, 200, example)


def candidates(
    request_type: str,
    schema: Mapping[str, Any] | None = None,
    hints: Hints | None = None,
) -> Iterator[Candidate]:
    """Yield response candidates for ``request_type`` in prior order, without duplicates."""
    seen: set[tuple[int, bytes, tuple[str, ...]]] = set()
    for cand in _raw(request_type, schema, hints or Hints()):
        key = (cand.status, cand.body, cand.echo)
        if key not in seen:
            seen.add(key)
            yield cand
