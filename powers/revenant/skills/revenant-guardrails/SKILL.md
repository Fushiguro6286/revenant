---
name: revenant-guardrails
description: The non-negotiable REVENANT guardrails (GRD-1 to GRD-7). Use before any capture, inference, codegen or recipe work, and when deciding whether to refuse a device.
---

# REVENANT guardrails

REVENANT is a right-to-repair interoperability tool for devices the user owns. If a task cannot
be done within these rules, stop and say so. Never weaken a rule to make a test pass.

- **GRD-1 Observed traffic only.** Work only from traffic recorded on the owner's own network. No
  firmware dumping, decompiling or disassembly of vendor firmware or apps.
- **GRD-2 Never circumvent protection.** No certificate-pinning bypass, no breaking encryption, no
  DRM, licence or auth circumvention. If a device validates its cloud's certificate or encrypts
  payloads at the application layer, mark it a **Sealed Tomb** with a plain-language reason.
- **GRD-3 Run locally.** Resurrected servers bind to localhost or an explicitly chosen LAN
  interface. Nothing phones home.
- **GRD-4 Redact before any LLM sees anything.** Tokens, passwords, keys, Wi-Fi credentials,
  emails, precise location, MACs and serials become consistent typed placeholders. Raw captures
  and the redaction map never leave the machine.
- **GRD-5 Owner attestation.** An explicit "I own this device" confirmation per device.
- **GRD-6 The public demo is never a capture tool.** In demo mode, capture and proxying are off.
- **GRD-7 Honest legal framing.** This is an interoperability and right-to-repair tool. It is
  not legal advice.

Also: never read `devices/ghostcorp/` (sealed benchmark ground truth), never run `eval`, `exec`
or a shell on captured data, and always say which LLM backend produced a result.
