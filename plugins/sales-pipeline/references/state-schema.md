# State Schema & Deterministic Contracts

All rebuildable state lives under `<data-dir>` (typically `<space-work-root>/files/sales/`, the human's designated sales folder, or an explicitly approved cross-Space folder).

## 1. `<data-dir>/sales-config.json` (Optional Business Baselines)

```json
{
  "currency": "USD",
  "defaultTaxRatePct": "0",
  "taxInclusive": false,
  "standardDepositPct": "30",
  "maxAutoDiscountPct": "10",
  "blindReviewThreshold": "10000",
  "quarterlyQuota": "250000",
  "medianStageDays": 21,
  "inactiveDays": 14,
  "staleNextStepDays": 14,
  "staleCloseDateAgeDays": 30,
  "renewalRadarDays": 45,
  "multiThreadMinAmount": "15000",
  "outboundCooldownHours": 24,
  "rateCard": {
    "implementation_day": "1800",
    "annual_seat": "600"
  },
  "counterPatterns": [
    "under 10 employees"
  ],
  "internalSecretPhrases": [
    "walk-away floor is 20% off list only if paid upfront",
    "gross margin drops below 35% under USD 15,000"
  ]
}
```

## 2. Pipeline Register (`pipeline.json`) & Lead Triage (`leads.json`)

Maintained by `scripts/pipeline_audit.py` (`import`, `upsert`, `list`, `sweep`, `slip-scenario`, `triage-leads`):
- `deals`: map of `id -> { id, name, account, accountDomain, stage, forecastCategory ("Booked"|"Commit"|"Best Case"|"Pipeline"|"Omitted"), amount (Decimal string), currency, crmProbability (0..100), closeDate, closeDateUpdatedAt, createdDate, lastActivityDate, nextStep, nextStepUpdatedAt, stageEnteredDate, contacts: [{ name, email, role }], signals: [str], qualificationChecklist: { ... }, renewalNoticeDeadline, hasVerifiedQuote (bool), owner, notes, updatedAt }`.
- Allowed stages: `Prospecting`, `Discovery`, `Qualification`, `Proposal`, `Negotiation`, `Verbal Commit`, `Closed Won`, `Closed Lost`. Health values: `RED`, `YELLOW`, `GREEN`, `CLOSED`.
- `lastSweep`: `{ asOf, sweptAt, fingerprint, outcome ("material_change"|"no_material_change"), mixedCurrencies, summary, deals, renewalAlerts, hygieneCounts }`.
- `leads.json`: `{ passed, asOf, formLoopAnomaly, anomalyReason, totalCount, prioritizedCount, blockedCount, droppedCount, quarantinedCount, prioritizedLeads: [...], blockedLeads: [...], droppedLeads: [...], quarantinedLeads: [...], blockers: [...] }`.
- `pulse-history.jsonl`: append-only sweep records `{ timestamp, asOf, outcome, openDealCount, hygieneIssueCount, stalledCount, renewalAlertCount, commitTotal }`.

## 3. Quote Draft (`quotes/<quote-id>.draft.json`), Evaluation (`quotes/<quote-id>.eval.json`) & Win/Loss (`win-loss.jsonl`)

Validated and computed by `scripts/quote_pricing_engine.py` (`evaluate`, `record-outcome`, `comparables`):
- `draft.json` required fields (when `isRfp: true` fails hard Go/No-Go checks 1 or 2, `evaluate` short-circuits cleanly as `NO-BID` without requiring commercial pricing lines):
  - `quoteId`, `dealId`, `title`, `account`, `accountDomain`, `currency`, `validUntil` (`YYYY-MM-DD`, must be `>= asOf`), `category`
  - `isRfp`: boolean (if `true`, 5-item `goNoGoChecklist` is mandatory)
  - `taxRatePct`: Decimal string, `taxInclusive`: boolean, `depositPct`: Decimal string, `paymentTerms`: string, `discountPct`: Decimal string (default `"0"`)
  - `lines`: array of `{ "sku": str, "description": str, "qty": Decimal|str|null, "unitPrice": Decimal|str|null, "costUnit": Decimal|str|null (internal only) }`
  - `notIncluded`: non-empty list of explicit out-of-scope strings
  - `customerVisibleAssumptions`: non-empty list of neutral customer-facing assumption strings
  - `internalRiskNotes`: list of internal-only warnings (NEVER exported to `--client-out` or board JSON)
  - `quoteChecklist`: 7-item object (`references/checklists-and-scoring.md`), each `{ "status": "pass"|"flag"|"fail", "note": non-empty str }` (any `fail` triggers non-waivable `quote_checklist_failed`)
  - `goNoGoChecklist` (required when `isRfp: true`): 5-item object (`eligibility_met`, `mandatory_qualifications_met`, `compliance_mechanics_feasible`, `delivery_capacity_confirmed`, `fit_and_win_odds_justified`)
  - `independentReview`: `{ "completed": bool, "jobId": non-empty str, "reviewerAgentId": non-empty str, "unresolvedCriticalCount": int }`
- `eval.json` outputs:
  - `passed`, `exportableForApproval`, `quoteTier` (`GREEN`/`YELLOW`/`RED`), `goNoGoVerdict` (`GO`/`CONDITIONAL_GO`/`NO-BID`/`N/A`), `missingRates`
  - `pricing`: `{ subtotal, discountPct, discountAmount, netBeforeTax, taxRatePct, taxInclusive, taxAmount, grandTotal, depositPct, depositAmount, balanceDue, isPartialTotal }`
  - `internalEstimatedMarginPct` (internal only — stripped from client exports and boards), `lineBreakdown` (retains `MISSING_RATE` rows visibly), `comparableStats`, `blindReviewRequired`, `independentReviewCleared`, `draftHash`, `clientExportHash`, `warnings[]`, `blockers[]`.
- `win-loss.jsonl`: append-only comparable ledger `{ quoteId, dealId, account, category, outcome ("won"|"lost"|"no_response"), currency, quotedPrice, finalPrice, competitorPrice, depositPct, reason, recordedAt }`.

## 4. Approval Locks & Outbound Guard (`gate-state.json`)

Maintained by `scripts/outreach_guard.py` (`approve`, `verify-outbound`, `mark-sent`):
- Allowed gated actions for `approve`: `send_outreach`, `send_quote`, `update_crm`, `approve_discount`. (`verify-outbound` and `mark-sent` accept `send_outreach` and `send_quote`.)
- Allowed `--waive` scopes (paired with non-empty `--waiver-reason`): `blind_review`, `deposit_baseline`, `discount_limit`, `cooldown`. Hard structural blockers (`missing_unit_rate`, `rfp_no_bid_disqualified`, `quote_checklist_failed`, `recipient_domain_mismatch`, `internal_leak_detected`, `placeholder_detected`) **cannot be waived**.
- `approvals`: map of `"<entityId>:<action>" -> { entityId, action, recipientEmail, accountName, accountDomain, outboundFile, outboundPath, outboundSha256, evalHash, approvedBy, approvedAt, waiverReason, waivedScopes }`.
- `sentHistory`: array of `{ entityId, action, recipientEmail, sentAt, outboundSha256 }` used for per-contact cooldown enforcement.

## 5. Script Exit Codes & Gate Rejection Codes

- `0`: Audit, quote evaluation, approval, outbound check, outcome write, or board projection succeeded with zero blocking violations.
- `1`: Deterministic gate rejection:
  - `pipeline_audit.py triage-leads`: `form_loop_anomaly_detected`, `ungrounded_lead_signal`
  - `quote_pricing_engine.py evaluate`: `missing_required_field`, `empty_line_items`, `missing_unit_rate`, `invalid_quantity`, `invalid_valid_until`, `missing_not_included`, `missing_customer_assumptions`, `incomplete_quote_checklist`, `quote_checklist_failed`, `quote_tier_violation`, `incomplete_gonogo_checklist`, `rfp_no_bid_disqualified`, `deposit_below_baseline`, `discount_exceeds_limit`
  - `outreach_guard.py approve` (returns full `blockers[]`): `missing_account_name`, `invalid_recipient_email`, `recipient_domain_mismatch`, `missing_outbound_file`, `missing_quote_eval`, `missing_unit_rate`, `rfp_no_bid_disqualified`, `quote_checklist_failed`, `deposit_below_baseline`, `discount_exceeds_limit`, `blind_review_required`
  - `outreach_guard.py verify-outbound`: `unapproved_action`, `missing_account_name`, `missing_outbound_file`, `missing_quote_eval`, `invalid_recipient_email`, `outbound_unpinned`, `outbound_hash_mismatch`, `eval_unpinned`, `eval_drifted`, `recipient_mismatch`, `recipient_domain_mismatch`, `account_mismatch`, `placeholder_detected`, `internal_leak_detected`, `unapproved_price_commitment`, `secret_or_local_path_leak`, `untrusted_instruction_in_outbound`, `cross_account_contamination`, `cooldown_active`
- `2`: Invalid CLI arguments, invalid Decimal/ISO date/waive scope, closed-deal slip attempt, malformed CSV/JSON, or missing explicitly supplied input files (fail-closed).
