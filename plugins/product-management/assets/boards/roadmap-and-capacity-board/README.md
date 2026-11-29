# Roadmap & Capacity Board

Interactive read-only projection of `reports/roadmap-audit.json` and `decisions/adr-log.jsonl`.

## What It Shows

- **Capacity & Portfolio Summary**: Net team capacity, committed `now` load, load percentage, allocation mix (`feature` / `tech_health` / `unplanned`), and open blockers/warnings.
- **Prioritized Roadmap Table**: Now / Next / Later horizon filter, Decimal RICE/ICE scores, effort points, target dates, dependencies, and status badges.
- **DAG & Capacity Blockers**: Circular dependencies, dangling references, deadline inversions, overdue active items, missing owners, and capacity overcommits.
- **Architecture & Product Decision Log (ADRs)**: Append-only trail of accepted/superseded decisions and alternatives considered.

## Projection Command

```sh
python3 scripts/build_boards.py ./data/product-management --boards-dir ./boards
```
