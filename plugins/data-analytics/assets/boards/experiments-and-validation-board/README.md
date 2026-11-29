# Experiments & Validation Gate Board

Interactive read-only projection of `reports/stats-report.json`, `reports/analysis-*.json`, and `approvals/analysis-locks.json`.

## What It Shows

- **Statistical & Experiment Readout**: Exact p-values, lift, 95% confidence intervals, Bonferroni-adjusted alpha, minimum-event power guards, Simpson's paradox segment breakdown, and trend anomaly flags.
- **Executive Brief Validation Gates**: 12-item checklist readiness, exact Decimal reconciliation results, chart honesty checks (zero-baseline bar axes, no 3D charts), causal wording checks, and tamper-proof `sha256` delivery locks (`locked`, `locked_waived`, `eval_stale`, `unlocked`).

## Projection Command

```sh
python3 scripts/build_boards.py ./data/data-analytics --boards-dir ./boards
```
