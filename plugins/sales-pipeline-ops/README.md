# Sales Pipeline Ops

A neutral, zero-dependency Ducoro Domain Role Plugin for B2B pre-sale pipeline operations, CRM hygiene, Decimal quote and RFP Go/No-Go gating, tamper-proof outbound guards, and interactive `shadcn/ui` sales boards.

## Key Capabilities

- **Pipeline Hygiene & Forecast Slip Math** (`scripts/pipeline_audit.py`): Audits 7 objective CRM hygiene signals (missing/zero amount, past close date, stale next step, activity gap, single-threading, stage ahead of evidence, 45-day renewal cutoff), scores inbound leads (`Fit × 0.4 + Signal × 0.4 + Reachability × 0.2`), detects form-loop spam spikes, computes 12-signal adjusted close probabilities (`5%–95%`), and runs exact `Decimal` quarter slip scenarios.
- **Zero-Fabrication Decimal Quoting & RFP Go/No-Go** (`scripts/quote_pricing_engine.py`): Computes line totals, tiered discounts, tax-inclusive/exclusive amounts, and deposits with `Decimal` precision; blocks missing unit rates (`MISSING_RATE`), missing `not_included` exclusions, missing `valid_until`, or unreviewed deposit softening; enforces 7-item quote checklists and 5-item RFP Go/No-Go hard disqualifiers; strips confidential margin/risk notes from client exports; and records won/lost outcomes as comparables.
- **Anti-Mishap Outbound Guard** (`scripts/outreach_guard.py`): Hash-pinned approval locks (`sha256`), strict recipient domain/company verification, cross-account contamination blocks, placeholder/secret/internal-risk/unapproved-price blocks, per-contact cooldown windows, and non-blocking AI-slop diagnostics.
- **Interactive `shadcn/ui` Boards** (`scripts/build_boards.py`): Projects `pipeline-radar-board` and `quotes-and-winloss-board` one-way into Space-local board directories with zero internal cost/margin leakage.
