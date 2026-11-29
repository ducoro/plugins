# Profiling, Semantic Context & SQL Guards

## 1. Zero-Dependency Dataset Profiling (`scripts/data_profiler.py`)

Profile every raw dataset before writing downstream SQL, ratios, or charts. The profiler streams CSV, TSV, and JSONL files and emits `reports/profile-audit.json`:

- **Completeness tiers** (evaluated on unrounded non-null percentages using `da-config.json` thresholds):
  - `complete` (`> 99%` non-null)
  - `mostly_complete` (`completenessWarnPct`..`99%`, default `95%–99%`)
  - `incomplete` (`completenessSparsePct`..`completenessWarnPct`, default `80%–95%`) -> warning
  - `sparse` (`< completenessSparsePct`, default `< 80%`) -> warning (high risk for grouping/denominators)
- **Primary key uniqueness (`--pk <col>`)**: Any duplicate or null primary-key value triggers a hard blocker (`duplicate_primary_key` / `null_primary_key`) and stops delivery before join fan-out occurs.
- **Placeholder & sentinel values**: Flags `N/A`, `TBD`, `unknown`, `999999`, `-999`, `1970-01-01`, `9999-12-31` masquerading as populated values.
- **String hygiene**: Flags mixed case or leading/trailing whitespace collisions (e.g. `"US"` vs `"us"` vs `" US "`) that fragment `GROUP BY` buckets.
- **Numeric distributions**: Computes exact `min`, `max`, `mean`, `median`, `stdev`, `IQR`, and percentiles (`p1`, `p5`, `p25`, `p75`, `p95`, `p99`). Flags IQR outliers and emits `severe_skew_detected` when `|mean - median| / scale > severeSkewRatio` (with `scale = |median|` or `stdev` when median is near zero).
- **Temporal integrity (`--date-col <col>`)**: Detects min/max dates, future dates beyond `--as-of`, missing calendar gaps, and **trailing incomplete periods**.

## 2. Semantic Context (`semantic-context.json`)

Keep organizational metric definitions, canonical entity tables, and mandatory exclusion filters in `<data-dir>/semantic-context.json` (exact schema in `references/state-schema.md`). If `semantic-context.json` is blank or incomplete, run the conversational discovery protocol in `playbooks/semantic-context-interview.md` before writing recurring queries:

- `tables.<table_name>`: Per-table object specifying `primaryKey`, `dateColumn`, and `standardFilters` (mandatory predicates such as `["is_test = false", "status != 'cancelled'"]` enforced by `sql_guard.py`).
- `canonicalMetrics.<metric_name>`: Exact `numerator`, `denominator`, and `grain` for each KPI.

Changing `semantic-context.json` invalidates existing `analysis_gate.py` approval locks because `semanticContextHash` is cryptographically bound into every approval record.

## 3. Read-Only SQL Static Auditing (`scripts/sql_guard.py`)

Before running or sharing any query, audit it with `sql_guard.py audit`:

1. **Dialect-aware comment & string lexing**: Deterministically handles `--` line comments, `/* ... */` block comments, single/double-quoted literals, backtick identifiers, dollar-quoted strings (`$tag$...$tag$`), and dialect backslash escapes (`\'`); fails closed on unclosed comments or quotes (`unclosed_sql_comment` / `unclosed_sql_quote`).
2. **Hard P0 blockers (exit `2`)**:
   - `mutating_sql_statement`: Blocks `DROP`, `DELETE`, `TRUNCATE`, `ALTER`, `UPDATE`, `INSERT`, `MERGE`, `GRANT`, `REVOKE`, `CREATE`, `REPLACE INTO`, `COPY`, `CALL`, `EXEC`, `DO`, `ATTACH`, `DETACH`, `PRAGMA`, `VACUUM`, `INSTALL`, `LOAD`, `EXPORT`, `IMPORT`, `UNLOAD`, `RENAME` (standard `SELECT REPLACE(...)` string function is allowed).
   - `dialect_mismatch`: Hard-blocks cross-dialect syntax bugs (e.g., `ILIKE` or `DATE_TRUNC('day', col)` in BigQuery; `SAFE_DIVIDE` in Postgres/SQLite/Redshift; `QUALIFY` in Postgres/SQLite; `DATE_TRUNC` in SQLite).
3. **Analytical integrity warnings**:
   - `select_star_usage`: Flags `SELECT *` and `SELECT col, t.*` in analytical queries.
   - `unguarded_division`: Flags `/` division expressions without `NULLIF`, `SAFE_DIVIDE`, or `CASE WHEN ... (> 0 | != 0 | <> 0 | = 0)` guards.
   - `avg_of_averages_risk`: Flags `AVG(...)` applied to rate/ratio/pct/avg column names (`AVG(conversion_rate)` instead of `SUM(num) / NULLIF(SUM(den), 0)`).
   - `join_explosion_risk`: Flags queries combining `JOIN` with `COUNT(*)` or `SUM(...)` without `COUNT(DISTINCT ...)` or a pre-aggregated `WITH ... GROUP BY` CTE.
   - `missing_standard_filters`: Cross-checks comment-stripped SQL against `semantic-context.json`'s `tables.<name>.standardFilters` for referenced tables.
   - `missing_date_partition_filter`: When `--require-date-filter` is set, verifies a date/time predicate exists inside the `WHERE` clause.
