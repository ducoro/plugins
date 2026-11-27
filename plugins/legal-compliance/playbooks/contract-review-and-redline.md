# Contract Review, Silent-Gap Screening & NDA Triage

## 1. Confirm Perspective First (Mandatory Gate)

Reviewing from the wrong side inverts almost every risk flag (e.g., a low liability cap protects the vendor but exposes the customer). Before classifying any clause:
1. Identify the contract type (NDA, MSA, SaaS, SOW, DPA, Vendor, Consulting, Employment, Partnership) and all named parties.
2. Confirm **which side the principal represents** (`buyer_customer`, `seller_vendor`, `licensor`, `licensee`, `disclosing_party`, `receiving_party`, or `mutual_partner`). If unclear from the document and context, ask one concise question before proceeding.
3. Read the **entire document including exhibits, schedules, order forms, and linked appendices** before finalizing flags—high-impact exceptions frequently live in back schedules.

## 2. Playbook-Driven Position Matrix

Load `<data-dir>/playbook.json` when present. If none exists, disclose that generic commercial baselines are used and invite the principal to lock their own standards (liability cap multiple, standard payment terms, IP rule, allowed jurisdictions, notice periods) once they confirm preferences.

Cover all **12 core commercial categories** (marking clean boilerplate briefly as `GREEN` instead of padding):

| # | Category | Key Risk Mechanics to Inspect |
|---|---|---|
| 1 | **Payment & Cash Flow** | Net terms (`Net-60+`), subjective acceptance traps delaying invoicing, missing late-fee/suspension rights, rigid PO technicalities, unilateral price hikes |
| 2 | **Limitation of Liability** | Uncapped liability, asymmetric caps, tiny fee-window caps (e.g., 1–3 months), broad carveouts that nullify the cap, missing consequential damages waiver |
| 3 | **Indemnification** | Unilateral indemnity, "any breach" scope, uncapped indemnity bypassing the liability cap, missing right to control defense/settlement, indefinite survival |
| 4 | **Intellectual Property** | Pre-existing/background IP inadvertently assigned, overly broad work-for-hire capturing internal tools, perpetual irrevocable feedback licenses |
| 5 | **Data Protection & Privacy** | Missing DPA when personal data is processed, blanket sub-processor rights without notice, breach window exceeding statutory limits, no deletion-on-exit obligation |
| 6 | **Term, Renewal & Exit** | Auto-renewal with short/hidden opt-out notice window, multi-year lock-in without termination for convenience, missing cure period for cause, unpaid wind-down/transition |
| 7 | **Scope & Change Control** | Vague deliverables, missing change-order process (unpaid scope creep), asymmetric delay penalties |
| 8 | **Confidentiality** | Overbroad "all info ever shared" without carveouts, perpetual duration for non-trade-secrets, onerous return/destruction affidavits |
| 9 | **Non-Compete / Exclusivity** | Hidden exclusivity, broad non-compete, industry-wide non-solicit, MFN (most-favored-nation) pricing lock |
| 10 | **Representations & Warranties** | Absolute perfection warranties, missing standard disclaimers, indefinite warranty survival |
| 11 | **Governing Law & Disputes** | Remote/unfavorable venue, mandatory arbitration tilted to drafter, one-sided fee shifting |
| 12 | **Assignment & Audit Rights** | Change-of-control lock-in blocking M&A, unrestricted disruptive audit rights at vendor's expense |

## 3. Silent-Gap Checklist (What Is Dangerously Missing)

Contracts often fail through **omission** rather than explicit wording. Every full commercial contract review must explicitly check and record pass/fail status for these required silent-gap checks in `review.json` (enforced by `review_gate.py verify-review`):

- `liability_cap_present`: Explicit monetary cap on direct damages and consequential damages exclusion.
- `background_ip_carveout`: Pre-existing IP and reusable internal tools explicitly retained by their owner.
- `change_order_or_scope_boundary`: Clear deliverables/out-of-scope boundary or formal change-order pricing path (or marked `not_applicable` for pure NDAs).
- `termination_and_renewal_notice`: Explicit notice window for renewal opt-out and cure period for breach termination.
- `data_protection_and_deletion`: DPA / breach notice / post-termination data return-or-deletion obligations when personal or customer data is handled (or `not_applicable` with rationale).
- `nda_standard_carveouts`: When confidentiality applies—public domain, prior possession, independent development, lawful third-party receipt, and legal compulsion carveouts.

## 4. Three-Tier Severity Classification

- **`GREEN` (Acceptable)**: Matches or beats `playbook.json` / reasonable commercial norms. Note briefly; do not over-redline.
- **`YELLOW` (Negotiate)**: Outside preferred position but commercially negotiable. Provide:
  1. Verbatim `quote` from the source contract (verified by `review_gate.py`);
  2. Plain-language business exposure;
  3. Ready-to-insert `proposedRedline` + polite external `rationale`;
  4. Internal-only `fallbackPosition` (kept strictly outside external drafts!).
- **`RED` (Escalate / Do Not Sign As-Is)**: Uncapped liability, pre-existing IP assignment, hidden non-compete/exclusivity inside an NDA, missing mandatory DPA, silent counterparty edit reversing a negotiated term, or mandatory outside-counsel trigger. Requires explicit principal sign-off or attorney review.

## 5. Rapid NDA Triage, DPA Screening & Pre-Signature Forms (Explicit Checklists)

To prevent silent omissions and give the principal a 3-second scannable audit trail, populate the scenario-matched explicit checklist inside `review.json` (verified deterministically by `review_gate.py` and projected onto `contract-review-board`):

- **NDA triage (`documentType: "nda"`)**: Complete all 10 items of `ndaChecklist` defined in `references/risk-matrix-and-memos.md` (`pass` / `flag` / `fail` + evidence note). Any `fail` forces `RED`; any `flag` forces at least `YELLOW`.
- **DPA / Personal Data (`documentType: "dpa"`, or any contract processing personal data)**: Load `references/privacy-dpa-checklist.md` and complete all 8 items of `dpaChecklist` (`pass` / `gap` / `not_applicable` + evidence note), checking statutory clocks (24–48h vendor breach notice for 72h GDPR compliance, 30–90d deletion, valid transfer mechanism).
- **Pre-signature clearance (before `approve_signature`)**: Complete all 6 items of `preSignChecklist` defined in `references/risk-matrix-and-memos.md` (entity names, exhibits, final form, dates, signatory authority, internal approvals). `review_gate.py approve --action approve_signature` also deterministically blocks execution copies that still contain unaccepted Word `<w:ins>`/`<w:del>` revisions or leftover `comments`.
- **Complex risks or incidents**: Load `references/risk-matrix-and-memos.md` to score `riskMatrix` (`Severity × Likelihood`) and follow the structured Risk Assessment or Incident Brief skeleton.

## 6. Redline & Internal/External Separation Discipline

- **Never leak internal strategy externally**: Keep negotiation fallbacks, walk-away limits, and candid internal risk warnings in the Space conversation and `review.json`—never inside `<doc-id>.outbound.md`. `review_gate.py verify-outbound` automatically blocks outbound files containing internal fallback phrases or unreplaced placeholders.
- **Prioritize by leverage**: Group asks into **Tier 1 (Deal-breakers)**, **Tier 2 (High-value tradeables)**, and **Tier 3 (Concession chips)**. Trade Tier 3 politely to protect Tier 1.
- **Stealth revision vigilance (`V1` vs `V2`)**: Whenever a revised draft returns from the counterparty, always run `contract_diff.py diff` first—even if the counterparty claims "only minor formatting fixes" or sent a clean `.docx` without Track Changes enabled.
