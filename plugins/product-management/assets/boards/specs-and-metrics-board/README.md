# Specs, Metrics & Updates Board

Interactive read-only projection of `reports/spec-*.json`, `reports/metrics-scorecard.json`, `reports/update-*.json`, and sha256 approval locks.

## What It Shows

- **PRD Specification Gate Status**: 10-item checklist readiness, P0/P1/P2 scope mix, non-goal counts, hard blockers, waivable exceptions, and tamper-proof approval locks (`locked`, `locked_waived`, `eval_stale`, `unlocked`).
- **Metric Scorecard & OKR Grading**: Decimal attainment percentages, period-over-period deltas, North Star / L1 / L2 status (`ON_TRACK`, `AT_RISK`, `MISS`), and 0.0–1.0 OKR scores.
- **Stakeholder Update Audit**: Audience framing, status color, word count, watermelon-status warnings, customer leak checks, and approval lock state.

## Projection Command

```sh
python3 scripts/build_boards.py ./data/product-management --boards-dir ./boards
```
