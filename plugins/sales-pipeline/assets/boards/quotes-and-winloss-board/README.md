# Quotes, RFP Go/No-Go & Win/Loss Board

Displays client-safe Decimal pricing breakdowns, explicit `notIncluded` scope exclusions, 7-item quote pre-send and 5-item RFP Go/No-Go checklists, hash-pinned human approval locks, and the historical win/loss comparable ledger across all quotes in `<data-dir>` (strictly excluding confidential `internalRiskNotes`, `costUnit`, and `internalEstimatedMarginPct`).

## Semantic Location IDs

- Blocking alert banner: `data-card="quote-blocker-alert"`
- Summary KPIs: `data-card="quote-kpis"` (`kpi-total`, `kpi-deposit`, `kpi-blockers`, `kpi-winrate`)
- Pricing breakdown: `data-card="quote-lines"`
- Explicit checklists: `data-card="quote-checklists"`, rows `data-card="checklist-<form-slug>-<key>"`
- Approval locks: `data-card="quote-approvals"`, rows `data-card="approval-<entityId>:<action>"`
- Win/loss comparables: `data-card="winloss-comparables"`, rows `data-card="wl-<quoteId>"`

## Declared Commands

Invoke via `ducoro-cli board command <name> --board boards/<id> --space <space-id> [--arg key=value] --json`:
- `selectQuote` (`--arg quoteId=<quote-id>`): switches the active quote when multiple drafts exist.
- `resetFilters` (no `--arg`): resets to the default active quote.

## Interactive Controls & Boundaries

- **Stage Blind Review button**: stages a Composer draft (`ducoro.composer.draft`) for human review; hidden or disabled in standalone, read-only, or `shot` capture mode.
- **No inline editing**: all quote pricing, approvals, and outcome logging execute through `scripts/quote_pricing_engine.py` and `scripts/outreach_guard.py`, then project one-way into `assets/data.json`.
