# Data & Analytics Plugin

Domain role plugin for **Data & Analytics** stewardship inside Ducoro Spaces.

## What It Covers

- **Dataset Profiling (`scripts/data_profiler.py`)**: Zero-dependency profiler for CSV, TSV, and JSONL files—completeness tiers, primary-key uniqueness hard blockers, placeholder/sentinel detection, string case/whitespace inconsistency, percentiles (`p1`..`p99`), IQR outliers, severe-skew alerts, and trailing incomplete period warnings.
- **Read-Only SQL Static Guard (`scripts/sql_guard.py`)**: Dialect-aware (`postgres`, `snowflake`, `bigquery`, `redshift`, `databricks`, `duckdb`, `sqlite`) static auditor that strips comments/strings, blocks DDL/DML writes, and flags `SELECT *`, unguarded division, average-of-averages risk, join explosion (`JOIN` + `COUNT(*)`), missing standard filters from `semantic-context.json`, missing date/partition filters, and dialect mismatches.
- **Exact Statistical Engine (`scripts/stats_engine.py`)**: Pure Python stdlib (`math.erf`) two-tailed A/B proportion tests with Bonferroni correction, 95% confidence intervals, minimum-event power guards (`< 30` events/arm), practical vs. statistical significance checks, Welch two-sample mean tests, Simpson's paradox detector, and 7-point rolling trend anomaly detection.
- **Analysis Validation & Delivery Lock (`scripts/analysis_gate.py`)**: 12-item explicit validation checklist (5 non-waivable), exact `Decimal` subtotal/rate reconciliation, chart integrity guard (blocking truncated bar axes and 3D charts), observational-vs-causal wording check, and tamper-proof `sha256` approval locks binding brief + profile + SQL + stats + semantic context.
- **Quiet `shadcn/ui` Boards (`scripts/build_boards.py`)**:
  - `data-quality-and-sql-board`: Column completeness, primary-key & skew alerts, SQL static findings, and semantic context filters.
  - `experiments-and-validation-board`: Experiment significance & power verdicts, Simpson's paradox alerts, reconciliation checks, chart integrity, and tamper-proof brief locks.
