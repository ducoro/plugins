# State Schema & Deterministic Contracts

All rebuildable state and structured registers live under `<data-dir>` (typically `<space-work-root>/files/legal/`, the human's explicitly designated legal folder, or an explicitly approved cross-Space folder).

## 1. `<data-dir>/playbook.json` (Optional Principal Negotiation Baseline)

```json
{
  "jurisdiction": "Delaware, USA",
  "defaultSide": "buyer_customer",
  "positions": {
    "liabilityCapMonths": 12,
    "paymentNetDaysMax": 30,
    "autoRenewalNoticeDaysMin": 30,
    "ndaTermYearsMax": 3
  },
  "internalFallbackPhrases": [
    "willing to accept 6 months cap if price discounted 15%",
    "walk-away limit is Net-45"
  ]
}
```

## 2. Extracted Document (`reviews/<doc-id>.extracted.json`)

Produced by `scripts/contract_diff.py extract` (backed by `scripts/ooxml_extract.py` with bounded ZIP/zlib limits):
- `status`: `"ok"` | `"unreadable_scan"` (with `error` string and `paragraphCount: 0` when unreadable)
- `fileName`, `sha256`, `format` (`docx` | `text` | `pdf`), `extractedAt`, `paragraphCount`
- `paragraphs`: array of `{ "index": int, "location": str, "section": str, "inExhibit": bool, "text": str, "baselineText": str (when tracked changes exist) }` (covers body, `<w:sdt>` content controls, tables + nested tables, textboxes `<w:txbxContent>`, headers/footers, footnotes/endnotes, and exhibits)
- `trackedChanges`: array of `{ "type": "insert"|"delete", "author": str, "date": str, "location": str, "text": str }` (includes `<w:ins>`, `<w:del>`, `<w:moveTo>`, `<w:moveFrom>`)
- `comments`: array of `{ "id": str, "author": str, "date": str, "text": str }`
- `hiddenText`: array of `{ "location": str, "text": str }` (Word `<w:vanish/>`, `<w:webHidden/>`, or paragraph-level hidden runs; included in `review_gate.py` source quote corpus)
- `untrustedSignals`: deduplicated array of `{ "rule": str, "location": str, "snippet": str }` (prompt-injection, hidden-text, or wire-fraud cues across body, hidden text, comments, and tracked changes)
- `exhibitParagraphCount`: integer count of body paragraphs located inside detected Exhibits / Schedules / Appendices (never leaks into headers/footers/footnotes)

## 3. Revision Diff (`reviews/<doc-id>.diff.json`)

Produced by `scripts/contract_diff.py diff`:
- `status`: `"ok"` | `"unreadable_scan"`
- `v1File`, `v2File`, `v1Sha256`, `v2Sha256`, `generatedAt`
- `hasChanges`: boolean, `totalChangeCount`: int, `stealthEditCount`: int (detected by reverting V2 tracked changes to `baselineText` and comparing directly against V1 so mixed tracked+untracked edits in the same paragraph never escape), `v2TrackedChangeCount`: int, `v2HiddenTextCount`: int, `v2UntrustedSignals`: array
- `highRiskChanges` & `allChanges`: arrays of `{ "changeId": str, "kind": "modified"|"added"|"removed", "location": str, "categories": [str], "before": str, "after": str, "stealth": bool }`
  - `categories` detects: `monetary_or_percent`, `duration_or_days`, `party_role_swap`, `liability_or_indemnity`, `ip_ownership`, `renewal_or_termination`, `governing_law_or_dispute`, `data_protection`, `exclusivity_or_noncompete`, `general_text`

## 4. Structured Review (`reviews/<doc-id>.review.json`)

Validated by `scripts/review_gate.py verify-review`:
- `docId`, `title`, `counterparty`: required non-empty strings
- `documentType`: required enum — `"nda"` | `"msa"` | `"saas"` | `"sow"` | `"dpa"` | `"vendor"` | `"employment"` | `"partnership"` | `"other"`
- `partySide`: `"buyer_customer"` | `"seller_vendor"` | `"licensor"` | `"licensee"` | `"disclosing_party"` | `"receiving_party"` | `"mutual_partner"` | `"data_controller"` | `"data_processor"`
- `overallTier`: `"GREEN"` | `"YELLOW"` | `"RED"`
- `disclaimerIncluded`: boolean (must be `true`), `disclaimerText`: non-empty string noting operational screening / non-legal-advice
- `untrustedSignalsAcknowledged`: boolean — **required `true`** whenever `extracted.json` contains any `untrustedSignals`
- `silentGapChecks`: required 6-item object (`liability_cap_present`, `background_ip_carveout`, `change_order_or_scope_boundary`, `termination_and_renewal_notice`, `data_protection_and_deletion`, `nda_standard_carveouts`) mapping each to `{ "status": "pass"|"gap"|"not_applicable", "note": non-empty str }`. Any `gap` prohibits `overallTier == "GREEN"`.
- `ndaChecklist` (required when `documentType == "nda"`): 10-item object (`references/risk-matrix-and-memos.md`), each `{ "status": "pass"|"flag"|"fail", "note": non-empty str }`. Any `fail` requires `overallTier == "RED"`; any `flag` prohibits `"GREEN"`.
- `dpaChecklist` (required when `documentType == "dpa"`, optional otherwise): 8-item object (`references/privacy-dpa-checklist.md`), each `{ "status": "pass"|"gap"|"not_applicable", "note": non-empty str }`. Any `gap` on critical statutory items (`breach_notification_window`, `cross_border_transfer_mechanism`, `deletion_or_return_on_exit`, `security_and_confidentiality`) requires `overallTier == "RED"`; any other `gap` prohibits `"GREEN"`.
- `preSignChecklist` (required for `approve_signature`, inline in `review.json` or via `--pre-sign-checklist`): 6-item object (`references/risk-matrix-and-memos.md`), each `{ "status": "pass"|"fail", "note": non-empty str }` (all 6 must be `pass`).
- `riskMatrix` (optional): `{ "severity": 1..5, "likelihood": 1..5, "score": int, "band": "GREEN"|"YELLOW"|"ORANGE"|"RED", "rationale": str }` — validated for exact integer `severity * likelihood` arithmetic, band bounds, and monotonic tier consistency (`RED` band requires `overallTier == "RED"`; `ORANGE`/`YELLOW` bands prohibit `"GREEN"`).
- `findings`: array of `{ "id": str, "severity": "RED"|"YELLOW"|"GREEN", "category": str, "clauseRef": str, "quote": str, "isMissingClause": bool (optional), "impact": str, "proposedRedline": str, "rationale": str, "fallbackPosition": str }`
  - Every `RED`/`YELLOW` finding (unless `isMissingClause: true`) must carry a verbatim `quote` (>= 8 normalized chars) found within a single element of `extracted.json` (`paragraphs`, `trackedChanges`, `comments`, or `hiddenText`). If `isMissingClause: true` still includes a non-empty `quote`, it is also verified.
  - Leave `fallbackPosition` as `""` on `GREEN` findings (and whenever no confidential negotiation floor exists). `build_boards.py` strips `fallbackPosition` before projecting board JSON.
- `independentReview`: `{ "completed": bool, "jobId": non-empty str, "reviewerAgentId": non-empty str, "unresolvedCriticalCount": int }` — clearance requires `completed == true`, non-empty `jobId` & `reviewerAgentId`, and integer `unresolvedCriticalCount == 0`.

## 5. Gate State (`gate-state.json`)

Maintained by `scripts/review_gate.py`:
- `reviews`: map of `docId -> { passed, docSha256, reviewHash, overallTier, counterparty, partySide, redFindingCount, yellowFindingCount, stealthEditCount, openTrackedChangeCount, openCommentCount, preSignChecklistPassed, independentReviewCleared, verifiedAt }`
- `approvals`: map of `"<docId>:<action>" -> { docId, action, docSha256, reviewHash, outboundSha256, outboundFile, preSignChecklistHash, counterparty, approvedBy, approvedAt, waiverReason, waivedScopes }`
- Allowed gated actions: `send_redline`, `approve_signature`, `send_legal_notice`, `waive_red_flag`.
- Waiver scopes (`--waive blind_review,red_findings` paired with non-empty `--waiver-reason`): waivers are strictly scoped. Unresolved DOCX tracked changes or comments (`unresolved_redlines_or_comments`) **cannot be waived** on `approve_signature`—produce a clean execution copy and re-extract/re-verify first.

## 6. Obligations Register (`obligations.json`) & Sweep History (`pulse-history.jsonl`)

Maintained by `scripts/obligation_ledger.py` (`upsert`, `import`, `list`, `sweep`, `vendor-coverage`):
- `contracts`: map of `id -> { id, counterparty, agreementType, status ("active"|"in_negotiation"|"expired"|"terminated"), effectiveDate, expiryDate, autoRenew, noticeDays, cancelNoticeDeadline, handlesPersonalData, includesConfidentiality, survivingObligations: [str], owner, sourceFile, notes, updatedAt }`
- Vendor coverage flags: `missing_active_dpa_for_personal_data`, `missing_active_nda` (skipped when an active agreement sets `includesConfidentiality: true`), `missing_active_msa_for_sow` (active `SOW` without active `MSA`/`SAAS`/`VENDOR`).
- `lastSweep`: `{ asOf, sweptAt, fingerprint, outcome ("material_change"|"no_material_change"), counts, alertCount, alerts, coverage, items }`
- `pulse-history.jsonl`: append-only line per sweep recording `{ timestamp, asOf, outcome, alertCount, overdueCount, critical14dCount, warning30dCount, coverageGapCount }`.

## 7. Script Exit Codes & Gate Rejection Codes

- `0`: Verification, diff, sweep, import, or projection succeeded with zero blocking violations.
- `1`: Deterministic gate rejection:
  - `contract_diff.py`: `status: "unreadable_scan"`
  - `review_gate.py verify-review`: `unreadable_source`, `missing_doc_id`, `missing_title`, `missing_counterparty`, `invalid_document_type`, `missing_party_side`, `invalid_overall_tier`, `missing_disclaimer`, `incomplete_silent_gaps`, `silent_gap_tier_violation`, `incomplete_nda_checklist`, `nda_tier_violation`, `incomplete_dpa_checklist`, `dpa_tier_violation`, `invalid_risk_matrix`, `risk_matrix_tier_violation`, `invalid_findings`, `invalid_finding_item`, `duplicate_finding_id`, `invalid_finding_severity`, `quote_missing_or_too_short`, `quote_not_found`, `tier_downgrade_violation`, `unreadable_diff`, `diff_source_mismatch`, `stealth_edit_underclassified`, `unacknowledged_untrusted_signals`
  - `review_gate.py approve` (returns full `blockers[]` array): `review_not_verified`, `missing_waiver_reason`, `blind_review_required`, `unwaived_red_findings`, `unresolved_redlines_or_comments`, `incomplete_pre_sign_checklist`, `missing_outbound_file`
  - `review_gate.py verify-outbound`: `unapproved_action`, `review_not_verified`, `missing_outbound_file`, `outbound_unpinned`, `outbound_hash_mismatch`, `counterparty_mismatch`, `source_doc_drifted`, `review_drifted`, `placeholder_detected`, `internal_fallback_leak`, `secret_or_local_path_leak`, `untrusted_instruction_in_outbound`, `cross_counterparty_contamination`
- `2`: Invalid CLI arguments, invalid date/waive scope, malformed XML/JSON, exceeded decompression limit, or missing input files (fail-closed on all explicitly passed evidence paths).
