# devices/ghostcorp

GhostCorp simulator (SpecterBulb device + GhostCorp cloud) and the seeded Ghost Zoo. Phase 1. Spec: `.kiro/specs/ghostcorp-zoo`.

`sealed/` will hold per-seed ground truth. **Only the benchmark scorer may read it.** Inference code must never import from or read this folder (`packages/necro/tests/test_isolation.py`).
