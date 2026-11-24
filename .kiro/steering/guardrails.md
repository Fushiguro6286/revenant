---
inclusion: always
---

# Guardrails (non-negotiable)

REVENANT is a right-to-repair interoperability tool for devices the user owns. Every agent, hook,
spec task and line of code must respect these rules. Specs cite them by id. If a task cannot be
done within them, stop and say so. Never weaken a rule to make a test pass.

| Id | Rule | Enforced by |
|---|---|---|
| **GRD-1** | **Observed traffic only.** Work only from network traffic recorded on the owner's own network. No firmware dumping, decompiling or disassembly of vendor firmware or apps, in the product or in how we build it. | Exorcist review hook; code review |
| **GRD-2** | **Never circumvent protection.** No TLS certificate-pinning bypass, no breaking encryption, no DRM, licence or auth circumvention. If a device validates its cloud's certificate, or payloads are encrypted at the application layer (handshake failures, payload entropy), stop and mark the device a **Sealed Tomb** with a plain-language reason. The refusal is a visible feature. | `exhume-capture` CAP-4; `Tomb` contract requires `sealed_reason` |
| **GRD-3** | **Run locally.** Resurrected servers bind to localhost or an explicitly chosen LAN interface. Nothing phones home. | `necromancer-codegen` GEN-2.3, GEN-4.2 |
| **GRD-4** | **Redact before any LLM sees anything.** Tokens, passwords, API keys, Wi-Fi credentials, emails, precise location, MACs and serials become consistent typed placeholders (`<TOKEN_1>`, `<SERIAL_1>`). Raw captures never leave the machine; the redaction map is stored locally only. | `exhume-capture` CAP-3; `epitaph-writer` EPI-2; CI redaction verifier |
| **GRD-5** | **Owner attestation.** An explicit "I own this device" confirmation per device in UI and CLI. | `CaptureHeader.owner_attested` is `const: true`; CAP-5.1 |
| **GRD-6** | **The public demo is never a capture tool.** In `DEMO_MODE` network capture and proxying are disabled entirely. Uploads, if enabled, are size-limited, schema-validated and processed in memory. | `graveyard-ui` UI-4.2 |
| **GRD-7** | **Honest legal framing.** The README carries a short interoperability / right-to-repair note that says it is not legal advice. | `revenant-power` PWR-5.3 |

## Also always true

- **Anti-rigging:** nothing under `packages/necro` or `services/` may import from or read
  `devices/` (GhostCorp ground truth lives in `devices/ghostcorp/sealed/`). The
  `protocol-archaeologist` agent is denied `devices/ghostcorp/**`. `test_isolation.py` enforces it.
- **Honesty:** the UI always shows which LLM backend produced a result (`bedrock`, `anthropic`,
  `replay`). Séance (post-mortem) recipes are always labelled lower confidence. Never present
  replayed or simulated output as live.
- **No secrets in the repo**, images or fixtures. Fixtures use placeholders only.
- **Generated code never runs `eval`/`exec`/shell on captured data**; captured strings are escaped.
