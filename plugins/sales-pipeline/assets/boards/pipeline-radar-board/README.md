# Pipeline Radar & Hygiene Board

Displays quarter pipeline KPIs (Commit Total, Coverage Ratio, At-Risk Deals, 45-Day Renewal Alerts), objective CRM hygiene flags, CRM vs. signal-adjusted close probabilities, inbound form-loop anomaly alerts, and the 3D-scored lead queue projected one-way from `<data-dir>`.

## Semantic Location IDs

- Inbound anomaly alert: `data-card="lead-anomaly-alert"`
- Summary KPIs: `data-card="pipeline-kpis"` (`kpi-commit`, `kpi-coverage`, `kpi-red`, `kpi-renewals`)
- Opportunities table: `data-card="deal-hygiene"`, rows `data-card="deal-<id>"`
- Lead queue table: `data-card="lead-triage"`, rows `data-card="lead-<id>"`

## Declared Commands

Invoke via `ducoro-cli board command <name> --board boards/<id> --space <space-id> [--arg key=value] --json`:
- `filterHealth` (`--arg health=all|RED|YELLOW|GREEN`): filters the opportunities table.
- `focusDeal` (`--arg id=<deal-id>`): highlights and scrolls to a deal row (clearing restrictive filters automatically).
- `resetFilters` (no `--arg`): resets health filter and focus.

## Interactive Controls & Boundaries

- **Stage Pipeline Sweep / Review buttons**: stage Composer drafts (`ducoro.composer.draft`) for human review; hidden or disabled in standalone, read-only, or `shot` capture mode.
- **No inline editing**: all pipeline updates execute through conversation and `scripts/pipeline_audit.py`, then project one-way into `assets/data.json`.
