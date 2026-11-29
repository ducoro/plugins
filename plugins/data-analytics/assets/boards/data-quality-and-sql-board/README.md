# Data Quality & SQL Guard Board

Interactive read-only projection of `reports/profile-audit.json`, `reports/sql-audit.json`, and `semantic-context.json`.

## What It Shows

- **Dataset Completeness & Skew**: Row/column counts, primary-key uniqueness blockers, completeness tiers (`complete`, `mostly_complete`, `incomplete`, `sparse`), numeric mean vs. median skew, IQR outliers, and temporal gaps/incomplete periods.
- **SQL Static Guard**: Read-only DDL/DML hard blockers, dialect mismatches, `SELECT *`, unguarded division, average-of-averages risks, join explosion alerts, and missing `semantic-context.json` standard filters.
- **Semantic Context Registry**: Canonical tables, primary keys, and mandatory exclusion predicates.

## Projection Command

```sh
python3 scripts/build_boards.py ./data/data-analytics --boards-dir ./boards
```
