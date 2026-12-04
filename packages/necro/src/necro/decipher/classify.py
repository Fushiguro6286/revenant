"""Response-rule classifier (DEC-4.1 .. DEC-4.6).

Fixed precedence: echo > state > derived > constant > volatile > unknown. Pure and
deterministic: fields, sources and variables are visited in sorted order. Fields that fit no
rule are reported as ``unknown`` for the user; the classifier never guesses.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from necro.contracts.capture import JsonBody
from necro.contracts.grave import (
    ConstantRule,
    DerivedRule,
    EchoRule,
    FieldRule,
    Provenance,
    StateRule,
    UnknownRule,
    VolatileFormat,
    VolatileRule,
)
from necro.decipher.split import HttpPair

_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:?\d{2})?")
_HEX = re.compile(r"(0x)?[0-9a-fA-F]{16,}")
_B64 = re.compile(r"[A-Za-z0-9+/_-]{16,}={0,2}")
_TOKEN = re.compile(r"[A-Za-z0-9._~-]{16,}")
_MIN_ENTROPY = 3.0  # bits per character, for the token format
_TOKEN_PLACEHOLDER = re.compile(r"<TOKEN_\d+>")  # GRD-4 typed placeholder for a redacted secret


@dataclass(frozen=True)
class _Sample:
    index: int  # index into the original pairs (and into each state series)
    request_id: str
    response_id: str
    request: dict[str, Any]
    response: dict[str, Any]  # flattened: nested objects become dotted paths


def _key(value: Any) -> str:
    """Type-strict canonical form, so 1, 1.0 and True are all different."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _object(body: object) -> dict[str, Any] | None:
    if isinstance(body, JsonBody) and isinstance(body.value, dict):
        return {str(k): v for k, v in body.value.items()}
    return None


def _flatten(value: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    """Nested objects become dotted leaf paths (``{"a": {"b": 1}}`` -> ``{"a.b": 1}``).

    Empty objects, lists and objects with a "." in a key stay leaves, so a path never splits
    ambiguously.
    """
    out: dict[str, Any] = {}
    for k, v in value.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict) and v and not any("." in str(x) for x in v):
            out.update(_flatten({str(x): y for x, y in v.items()}, f"{key}."))
        else:
            out[key] = v
    return out


def _samples(pairs: Sequence[HttpPair]) -> list[_Sample]:
    out: list[_Sample] = []
    for i, p in enumerate(pairs):
        if p.request is None or p.response is None:
            continue
        req = _object(p.request.http.body)
        resp = _object(p.response.http.body)
        if req is None or resp is None:
            continue
        out.append(_Sample(i, p.request.id, p.response.id, req, _flatten(resp)))
    return out


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _entropy(s: str) -> float:
    from math import log2

    n = len(s)
    return -sum((c / n) * log2(c / n) for c in (s.count(ch) for ch in set(s)))


def _volatile_format(values: list[Any]) -> VolatileFormat | None:
    if all(_is_int(v) for v in values):
        distinct = len(set(values))
        if distinct < 2:
            return None
        if all(1_000_000_000 <= v < 10_000_000_000 for v in values):
            return "epoch_s"
        if all(1_000_000_000_000 <= v < 10_000_000_000_000 for v in values):
            return "epoch_ms"
        pairs = list(zip(values, values[1:], strict=False))
        if all(a <= b for a, b in pairs) or all(a >= b for a, b in pairs):
            return "int"
        return None
    if all(isinstance(v, str) for v in values) and len(set(values)) >= 2:
        for fmt, rx in (("uuid", _UUID), ("iso8601", _ISO)):
            if all(rx.fullmatch(v) for v in values):
                return fmt  # type: ignore[return-value]
        if all(_HEX.fullmatch(v) for v in values):
            return "hex"
        if all(_B64.fullmatch(v) and _entropy(v) >= _MIN_ENTROPY for v in values):
            return "base64"
        if all(_TOKEN.fullmatch(v) and _entropy(v) >= _MIN_ENTROPY for v in values):
            return "token"
    return None


def _prov(samples: Sequence[_Sample], confidence: float) -> Provenance:
    ids = sorted({s.request_id for s in samples} | {s.response_id for s in samples})
    return Provenance(event_ids=ids, confidence=confidence, source="observed")


def classify(pairs: Sequence[HttpPair], state: Mapping[str, Sequence[Any]]) -> list[FieldRule]:
    """Classify every top-level response body field, sorted by path.

    ``state[var][i]`` is the value in effect when ``pairs[i]`` was answered.
    """
    samples = _samples(pairs)
    if not samples:
        return []
    n = len(samples)
    confidence = n / (n + 2)
    fields = sorted({k for s in samples for k in s.response})
    req_fields = sorted({k for s in samples for k in s.request})
    usable_state = sorted(v for v, series in state.items() if len(series) == len(pairs))
    rules: list[FieldRule] = []

    for f in fields:
        path = f"body.{f}"
        if any(f not in s.response for s in samples):
            rules.append(UnknownRule(kind="unknown", path=path, provenance=_prov(samples, 0.0)))
            continue
        values = [s.response[f] for s in samples]
        keys = [_key(v) for v in values]
        rule: FieldRule | None = None

        # echo: equals the same request field in every sample, and that field varies.
        for g in req_fields:
            if all(g in s.request for s in samples):
                gk = [_key(s.request[g]) for s in samples]
                if gk == keys and len(set(gk)) >= 2:
                    rule = EchoRule(
                        kind="echo",
                        path=path,
                        source=f"request.body.{g}",
                        provenance=_prov(samples, confidence),
                    )
                    break

        # state: equals the last commanded value of a variable that actually changes.
        if rule is None:
            for var in usable_state:
                sk = [_key(state[var][s.index]) for s in samples]
                if sk == keys and len(set(sk)) >= 2:
                    rule = StateRule(
                        kind="state", var=var, path=path, provenance=_prov(samples, confidence)
                    )
                    break

        # derived: request field plus a constant positive integer.
        if rule is None and all(_is_int(v) for v in values):
            for g in req_fields:
                if not all(_is_int(s.request.get(g)) for s in samples):
                    continue
                diffs = {v - s.request[g] for v, s in zip(values, samples, strict=True)}
                sources = {s.request[g] for s in samples}
                if len(diffs) == 1 and len(sources) >= 2 and next(iter(diffs)) > 0:
                    rule = DerivedRule(
                        kind="derived",
                        path=path,
                        expr=f"request.body.{g} + {next(iter(diffs))}",
                        provenance=_prov(samples, confidence),
                    )
                    break

        # A lone redacted secret: one observation cannot show variation, but the redactor typed
        # the value as a token, and tokens are issued per session. Lower confidence.
        if (
            rule is None
            and n == 1
            and isinstance(values[0], str)
            and _TOKEN_PLACEHOLDER.fullmatch(values[0])
        ):
            rule = VolatileRule(
                kind="volatile", path=path, format="token", provenance=_prov(samples, 0.5)
            )
        if rule is None and len(set(keys)) == 1:
            rule = ConstantRule(
                kind="constant", path=path, value=values[0], provenance=_prov(samples, confidence)
            )

        if rule is None:
            fmt = _volatile_format(values)
            if fmt is not None:
                rule = VolatileRule(
                    kind="volatile", path=path, format=fmt, provenance=_prov(samples, 0.6)
                )

        if rule is None:
            rule = UnknownRule(kind="unknown", path=path, provenance=_prov(samples, 0.0))
        rules.append(rule)

    return rules
