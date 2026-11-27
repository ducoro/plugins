# Explicit Sales Checklists, Scoring Matrices & Memo Skeletons

All checklists and scoring tables below are enforced deterministically by `scripts/pipeline_audit.py`, `scripts/quote_pricing_engine.py`, and `scripts/outreach_guard.py`, and projected onto the two `shadcn/ui` boards.

---

## 1. Lead 3D Priority Scoring Matrix (`pipeline_audit.py triage-leads`)

Formula (computed with exact `Decimal`):
`score = (fit × 0.4) + (signal × 0.4) + (reachability × 0.2)` — each dimension `0..10`.

| Dimension | Weight | Anchor Rubric | Hard Rules |
|---|---|---|---|
| **Fit** | `40%` | `9-10` exact ICP; `7-8` core fit; `5-6` plausible; `3-4` adjacent; `0-2` poor | Matching any configured `counterPattern` caps `fit` at `4`. |
| **Signal** | `40%` | `10` expansion/permit/new launch; `9` hiring for problem; `8` leadership change/funding/competitor pain; `6` seasonal cycle; `5` refresh; `2` no trigger (cold) | Any `signal > 2` MUST include `signalDate` and `signalSource` (`ungrounded_lead_signal`). Never invent familiarity. |
| **Reachability** | `20%` | `10` warm mutual referral; `8` verified direct DM; `6` inferred DM; `4` non-DM contact; `3` generic inbox; `1` none | Tie-breaker: most recent `signalDate` wins. |

- **Cutoff**: Any lead with `score < 4.0` is dropped from `prioritizedLeads` into `droppedLeads` (`droppedCount`).
- **Tiers**: `HOT` (`>= 7.5`), `WARM` (`5.5..7.49`), `COLD_QUALIFIED` (`4.0..5.49`), `BLOCKED` (ungrounded signal), `DROPPED` (`< 4.0`).

---

## 2. Deal 6-Item Qualification Checklist & 12-Signal Probability Matrix

### A. `qualificationChecklist` (status: `confirmed` | `assumed` | `unknown` + non-empty `note`)
1. `pain_and_impact` — Quantified business problem and cost of inaction cited from discovery.
2. `budget_and_pricing_fit` — Budget range confirmed or price anchor tested with buyer.
3. `decision_maker_access` — Economic buyer identified and engaged (not relayed third-hand).
4. `decision_process_and_timeline` — Approval steps, procurement/security checks, and target date grounded.
5. `mutual_next_step` — Dated next action agreed by both sides (not "check back next week").
6. `do_nothing_alternative` — Real competitor or status-quo fallback explicitly understood.

### B. 12-Signal Probability Adjustments (clamped to `[5%, 95%]`)

| Signal Key | Adjustment | Signal Key | Adjustment |
|---|---|---|---|
| `champion_active` | `+10%` | `no_activity_14d` | `-10%` |
| `multi_threaded_3plus` | `+5%` | `champion_silent_14d` | `-15%` |
| `exec_sponsor_met` | `+10%` | `late_new_stakeholder` | `-5%` |
| `mutual_close_plan` | `+10%` | `active_competitor` | `-10%` |
| | | `close_date_slipped_2plus` | `-10%` |
| | | `single_threaded` | `-10%` |
| | | `open_pricing_gap` | `-10%` |
| | | `open_dispute_or_sla_breach` | `-10%` |

---

## 3. Quote 7-Item Pre-Send Checklist (`quoteChecklist`)

Every quote draft must populate all 7 keys (`status`: `pass` | `flag` | `fail`, non-empty `note`):
1. `no_invented_rates` — Every line item has a grounded unit price & quantity (zero `MISSING_RATE`).
2. `not_included_present` — Explicit customer-visible list of out-of-scope exclusions.
3. `assumptions_customer_visible` — Every cost/schedule assumption appears in customer-visible terms with change-order impact.
4. `deposit_meets_baseline` — Deposit % meets or exceeds `standardDepositPct` (or softening is explicitly flagged).
5. `validity_date_set` — Quote carries a concrete ISO `validUntil` expiration date.
6. `internal_risk_separated` — Blunt risk/margin commentary stays in `internalRiskNotes`, absent from client text.
7. `comparable_anchored` — Pricing ties to `rateCard`, historical `win-loss.jsonl` comparable, or principal-supplied rate.

Monotonic rules: any `fail` forces `quoteTier == "RED"`; any `flag` prohibits `quoteTier == "GREEN"`.

---

## 4. RFP 5-Item Go / No-Go Checklist (`goNoGoChecklist`)

Required whenever `isRfp: true` (`status`: `pass` | `flag` | `fail`, non-empty `note`):
1. `eligibility_met` *(Hard Stop)* — Entity type, registrations, certifications, geography, size rules strictly met.
2. `mandatory_qualifications_met` *(Hard Stop)* — Every "must/shall" requirement (past performance, licenses, insurance, bonding) met.
3. `compliance_mechanics_feasible` — Portal access, submission deadline counted backwards, required forms/signatures feasible.
4. `delivery_capacity_confirmed` — Staffing and working-capital cash flow confirmed if awarded.
5. `fit_and_win_odds_justified` — Incumbent strength and cost-to-bid justify pursuing vs. higher-odds deals.

Hard rule: any `fail` on `eligibility_met` or `mandatory_qualifications_met` forces `goNoGoVerdict = "NO-BID"` and blocks client export (`rfp_no_bid_disqualified`).

---

## 5. Non-Blocking AI-Slop Symptom Diagnostics (`outreach_guard.py`)

`verify-outbound` flags these as non-blocking `slopWarnings[]` (never hard blockers, so style never locks out an urgent deal):
- **Banned generic openers**: *"I hope this email finds you well"*, *"I hope you're doing well"*, *"I wanted to reach out"*, *"I came across your company"*, *"I've been following your work"*, *"Quick question for you"*, *"I'll keep this brief"*.
- **Corporate filler**: *"synergy"*, *"leverage our solutions"*, *"circle back"*, *"touch base"*, *"at your earliest convenience"*, *"just bumping this"*, *"just following up"*.
- **Word-count ceilings**: Cold first touch `<= 120` words, follow-up `<= 60` words, warm/referral `<= 150` words, post-meeting `<= 100` words.

---

## 6. Decision Memo Skeletons (Follow-the-Map)

### A. Single-Deal Review Brief
1. **Verdict & Probability Delta**: Health tier (`RED`/`YELLOW`/`GREEN`), CRM probability vs. signal-adjusted probability with exact math.
2. **Stage Reality Check**: `matches_reality` vs. `ahead_of_evidence` + cited evidence.
3. **Qualification Gaps**: The 6-item table showing `confirmed` / `assumed` / `unknown` + source.
4. **Top 3 Risks & Concrete Next Actions**: Who / what / by when + proposed CRM updates (`current -> proposed`).

### B. Go / No-Go Bid Brief
1. **Decision**: `GO` / `CONDITIONAL_GO` / `NO-BID` + solicitation ID & deadline.
2. **5-Check Summary**: One line per check naming the exact disqualifier or bottleneck.
3. **Next Step / Revisit Trigger**: If `NO-BID`, record the exact revisit trigger (e.g., once 2 more qualifying references close).
