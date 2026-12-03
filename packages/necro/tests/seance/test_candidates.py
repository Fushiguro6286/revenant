"""Tests for necro.seance.candidates (SEA-2.1; GRD-4, GRD-2 inputs treated as data).

**Validates: Requirements SEA-2.1**
"""

from __future__ import annotations

import json

from hypothesis import given
from hypothesis import strategies as st
from necro.seance.candidates import (
    MAX_DOC_BYTES,
    Candidate,
    CandidateSource,
    Hints,
    candidates,
)

SCHEMA = {
    "type": "object",
    "properties": {
        "device_id": {"type": "string"},
        "nonce": {"type": "string"},
        "temp": {"type": "number"},
    },
}


def _sources(cs: list[Candidate]) -> list[CandidateSource]:
    return [c.source for c in cs]


def test_prior_order_of_sources() -> None:
    hints = Hints(llm=('{"state": "ready"}',), docs=('```json\n{"cloud": "up"}\n```',))
    cs = list(candidates("POST /v1/register", SCHEMA, hints))
    order = list(dict.fromkeys(_sources(cs)))
    assert order == [
        CandidateSource.ECHO,
        CandidateSource.OK_TRUE,
        CandidateSource.EMPTY_200,
        CandidateSource.CONVENTION,
        CandidateSource.LLM_HINT,
        CandidateSource.PASTED_DOC,
    ]
    # sources never interleave: indexes are non-decreasing in source order
    ranks = [list(CandidateSource).index(s) for s in _sources(cs)]
    assert ranks == sorted(ranks)


def test_echo_only_ids_and_nonces() -> None:
    first = next(candidates("POST /v1/register", SCHEMA, None))
    assert first.source is CandidateSource.ECHO
    assert first.echo == ("device_id", "nonce")
    body = first.render({"device_id": "<SERIAL_1>", "nonce": "n1", "temp": 3})
    assert json.loads(body) == {"device_id": "<SERIAL_1>", "nonce": "n1"}


def test_no_echo_without_id_fields() -> None:
    cs = list(candidates("GET /time", {"properties": {"temp": {}}}, None))
    assert cs[0].source is CandidateSource.OK_TRUE
    assert cs[1].status == 200 and cs[1].body == b""


def test_none_schema_ok() -> None:
    assert next(candidates("GET /x", None, None)).source is CandidateSource.OK_TRUE


def test_secret_bearing_hints_are_dropped() -> None:
    hints = Hints(
        llm=('{"mail": "someone@example.com"}', '{"mac": "aa:bb:cc:dd:ee:ff"}', '{"k": "ok"}'),
        docs=(
            '{"auth": "eyJhbGciOiJIUzI1NiIsInR5cCI6.eyJzdWIiOiIxMjM0NTY3ODkwIiwi'
            '.abcdefghijklmnopqrstuvwx"}',
        ),
    )
    bodies = [c.body for c in candidates("GET /x", None, hints)]
    assert b"example.com" not in b"".join(bodies)
    assert b"aa:bb" not in b"".join(bodies)
    assert b"eyJ" not in b"".join(bodies)
    assert b'{"k":"ok"}' in bodies


def test_placeholders_in_hints_are_kept() -> None:
    hints = Hints(llm=('{"token": "<TOKEN_1>"}',))
    assert any(c.body == b'{"token":"<TOKEN_1>"}' for c in candidates("GET /x", None, hints))


def test_non_object_and_oversized_hints_ignored() -> None:
    hints = Hints(llm=("[1,2]", "not json", '{"a":"' + "x" * 10_000 + '"}'))
    got = [c for c in candidates("GET /x", None, hints) if c.source is CandidateSource.LLM_HINT]
    assert not got


def test_docs_are_size_limited_and_never_executed() -> None:
    big = '{"a": 1}' + " " * MAX_DOC_BYTES
    hints = Hints(docs=(big, "__import__('os').system('x')", '{"a": 1}'))
    docs = [c for c in candidates("GET /x", None, hints) if c.source is CandidateSource.PASTED_DOC]
    assert [c.body for c in docs] == [b'{"a":1}']


def test_no_duplicate_responses() -> None:
    cs = list(candidates("POST /v1/register", SCHEMA, Hints(llm=('{"ok": true}',))))
    keys = [(c.status, c.body, c.echo) for c in cs]
    assert len(keys) == len(set(keys))


@given(
    rt=st.text(max_size=40),
    llm=st.lists(st.text(max_size=80), max_size=5),
    docs=st.lists(st.text(max_size=200), max_size=3),
)
def test_deterministic_and_total(rt: str, llm: list[str], docs: list[str]) -> None:
    """Same input yields byte-identical candidates; arbitrary text never raises."""
    h = Hints(llm=tuple(llm), docs=tuple(docs))
    a = [(c.source, c.status, c.body, c.echo) for c in candidates(rt, SCHEMA, h)]
    b = [(c.source, c.status, c.body, c.echo) for c in candidates(rt, SCHEMA, h)]
    assert a == b
    for _, _, body, _ in a:
        assert body == b"" or isinstance(json.loads(body), dict)
