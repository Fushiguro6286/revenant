Ghost Zoo blind benchmark: 20 scored, 0 errors, 20 seeds requested.

| Metric | Target | Measured | Status |
|---|---|---|---|
| template_accuracy | >= 90% | 100.0% | met |
| field_class_accuracy | >= 85% | 100.0% | met |
| replay_pass_rate | >= 95% | 100.0% | met |
| time_to_resurrect_ms | n/a | 3673 ms | n/a |

Not implemented: resurrect

- Errored seeds count as 0 in template and field-class means; they are listed under errors.
- Time to resurrect is the mean over scored seeds and covers capture and decipher only.
- Replay pass rate is the share of replay properties that passed per seed (one property per held-out request type), run against the generated server with the deterministic Epitaph.
- Replay covers held-out HTTP requests only; held-out MQTT traffic is not replayed.
- Template truth is limited to sealed endpoints seen in the train split of each capture.
- Field-class truth covers the registration response only; MQTT payloads have no Grave rules.
