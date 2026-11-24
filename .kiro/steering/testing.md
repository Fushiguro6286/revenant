---
inclusion: fileMatch
fileMatchPattern: ["**/tests/**", "**/test_*.py", "e2e/**", "**/*.test.ts", "**/*.test.tsx", "recipes/**/proof/**"]
---

# Testing

- **Tests first.** Write the failing test (or property) before the implementation.
- **Property-based tests (Hypothesis)** wherever a rule must hold for all inputs: redaction,
  templating, schema inference, rule classification, codegen safety, SSE resumption.
- Tag every property test with the spec property it proves, and keep the docstring a one-line
  restatement of the property:

  ```python
  @pytest.mark.prop("PROP-CAP-3")
  @given(capture=captures_with_repeated_secrets())
  def test_placeholders_are_consistent(capture): ...
  ```

- **Hypothesis profiles** (`HYPOTHESIS_PROFILE`): `dev` (fast, default locally), `ci` (moderate),
  `nightly` (thorough), `demo` (derandomized, no example database, so every video take tests
  the same inputs; Hypothesis forbids combining the two). Registered once in a shared `conftest.py`.
- **Stateful tests** use `RuleBasedStateMachine`; generate commands from inferred schemas
  (respect enums and ranges).
- **Never** read `devices/ghostcorp/sealed/` from a test of inference code. Only the benchmark
  scoring harness may.
- **Never weaken a test to get to green**: no skipping, no deleted assertions, no lowered
  thresholds. If a property is wrong, fix the spec first, then the test.
- **Recipe proofs** (`recipes/<id>/proof/`) must run with plain `pytest` and no network.
- **E2E:** Playwright runs the main ritual against `DEMO_MODE=1`.
