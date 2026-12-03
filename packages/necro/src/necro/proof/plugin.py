"""Proof of Life pytest plugin and result collector (POL-4.1, POL-4.2, POL-6.2).

`ProofCollector` gathers property results keyed by Epitaph requirement id and builds a
`Proof`. The pytest plugin hooks (load with `-p necro.proof.plugin`) register the
`requirement` / `property_kind` markers and, when `--proof-context` and `--proof-out` are
given, record every marked test and write `proof.json` at session end.

Output is deterministic: requirements are sorted by id, properties keep recording order,
and the timestamp is supplied by the caller.
"""

import json
import os
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

import pytest

from necro.contracts.proof import (
    Counterexample,
    Coverage,
    Proof,
    PropertyResult,
    RequirementResult,
    Summary,
)

from .profiles import ENV_VAR, selected_profile

PROOF_FILENAME = "proof.json"
Kind = Literal["replay", "stateful", "device-loop", "device-progress"]
Status = Literal["passed", "failed", "error", "skipped"]


class ProofCollector:
    """Collects property results by requirement id and held-out coverage."""

    def __init__(
        self,
        recipe_id: str,
        requirements: Mapping[str, str],
        observed: Mapping[str, Iterable[str]],
    ) -> None:
        self.recipe_id = recipe_id
        self.requirements = dict(requirements)
        self.observed = {rt: set(fields) for rt, fields in observed.items()}
        self._exercised: dict[str, set[str]] = {}
        self._results: list[PropertyResult] = []

    def exercise(self, request_type: str, fields: Iterable[str]) -> None:
        """Mark a request type and some of its fields as exercised by held-out traffic."""
        if request_type not in self.observed:
            return
        known = self.observed[request_type]
        self._exercised.setdefault(request_type, set()).update(f for f in fields if f in known)

    def record(
        self,
        *,
        property_id: str,
        title: str,
        requirement_ids: Iterable[str],
        kind: Kind,
        status: Status,
        examples_run: int,
        duration_ms: int,
        counterexample: Mapping[str, Any] | None = None,
    ) -> None:
        if any(r.id == property_id for r in self._results):
            raise ValueError(f"property {property_id!r} recorded twice")
        self._results.append(
            PropertyResult(
                id=property_id,
                title=title,
                requirement_ids=list(requirement_ids),
                kind=kind,
                status=status,
                examples_run=examples_run,
                duration_ms=duration_ms,
                counterexample=(
                    Counterexample.model_validate(dict(counterexample))
                    if counterexample is not None
                    else None
                ),
            )
        )

    def _requirement_results(self) -> list[RequirementResult]:
        out: list[RequirementResult] = []
        for rid in sorted(self.requirements):
            props = [p for p in self._results if rid in p.requirement_ids]
            statuses = {p.status for p in props}
            status: Literal["proven", "failed", "unproven"]
            if statuses & {"failed", "error"}:
                status = "failed"
            elif "passed" in statuses:
                status = "proven"
            else:
                status = "unproven"  # no properties, or only skipped ones
            out.append(
                RequirementResult(
                    id=rid,
                    text=self.requirements[rid],
                    status=status,
                    property_ids=[p.id for p in props],
                )
            )
        return out

    def coverage(self) -> Coverage:
        return Coverage(
            request_types_total=len(self.observed),
            request_types_exercised=len(self._exercised),
            fields_total=sum(len(f) for f in self.observed.values()),
            fields_exercised=sum(len(f) for f in self._exercised.values()),
        )

    def build(
        self,
        *,
        profile: str,
        llm_backend: str,
        confidence: str,
        generated_at: datetime,
    ) -> Proof:
        return Proof.model_validate(
            {
                "proof_version": 1,
                "recipe_id": self.recipe_id,
                "generated_at": generated_at,
                "confidence": confidence,
                "hypothesis_profile": profile,
                "llm_backend": llm_backend,
                "requirements": [r.model_dump() for r in self._requirement_results()],
                "properties": [p.model_dump() for p in self._results],
                "coverage": self.coverage().model_dump(),
                "summary": Summary(
                    passed=sum(p.status == "passed" for p in self._results),
                    total=len(self._results),
                ).model_dump(),
            }
        )

    def write(self, directory: Path, **build_kwargs: Any) -> Path:
        proof = self.build(**build_kwargs)
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / PROOF_FILENAME
        path.write_text(
            json.dumps(proof.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return path


# --- pytest plugin hooks -------------------------------------------------------------------

_COLLECTOR_KEY = pytest.StashKey[ProofCollector]()


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("proof-of-life")
    group.addoption("--proof-out", default=None, help="directory to write proof.json into")
    group.addoption(
        "--proof-context",
        default=None,
        help='JSON file: {"recipe_id", "requirements": {id: text}, "observed": {type: [fields]}}',
    )
    group.addoption("--proof-llm-backend", default="replay")
    group.addoption("--proof-confidence", default="replay-proven")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "requirement(id): Epitaph requirement id a property test proves, e.g. REQ-HB-1"
    )
    config.addinivalue_line(
        "markers",
        "property_kind(kind): replay, stateful, device-loop or device-progress",
    )
    ctx_path = config.getoption("--proof-context", default=None)
    if ctx_path and config.getoption("--proof-out", default=None):
        ctx = json.loads(Path(ctx_path).read_text(encoding="utf-8"))
        config.stash[_COLLECTOR_KEY] = ProofCollector(
            ctx["recipe_id"], ctx["requirements"], ctx["observed"]
        )


def get_collector(config: pytest.Config) -> ProofCollector | None:
    return config.stash.get(_COLLECTOR_KEY, None)


def _shrunk(exc: BaseException | None) -> dict[str, list[str]] | None:
    """The minimal failing example Hypothesis attaches to the exception as notes, if any."""
    notes = getattr(exc, "__notes__", None)
    if not notes:
        return None
    lines = [line for note in notes for line in str(note).splitlines() if line.strip()]
    return {"falsifying_example": lines[:50]} if lines else None


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Any:
    outcome = yield
    report: pytest.TestReport = outcome.get_result()
    collector = get_collector(item.config)
    req_marks = list(item.iter_markers("requirement"))
    if collector is None or not req_marks:
        return
    failed_setup = report.when == "setup" and report.outcome != "passed"
    if report.when != "call" and not failed_setup:
        return
    kind_mark = item.get_closest_marker("property_kind")
    kind = cast(Kind, kind_mark.args[0] if kind_mark else "replay")
    status: Status
    counterexample: dict[str, Any] | None = None
    if report.outcome == "passed":
        status = "passed"
    elif report.outcome == "skipped":
        status = "skipped"
    else:
        is_assert = call.excinfo is not None and call.excinfo.errisinstance(AssertionError)
        status = "failed" if report.when == "call" and is_assert else "error"
        message = str(call.excinfo.value) if call.excinfo else "failed"
        if status == "failed":
            counterexample = {
                "shrunk": _shrunk(call.excinfo.value if call.excinfo else None),
                "message": message[:500],
                "seed": None,
            }
        else:
            status = "error"
    ids = [str(a) for m in req_marks for a in m.args]
    if status == "error":
        counterexample = None
    collector.record(
        property_id=item.nodeid,
        title=item.name,
        requirement_ids=ids,
        kind=kind,
        status=status,
        examples_run=0,
        duration_ms=int(report.duration * 1000),
        counterexample=counterexample,
    )


def pytest_sessionfinish(session: pytest.Session) -> None:
    config = session.config
    collector = get_collector(config)
    if collector is None:
        return
    collector.write(
        Path(config.getoption("--proof-out")),
        profile=selected_profile(os.environ),  # POL-6.2: record HYPOTHESIS_PROFILE
        llm_backend=config.getoption("--proof-llm-backend"),
        confidence=config.getoption("--proof-confidence"),
        generated_at=datetime.now(UTC),
    )


__all__ = ["ENV_VAR", "ProofCollector", "get_collector"]
