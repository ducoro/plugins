# Contract Review & Diff Board

Displays quote-grounded clause findings (`RED` / `YELLOW` / `GREEN`), `V1`→`V2` stealth revision diffs, untrusted/clean-copy security alerts, explicit screening checklists (`Silent Gap`, `NDA Triage`, `DPA / Privacy`, `Pre-Sign Clearance`), 5×5 Risk Matrix, adversarial blind review clearance, and hash-pinned human approval locks across all reviewed contracts in `<data-dir>` (excluding confidential `fallbackPosition` notes).

## Semantic Location IDs

- Security alert banner: `data-card="security-alert"`
- Summary cards: `data-card="review-kpis"` (`kpi-red`, `kpi-yellow`, `kpi-gaps`, `kpi-stealth`)
- Clause findings table: `data-card="clause-findings"`, rows `data-card="finding-<id>"` (e.g., `finding-f-001`)
- Revision diffs table: `data-card="stealth-diffs"`, rows `data-card="diff-<changeId>"` (e.g., `diff-chg-001`)
- Explicit checklists & matrix: `data-card="silent-gaps"`, rows `data-card="gap-<key>"` (Silent Gaps) and `data-card="checklist-<form-slug>-<key>"` (NDA / DPA / Pre-Sign)
- Approval locks table: `data-card="approval-locks"`, rows `data-card="approval-<docId>:<action>"`

## Declared Commands

Invoke via `ducoro-cli board command <name> --board boards/<id> --space <space-id> [--arg key=value] --json`:
- `selectDoc` (`--arg docId=<doc-id>`): switches the active contract when multiple reviews exist.
- `filterSeverity` (`--arg severity=all|RED|YELLOW|GREEN`): filters the clause findings table.
- `focusFinding` (`--arg id=<finding-id>`): highlights and scrolls to a specific clause finding row (automatically clearing restrictive severity filters).
- `resetFilters` (no `--arg`): resets severity filter and focus.

## Interactive Controls & Boundaries

- **Stage Blind Review / Discuss buttons**: stage Composer drafts (`ducoro.composer.draft`) for human review; hidden or disabled in standalone, read-only, or `shot` capture mode.
- **No inline editing**: all contract edits, approval locks, and outbound guards execute through conversation and `scripts/review_gate.py`, then project one-way into `assets/data.json`.
