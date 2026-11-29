# Conversational Semantic Context Extraction

Most severe analytics mistakes come from undocumented tribal knowledge—not SQL syntax. Before writing recurring queries or locking metrics for an organization whose `<data-dir>/semantic-context.json` is empty or incomplete, extract business definitions **conversationally** (never dump a 20-question form at once).

## Two Modes

- **Bootstrap Mode**: Triggered when `semantic-context.json` has empty `tables` / `canonicalMetrics` or the user asks to set up analytics for a new warehouse/dataset.
- **Iteration Mode**: Triggered when a new domain, metric, exclusion rule, or gotcha surfaces during live analysis; append/update `semantic-context.json` and note that existing delivery locks will require re-verification because `semanticContextHash` changes.

## Phase 1: Inspect Real Schema First

Never ask the human for column names you can already read yourself:
1. If local CSV/TSV/JSONL or `.sql` files exist, run `scripts/data_profiler.py audit` first to inspect real column names, nulls, primary-key candidates, and date ranges.
2. If a data warehouse connector is available via `ducoro-cli mcp catalog list --json`, inspect schemas and the 3–5 most-queried tables first (read-only metadata queries such as `INFORMATION_SCHEMA.TABLES` / `SHOW TABLES`).

## Phase 2: 5 Conversational Discovery Prompts (Ask 1–2 at a Time)

Anchor each question on concrete tables or columns you actually saw in Phase 1:

1. **Entity & Grain Disambiguation**:
   - *"When you say 'customer' or 'active user' here, is the grain a person (`user_id`), a workspace (`org_id`), or a paying subscription (`account_id`)?"*
   - Clarify 1:1 vs. 1:N relationships so downstream queries prevent join fan-out.
2. **Primary & Business Keys**:
   - *"Which column is the true unique key for `<table>`, and can historical snapshots produce multiple rows per key?"*
   - Record into `tables.<name>.primaryKey`.
3. **Mandatory Exclusion Filters (Data Hygiene)**:
   - *"What rows must ALWAYS be excluded from business reporting—test accounts, internal staff, refunds, cancelled orders, soft-deleted records?"*
   - Convert directly into exact SQL predicates in `tables.<name>.standardFilters` (e.g., `["is_test = false", "status != 'cancelled'"]`) so `scripts/sql_guard.py` enforces them automatically on every future query.
4. **Canonical KPI Formulas & Time Conventions**:
   - *"For your top 2–3 metrics, what is the exact numerator, denominator, timezone (UTC vs. local), and period convention (complete calendar weeks/months vs. rolling 7d/28d)?"*
   - Record into `canonicalMetrics.<metric_name>` (`numerator`, `denominator`, `grain`, plus optional `timezone` / `notes`).
5. **Known Gotchas & Legacy Traps**:
   - *"What mistake do analysts or dashboards most often make with these tables (e.g., deprecated columns, currency cents vs. dollars, backfilled history, partial-day ingestion lag)?"*
   - Record concise caveats alongside the table/metric so future runs and blind reviewers check them automatically.

## Phase 3: Confirm, Persist & Enforce

1. Summarize the proposed `semantic-context.json` diff in plain language and ask the human for explicit confirmation (`Needs a Yes`).
2. Write the confirmed JSON to `<data-dir>/semantic-context.json`.
3. Immediately test one real query with `scripts/sql_guard.py audit <data-dir> --sql <query.sql> --dialect <dialect>` to prove `missing_standard_filters` and dialect guards are actively wired.
