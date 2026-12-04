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

The 0% field-class score was uniform across all seeds, which pointed to a systematic mismatch
rather than seed variance. The cause is diagnosed in "Field-class accuracy: root cause" below.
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
4. Re-run the deterministic arm for the record (task 11 owns the before/after record in
   `docs/benchmark.json`, which was not rewritten by the field-class fix).

## Experiment 2: why field_class_accuracy was 0% on every seed

**Status: diagnosed and fixed. Deterministic arm only, no LLM calls, sealed truth read by the scorer only.**

### What was compared
For seeds 672343, 530134, 355832 and 866984 (nesting depth 3, 3, 2, 3), the redacted capture, the
Grave Model's `response_rules` and the scorer's expected path.

- Registration response in the capture: `{"state": {"state": {"fault": "<TOKEN_1>"}}}` (depth 3).
  The Ghost Zoo cloud wraps the payload `nesting_depth - 1` times in `nesting_key`, and the token
  sits at the innermost level.
- Grave Model rule: `body.state`, kind `constant`. Decipher only looked at top-level keys, so the
  whole wrapper object was one field, and with a single registration its value never varied.
- Scorer expectation: `body.<nesting_key>` for depth > 1 (the wrapper, not the token) and
  `body.<token_field>` for depth 1, and it required the class `volatile`.

### Causes (three, all independent of seeds)
1. **Scorer bug** (`devices/ghostcorp/src/ghostcorp/bench.py`): for depth > 1 it looked up the
   wrapper key instead of the token's real path, `body.<nesting_key>.(...).<token_field>`.
2. **Decipher bug** (`necro/decipher/classify.py`): nested response objects were not descended
   into, so nested fields were never classified individually. They now get dotted leaf paths
   (`body.state.state.fault`), which the contract and codegen already support.
3. **Decipher gap**: a capture holds one registration, and one sample cannot show that a value
   varies, so `volatile` was unreachable. A lone value the redactor typed as `<TOKEN_n>` is now
   classified `volatile` (format `token`) at confidence 0.5. A placeholder that repeats
   across samples stays `constant`. This relies on the redactor's type, not on any seed or on
   sealed truth. It is a heuristic: a device that really returns one fixed token would be
   misclassified until a second observation shows it.

Depth-1 seeds were also at 0%, because of cause 3 alone.

### Result (same 20 seeds, master seed 20240, deterministic arm, 0 errors)
| Metric | Target | Before | After |
|---|---|---|---|
| template_accuracy | >= 90% | 100.0% | 100.0% |
| field_class_accuracy | >= 85% | 0.0% | 100.0% (met) |

Caveat: field-class truth covers one field per seed (the registration token), so 100% is
narrow. MQTT payload fields and other HTTP responses are not scored. The "after" run was written
to a temporary file; `docs/benchmark.json` was not overwritten.

### Regression tests
- `tools/exhume/test_benchmark_ghostcorp.py::test_field_class_scores_for_every_nesting_depth`
  (real pipeline, depths 1, 2 and 3).
- `packages/necro/tests/decipher/test_classify.py`: nested leaf paths, and a repeated
  placeholder stays `constant`.
- `devices/ghostcorp/tests/test_bench.py`: the hand-built Grave now uses the real nested path.

## Experiment 3: benchmark refresh with Proof of Life wired in (decipher-inference task 11)

**Status: done. Deterministic arm only, no LLM calls (`llm_backend: none`), sealed truth read by
the scorer only.**

### What changed in the harness

`tools/exhume/benchmark_ghostcorp.py` now runs a `prove` stage per seed. It packages the recipe
from the Grave Model with the deterministic Epitaph, renders the Proof of Life package from the
held-out events and runs it with pytest, `HYPOTHESIS_PROFILE=demo` (derandomized). The reported
`replay_pass_rate` is the share of replay properties that passed. A seed whose proof cannot run is
listed under errors (stage `prove`), never given a number.

