# Obligations & Renewal Calendar

Displays post-signature agreements sorted by cancel-notice urgency (`overdue`, `critical_14d`, `warning_30d`, `upcoming_60d`, `healthy`, `inactive`), counterparty agreement coverage gaps (missing NDA, missing DPA for personal data, or missing MSA for active SOW), and surviving obligations on expired contracts.

## Semantic Location IDs

- Summary cards: `data-card="obligations-kpis"` (`kpi-critical`, `kpi-warning`, `kpi-upcoming`, `kpi-coverage`)
- Renewal schedule table: `data-card="obligation-schedule"`, rows `data-card="contract-<id>"` (e.g., `contract-msa-acme-2026`)
- Coverage matrix table: `data-card="vendor-coverage"`, rows `data-card="coverage-<counterparty>"`

## Declared Commands

Invoke via `ducoro-cli board command <name> --board boards/<id> --space <space-id> [--arg key=value] --json`:
- `filterUrgency` (`--arg urgency=all|overdue|critical_14d|warning_30d|upcoming_60d|healthy|inactive`): filters the renewal schedule.
- `focusContract` (`--arg id=<contract-id>`): highlights and scrolls to a signed agreement row (automatically clearing restrictive urgency filters).
- `resetFilters` (no `--arg`): resets urgency filter and focus.

## Interactive Controls & Boundaries

- **Stage Renewal Sweep / Prepare Action buttons**: stage Composer drafts (`ducoro.composer.draft`) for human review; hidden or disabled in standalone, read-only, or `shot` capture mode.
- **No inline editing**: ledger updates execute through `scripts/obligation_ledger.py` and project one-way into `assets/data.json`.
