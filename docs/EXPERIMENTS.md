# Experiments

Only runs that happened are recorded here. Arms that could not run say so and why.

## Experiment 1: deterministic vs LLM-only vs hybrid inference (decipher-inference task 8, DEC-6.1)

**Status: partial. Only the deterministic arm was run. The LLM-only and hybrid arms were not run.**

### Question

Does the deterministic Decipher pipeline match the sealed ground truth better than an LLM-only
or a hybrid (deterministic skeleton plus LLM) inference, on the same 20 Ghost Zoo seeds?

### Setup (deterministic arm)

- Command: `uv run python tools/exhume/benchmark_ghostcorp.py --n 20 --out <temp>/benchmark.json`
  (same harness as `make benchmark N=20`; output redirected so `docs/benchmark.json` was not overwritten).
- Master seed: 20240 (default `BENCHMARK_MASTER_SEED`). 20 seeds drawn from 10000..999999:
  672343, 530134, 509553, 355832, 866984, 40182, 165078, 747903, 713931, 577720, 699811, 830279,
  825642, 200415, 971149, 198572, 470248, 166310, 425947, 814949.
- Scoring reads `devices/ghostcorp/sealed/` from the scoring harness only. Inference code did not.
- LLM backend: none used. This arm makes no LLM calls.

### Results (deterministic arm, 20 scored, 0 errors)

| Metric | Target | Measured | Status |
|---|---|---|---|
| template_accuracy | >= 90% | 100.0% (1.00 on every seed) | met |
| field_class_accuracy | >= 85% | 0.0% (0.00 on every seed) | MISSED |
| replay_pass_rate | n/a | not measured (Proof of Life not wired into the benchmark) | n/a |
| time_to_resurrect_ms | n/a | 881 ms mean (859 to 922 per seed; capture + decipher only) | n/a |

The 0% field-class score is uniform across all seeds, which points to a systematic mismatch
between the Grave Model and the scorer's truth (the scorer covers the registration response
only) rather than seed variance. It has not been diagnosed in this task, and nothing was tuned
against sealed truth.

### Arms not run

| Arm | Run? | Reason |
|---|---|---|
| LLM-only | No | No LLM-only inference path exists in the code. `necro.llm` has providers (`bedrock`, `anthropic`, `replay`) but nothing in `necro.decipher` calls them. |
| Hybrid | No | Same: no hybrid path exists. |
| Live backends | No | No `LLM_BACKEND`, `AWS_*` credentials or `ANTHROPIC_*` variables are set in this environment. |
| Replay backend | No | `fixtures/llm/` does not exist, so there is nothing to replay. Replay would also not count as a live result. |

### What is needed to finish Experiment 1

1. Implement LLM-only and hybrid arms behind the `necro.llm` provider interface, feeding only
   redacted train events (GRD-4).
2. Record fixtures with `LLM_RECORD=1` against a live backend, then run all three arms on the
   same 20 seeds, labelling each result with its backend.
3. Replace this section with the three-arm comparison.
4. Once field-class accuracy is understood, re-run the deterministic arm (task 11 owns the
   before/after record in `docs/benchmark.json`).