The first wired-in run measured **0.0% on every seed**. Five causes were found, none tied to a seed
or to sealed truth:

1. **Nothing was held out.** A capture held one app command, so every Ghost Zoo capture had 4 to
   12 events, and the 80/20 split left nothing replayable. The benchmark now captures 10 app
   commands per session (`CAPTURE_COMMANDS`).
2. **Every app command shared one pair id.** The simulated cloud derived it from
   `time.monotonic_ns() % 100000`, which is always 0 on Windows (about 16 ms clock resolution).
   Capture also sorted all requests before all responses, so the split could never cut between
   commands. The cloud now numbers app requests, and capture orders events per command.
3. **App requests were not replayed.** The proof renderer only took `device->cloud` request
   types. The generated server also answers `app->cloud`, so those are now replayed too.
4. **The proof could not load MQTT servers.** The proof `conftest.py` did not put `server/` on
   `sys.path`, so `import mqtt` failed. Relays then answered 503 because no broker runs
   in-process. The proof now injects a recording publisher through the existing `set_publisher()`
   hook.
5. **Flaky harness on Windows.** pytest picked the home folder as rootdir and walked the temp
   folder, so a sibling deleted mid-walk aborted collection (seeds 166310 and 814949 scored 0 in
   one run for this reason). Its property ids also contained machine-specific paths.
   `_run_proof_with` now pins `-c`/`--rootdir` as `proof/mutate.py` already did. Separately, one
   new event loop per request occasionally hung in the socketpair handshake. The proof now holds
   one portal per module without running the lifespan, so the proof still makes no network calls.

A capture race also surfaced. The cloud and the broker log the same command publish (QoS 1 and
QoS 0) from different threads, so their order varied and `test_same_seed_is_byte_identical` failed
about 1 run in 5. QoS now breaks the tie.

### Before / after (same 20 seeds, master seed 20240, 0 errors in both)

| Metric | Target | Before (`docs/benchmark.json`, 2 Dec) | After (this run) |
|---|---|---|---|
| template_accuracy | >= 90% | 100.0% | 100.0% (met) |
| field_class_accuracy | >= 85% | 0.0% | 100.0% (met; fix from Experiment 2) |
| replay_pass_rate | >= 95% | not measured ("Proof of Life not implemented") | 100.0% (met; 1.00 on every seed) |
| time_to_resurrect_ms | n/a | 874 ms | 3673 ms mean (3610 to 3734) |
| stages run | | exhume, decipher | exhume, decipher, prove |

Intermediate runs, kept for the record: 0.0% replay with causes 1 to 4 present; 90.0% with only
cause 5 present (two seeds lost to the collection race, both pass on rerun with the fix).

### Caveats

- **Replay coverage is narrow.** Each seed has one replay property (the app command request
  type), sampled over its held-out requests: 40 held-out HTTP requests across the 20 seeds. The 90
  held-out MQTT events are not replayed, because Proof of Life replays HTTP only. The registration
  request never lands in the held-out split, so it is exercised only by the stateful property,
  which is not part of this rate.
- **Time to resurrect is not comparable across the two rows.** It still covers capture and
  decipher only. The increase comes from capturing 10 commands with a 0.3 s settle after each,
  not from slower inference. Proof time is not included.
- The Ghost Zoo cloud is our own simulator, so 100% here says the pipeline is faithful to traffic
  it was shaped to produce. It says nothing yet about real devices.

### Regression tests

- `tools/exhume/test_benchmark_ghostcorp.py::test_replay_and_mqtt_seeds_are_proven_end_to_end`
  (one HTTP-only and one HTTP+MQTT seed, real pipeline, replay 1.0).
- `tools/exhume/test_capture_ghostcorp.py::test_each_app_command_is_its_own_pair_and_some_traffic_is_held_out`.
- `packages/necro/tests/proof/test_render.py::test_app_to_cloud_requests_are_replayed`.
- `devices/ghostcorp/tests/test_bench.py`: the replay target (95%) is reported and a miss is shown.
