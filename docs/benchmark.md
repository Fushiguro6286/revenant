Ghost Zoo blind benchmark: 20 scored, 0 errors, 20 seeds requested.

| Metric | Target | Measured | Status |
|---|---|---|---|
| template_accuracy | >= 90% | 100.0% | met |
| field_class_accuracy | >= 85% | 0.0% | MISSED |
| replay_pass_rate | n/a | not measured | n/a |
| time_to_resurrect_ms | n/a | 874 ms | n/a |

Not implemented: prove, resurrect

- Errored seeds count as 0 in template and field-class means; they are listed under errors.
- Time to resurrect is the mean over scored seeds and covers capture and decipher only.
- Replay pass rate is not measured: Proof of Life is not implemented yet.
- Template truth is limited to sealed endpoints seen in the train split of each capture.
- Field-class truth covers the registration response only; MQTT payloads have no Grave rules.
