# Implementation Plan: Exhume (capture)

- [x] 1. Capture reader and writer
  - [x] 1.1 Write PROP-CAP-1 and PROP-CAP-5 as failing Hypothesis tests
  - [x] 1.2 Implement `RvcWriter` and `read_rvc` with line-numbered `CaptureError`
  - [x] 1.3 JSON-or-base64 body normalization helper
  - _Requirements: CAP-1.1, CAP-1.2, CAP-1.3, CAP-1.4_
  - _Properties: PROP-CAP-1, PROP-CAP-5_

- [x] 2. Redaction engine
  - [x] 2.1 Secret generators for every placeholder type (Hypothesis strategies)
  - [x] 2.2 Write PROP-CAP-2 and PROP-CAP-3 as failing tests
  - [x] 2.3 Implement `Redactor` with typed detectors and a consistent value-to-placeholder map
  - [x] 2.4 Store the map under `~/.revenant/maps/`, write only its SHA-256 to the header
  - _Requirements: CAP-3.1, CAP-3.2, CAP-3.3, GRD-4_
  - _Properties: PROP-CAP-2, PROP-CAP-3_

- [x] 3. Redaction verifier CLI and CI step over `captures/` and `contracts/fixtures/`
  - _Requirements: CAP-3.4_

- [ ] 4. mitmproxy addon producing paired HTTP events, bound to 127.0.0.1 unless a LAN interface is named
  - _Requirements: CAP-2.1, CAP-5.3_

- [ ] 5. MQTT logging relay that forwards packets unchanged and logs each one
  - _Requirements: CAP-2.2, CAP-5.3_

- [ ] 6. HAR importer (build spec-driven in Kiro; this is the spec arm of Experiment 2)
  - _Requirements: CAP-2.3_

- [ ] 7. Annotations: CLI prompt and API field attach a note to the next event
  - _Requirements: CAP-2.4_

- [-] 8. Sealed Tomb detection
  - [x] 8.1 Write PROP-CAP-4 as a failing test, then implement `entropy` and `classify_payload`
  - [ ] 8.2 Detect device TLS handshake aborts in the addon and seal with `tls_validation`
  - [x] 8.3 Emit `tomb.sealed` with a plain-language reason
  - _Requirements: CAP-4.1, CAP-4.2, CAP-4.3, GRD-2_
  - _Properties: PROP-CAP-4_

- [x] 9. Owner attestation prompt (CLI `--i-own-this-device`, UI checkbox) and DEMO_MODE capture lock
  - _Requirements: CAP-5.1, CAP-5.2, GRD-5, GRD-6_

- [x] 10. `make capture SEED=7` runs GhostCorp and writes a valid, redacted capture to `captures/ghostcorp/`
  - Call `Redactor.learn()` over all events before `redact()` (serials first seen in paths)
  - _Requirements: CAP-1.1, CAP-3.1_
