# Deal Qualification, Pipeline Hygiene & Forecast Slip Playbook

## 1. Lead Triage & 3D Priority Scoring

Before spending outreach effort, rank inbound or sourced leads using the deterministic 3-component formula in `references/checklists-and-scoring.md`:

`score = (fit × 0.4) + (signal × 0.4) + (reachability × 0.2)` (each 0–10).

Hard rules enforced by `scripts/pipeline_audit.py triage-leads`:
- **Signal grounding**: Every signal with score > 2 must carry a concrete `signalDate` and `signalSource`. Never fabricate familiarity or recent news.
- **Counter-pattern cap**: Any lead matching a configured counter-pattern (e.g., below minimum headcount/budget floor) is capped at `fit <= 4` regardless of other traits.
- **Drop weak rows**: Leads scoring `< 4.0` are excluded from the prioritized call/outreach list so weak filler never dilutes focus.
- **Hot first**: Present high-priority, recent-signal leads at the top with one concrete next action.
- **Form-loop anomaly protection**: When an inbound batch shows spike/duplication symptoms (`>= 10` items and `>= 50%` near-duplicate emails/domains/messages), `triage-leads` raises `form_loop_anomaly_detected` and halts automated drafting.
- **Speed-to-lead discipline**: Answer the buyer's actual question directly instead of generic "thanks for reaching out" fillers; never invent calendar availability or quote unapproved prices in an initial reply; check whether a colleague already replied on the thread; give honest short referrals for out-of-scope inquiries.

## 2. Seven Objective CRM Hygiene Checks

`scripts/pipeline_audit.py sweep` audits every open opportunity against 7 objective checks (thresholds configurable in `sales-config.json`):

1. **Missing / zero amount**: `amount <= 0` or missing.
2. **Past or stuck close date**: `closeDate < asOf`, or close date never updated on a deal older than `staleCloseDateAgeDays` (default `30`).
3. **Blank or stale next step**: `nextStep` empty, or unchanged for `>= staleNextStepDays` (default `14`).
4. **Inactivity / silence**: `lastActivityDate` older than `inactiveDays` (default `14`).
5. **Stage aging (stuck)**: `stageAgeDays > 2 × medianStageDays` (default median `21` → stuck `> 42` days).
6. **Single-threaded risk**: fewer than `2` engaged contacts on an opportunity above `multiThreadMinAmount` (or `0` contacts at any size).
7. **Stage ahead of evidence**: stage is `Proposal`, `Negotiation`, or `Verbal Commit`, yet neither a verified quote exists nor required qualification evidence is confirmed.

Plus **45-day renewal / cancellation radar**: flags any deal or account carrying a binding renewal or notice deadline within `45` days even when `closeDate` is further out.

## 3. Explicit 6-Item Deal Qualification Checklist & 12-Signal Probability

For every active deal review, populate the 6-item `qualificationChecklist` (`pain_and_impact`, `budget_and_pricing_fit`, `decision_maker_access`, `decision_process_and_timeline`, `mutual_next_step`, `do_nothing_alternative`), marking each `confirmed`, `assumed`, or `unknown` with an explicit evidence citation (`call-2026-11-20`, `email-2026-11-22`, or CRM record).

`pipeline_audit.py` computes an objective **signal-adjusted probability** starting from stage default or CRM probability, applying the 12 signed adjustments defined in `references/checklists-and-scoring.md` (`+10%` active champion, `+5%` 3+ multi-threaded contacts, `+10%` exec sponsor met, `+10%` mutual close plan agreed; `-10%` no activity 14d+, `-15%` champion silent 14d+, `-5%` late new stakeholder, `-10%` active competitor, `-10%` close date slipped 2+, `-10%` single-threaded, `-10%` open pricing gap, `-10%` open billing/SLA dispute), clamped to `[5%, 95%]`.

## 4. Forecast Slip Scenario Modeling

Run `pipeline_audit.py slip-scenario` before forecast calls or when a top deal wobbles:
- Computes exact `Decimal` baseline (`booked`, `commitTotal`, `bestCaseTotal`, `openPipelineTotal`, `gapToQuota`, `coverageRatio`).
- Applies `slip` (removes from current period, notes next-period landing), `shrink` (substitutes revised amount), or `lost` (removes entirely).
- Identifies realistic backfill candidates from active `Best Case` / late-stage deals with recent activity (`<= 14d`) and enough remaining time in the period (default realism bar: needing `> 1` stage advance in `< 14` days is flagged unrealistic).

## 5. Call Prep, Call Summary & Objection Discipline

- **Pre-call brief**: Ground account history, prior call decisions, attendee roles, qualification gaps (`unknown` items to test), and 3 concrete discovery questions.
- **Post-call summary**: Separate (a) crisp 3-sentence CRM activity summary (decisions, numbers, next step—never paste raw transcripts), (b) customer follow-up draft routed through `outreach_guard.py`, and (c) proposed CRM field updates shown `current -> proposed` for human confirmation.
- **In-deal objections**: Diagnose the underlying concern (price vs. risk vs. status quo), cite verified win/loss or proof points only, and never invent customer metrics or unauthorized discounts.
