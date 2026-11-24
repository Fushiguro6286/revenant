# Design Document: Epitaph writer

## Overview

```mermaid
flowchart LR
  GM[grave.json] --> P[prompt builder<br/>Grave Model + ≤8 redacted examples]
  P --> V{redaction verifier}
  V -- secret found --> X[abort]
  V -- clean --> L[LlmProvider<br/>bedrock / anthropic / replay]
  L --> SV[validate Semantics + draft requirements]
  SV --> M[merge: ids from grave elements,<br/>template fill for gaps]
  M --> E[epitaph.md + semantics in grave.json]
```

Requirement ids are derived deterministically from Grave Model elements (area = endpoint or
state-variable short name, n = order of first appearance), so the LLM only supplies wording.
That makes ids stable (EPI-4.2) and lets Proof of Life tag properties before the LLM runs.

## Components and Interfaces

- `necro.llm.LlmProvider` protocol: `complete(request: LlmRequest) -> LlmResult(text, backend, model, usage)`.
  Implementations: `BedrockProvider`, `AnthropicProvider`, `ReplayProvider(fixtures_dir)`.
  Default live model is the latest Claude model available on the chosen backend (configured via
  env; see `.env.example`). Recording mode writes new replay fixtures.
- `necro.epitaph.build_prompt(grave, examples) -> LlmRequest`
- `necro.epitaph.write(grave, provider) -> (epitaph_md, Semantics | None)`
- Replay fixtures: `packages/necro/fixtures/llm/<sha256>.json`.

## Data Models

`Semantics` in `contracts/grave-model.schema.json`; Epitaph is Markdown:

```
## REQ-HB-1  (grave: rule mt-hb → mt-hb-ack)
WHEN the device publishes a heartbeat THE resurrected cloud SHALL reply with an
acknowledgement echoing the heartbeat's sequence number.
```

## Correctness Properties

### Property PROP-EPI-1: Every rule and state variable is specified

*For any* Grave Model, every response rule and every state variable is referenced by at least one
Epitaph requirement, whatever the LLM returned (including empty or garbage output).

**Validates: Requirements EPI-4.3, EPI-4.1**

### Property PROP-EPI-2: Requirement ids are stable

*For any* Grave Model, regenerating the Epitaph yields the same id set, and adding a new element
adds ids without renumbering existing ones.

**Validates: Requirements EPI-4.2**

### Property PROP-EPI-3: Secrets never reach a provider

*For any* prompt into which an unredacted secret pattern is injected, the provider is never called
and the call fails with a redaction error.

**Validates: Requirements EPI-2.2, EPI-2.1**

### Property PROP-EPI-4: Replay is deterministic and strict

*For any* recorded request, the replay backend returns the same result every time; *for any*
unrecorded request, it raises an error naming the request hash.

**Validates: Requirements EPI-1.2, EPI-1.3**

### Property PROP-EPI-5: LLM output cannot change deterministic rules

*For any* Grave Model and any LLM output (valid or not), the response rules after `write()` are
identical to the rules before it, and invalid semantics are dropped.

**Validates: Requirements EPI-3.1, EPI-3.2**

## Error Handling

Provider timeout or error: surface it in the ritual stream (`ritual.error`) with the backend name;
the Epitaph falls back to template wording only if the user chooses "continue without LLM", and is
then labelled `llm_backend: none`.

## Testing Strategy

Properties above use a fake provider that returns Hypothesis-generated text; `replay` fixtures for
the end-to-end pipeline in CI. Before writing provider code, read the current Anthropic and
Bedrock SDK docs (claude-api skill in Claude Code).
