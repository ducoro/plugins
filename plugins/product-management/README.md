# Product Management

Domain role plugin for end-to-end product management stewardship in Ducoro:

- **Roadmap, RICE/ICE & sprint capacity engine (`scripts/roadmap_engine.py`)**: Computes exact `Decimal` RICE and ICE rankings, checks sprint load against net team capacity (accounting for PTO/overhead and 70/20/10 health allocation), detects DAG circular dependencies, dangling refs, and deadline inversions, and diffs snapshots for quiet sweeps (`noMaterialChange`).
- **Tamper-proof PRD & spec gate (`scripts/spec_gate.py`)**: Enforces the 10-item PRD checklist, mandatory problem grounding and explicit non-goals, P0 inflation caps, unambiguous testable acceptance criteria, quantified leading/lagging metrics, zero unresolved blocking questions, and `sha256` approval locks (recomputed fresh on `approve`).
- **Metrics scorecard, OKRs, ADRs & stakeholder update guard (`scripts/metrics_and_decisions.py`)**: Computes exact `Decimal` period deltas, target attainment, and honest G/Y/R status; grades OKRs; records append-only ADRs; catches "watermelon" status reporting (claiming GREEN while roadmap/metrics are RED) and blocks internal ticket/jargon leaks in customer-facing updates with `sha256` locks.
- **Isolated adversarial blind review (`playbooks/adversarial-pm-review.md`)**: Runs read-only two-lens critiques (executive/scope skeptic vs. engineering dependency/testability auditor) via `ducoro-cli job dispatch`.
- **Quiet `shadcn/ui` boards (`scripts/build_boards.py`)**: One-way read-only projection into `roadmap-and-capacity-board` and `specs-and-metrics-board`.
