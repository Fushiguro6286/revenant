"""Prompt builder and redaction gate.

Spec: .kiro/specs/epitaph-writer (EPI-2.1, EPI-2.2). Guardrail: GRD-4.

The prompt contains only the Grave Model and at most ``MAX_EXAMPLES`` already-redacted
events. The gate re-scans the full prompt with the capture redaction verifier before any
provider call and refuses to send anything that still looks like a secret.
"""

from __future__ import annotations

import json
from collections.abc import Sequence

from necro.capture.verify import scan_text
from necro.contracts.capture import CaptureEvent
from necro.contracts.grave import GraveModel
from necro.llm import LlmProvider, LlmRequest, LlmResult

MAX_EXAMPLES = 8

SYSTEM_PROMPT = (
    "You are the Protocol Archaeologist. You receive a Grave Model (an inferred protocol of "
    "a discontinued smart device) and a few redacted example events. Placeholders such as "
    "<TOKEN_1> are intentional. Return only JSON that adds names and descriptions; never "
    "change rules, and never guess secrets."
)


class RedactionError(ValueError):
    """Raised when a prompt still contains an unredacted secret pattern."""

    def __init__(self, findings: Sequence[tuple[int, str]]) -> None:
        self.findings = tuple(findings)
        kinds = ", ".join(sorted({kind for _, kind in self.findings}))
        super().__init__(
            f"Prompt blocked before any LLM call: unredacted {kinds} pattern(s) "
            f"at line(s) {', '.join(str(n) for n, _ in self.findings[:5])}."
        )


def _select_examples(examples: Sequence[CaptureEvent]) -> list[CaptureEvent]:
    """Pick at most MAX_EXAMPLES events: dedupe by id, sort by id, take evenly spaced ones."""
    unique = {e.id: e for e in examples}
    ordered = [unique[k] for k in sorted(unique)]
    n = len(ordered)
    if n <= MAX_EXAMPLES:
        return ordered
    return [ordered[i * n // MAX_EXAMPLES] for i in range(MAX_EXAMPLES)]


def _drop_event_ids(value: object) -> object:
    """Remove ``event_ids`` provenance lists: they cite events the model is not shown."""
    if isinstance(value, dict):
        return {k: _drop_event_ids(v) for k, v in value.items() if k != "event_ids"}
    if isinstance(value, list):
        return [_drop_event_ids(v) for v in value]
    return value


def _grave_json(grave: GraveModel) -> str:
    """Deterministic Grave Model JSON, without references to events outside the prompt."""
    data = _drop_event_ids(grave.model_dump(mode="json"))
    return json.dumps(data, indent=2, ensure_ascii=False)


def build_prompt(grave: GraveModel, examples: Sequence[CaptureEvent]) -> LlmRequest:
    """Build the request from the Grave Model and at most 8 redacted example events."""
    chosen = _select_examples(examples)
    parts = ["## Grave Model", _grave_json(grave), "", "## Example events"]
    parts.extend(e.model_dump_json(indent=2) for e in chosen)
    return LlmRequest(system=SYSTEM_PROMPT, prompt="\n".join(parts) + "\n")


def _scan_request(request: LlmRequest) -> list[tuple[int, str]]:
    findings: list[tuple[int, str]] = []
    for text in (request.system, request.prompt):
        # JSON-embedded strings escape quotes; scan the unescaped form as well.
        for variant in (text, text.replace('\\"', '"')):
            findings.extend((line, kind) for line, kind, _ in scan_text(variant))
    return sorted(set(findings))


def complete_checked(provider: LlmProvider, request: LlmRequest) -> LlmResult:
    """Scan the full request, then call the provider; raise RedactionError before any call."""
    findings = _scan_request(request)
    if findings:
        raise RedactionError(findings)
    return provider.complete(request)
