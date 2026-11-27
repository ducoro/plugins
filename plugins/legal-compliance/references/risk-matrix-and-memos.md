# Risk Matrix, NDA/Pre-Sign Checklists & Decision Memo Templates

> **On-demand reference**: Load when scoring non-trivial legal exposure, triaging an NDA (`ndaChecklist`), executing pre-signature clearance (`preSignChecklist`), or preparing an executive risk / incident decision memo.

## 1. Severity × Likelihood Risk Matrix (`riskMatrix`)

Use this explicit 5×5 coordinate grid so risk classification is transparent and auditable rather than vague prose. When populated in `review.json` (`riskMatrix: { severity, likelihood, score, band, rationale }`), `review_gate.py verify-review` deterministically verifies `score == severity * likelihood` and exact band alignment.

- **Severity (1–5)**: `1` Negligible (< minor ops friction) · `2` Low (< 1% deal value) · `3` Moderate (1–5% deal value) · `4` High (5–25% value / regulatory scrutiny) · `5` Critical (> 25% value / existential, criminal, or personal officer liability)
- **Likelihood (1–5)**: `1` Remote · `2` Unlikely · `3` Possible · `4` Likely · `5` Almost Certain

| Score (`Severity × Likelihood`) | Band | Operational Posture |
|---|---|---|
| **1 – 4** | `GREEN` (Low) | Accept within normal authority; log in register |
| **5 – 9** | `YELLOW` (Medium) | Negotiate redline or implement concrete mitigation; assign owner |
| **10 – 15** | `ORANGE` (High) | Escalate to principal / senior decision-maker; consider outside counsel; draft contingency |
| **16 – 25** | `RED` (Critical) | Halt execution; engage licensed outside counsel immediately; preserve evidence if dispute/incident |

### Mandatory Outside-Counsel Escalation Triggers
Always escalate to licensed counsel (never rely on operational screening alone) for:
- Active or threatened litigation, formal attorney demand letters, or subpoenas
- Government, regulatory, tax, or law-enforcement inquiries/investigations
- Potential criminal exposure, securities/equity filings, or board-level governance resolutions
- Data breaches triggering statutory notification deadlines, M&A transactions, or unfamiliar jurisdictions

## 2. Deterministic 10-Item NDA Triage Form (`ndaChecklist`)

Required by `review_gate.py verify-review` whenever `documentType == "nda"`. Each item maps to `{ "status": "pass"|"flag"|"fail", "note": "<exact evidence>" }`:

1. `agreement_direction`: Mutual vs. unilateral matches the actual disclosure flow (wrong direction = `fail`).
2. `confidential_info_scope`: Scoped to non-public info for the stated purpose; excludes public/independently developed info.
3. `receiving_party_obligations`: Reasonable standard of care, purpose limitation, need-to-know sharing without impractical logging/encryption mandates.
4. `five_standard_carveouts`: Public domain, prior possession, **independent development**, lawful third-party receipt, and legal compulsion (missing independent development or legal compulsion = `fail`).
5. `permitted_disclosures`: Covers employees, contractors, and professional advisors under comparable confidentiality duties.
6. `term_and_survival`: 1–3 yr term and 2–5 yr survival (perpetual non-trade-secret obligation or 10+ yrs = `fail`).
7. `return_and_destruction`: Includes compliance/backup retention exception; avoids onerous sworn-affidavit mandates.
8. `remedies_no_liquidated_damages`: Balanced injunctive relief; no liquidated damages / penalty clauses (`fail` if liquidated damages present).
9. `no_hidden_restrictions`: Zero embedded non-solicit, non-compete, exclusivity, standstill, IP assignment/license, broad residuals, or intrusive audit rights (`fail` if present).
10. `governing_law_and_standalone`: Reasonable commercial venue and confirms document is a standalone NDA rather than disguised commercial terms (`fail` if disguised commercial contract).

**Monotonic routing rule enforced by `review_gate.py`**: Any `fail` item prohibits `GREEN`/`YELLOW` (must be `RED`); any `flag` item prohibits `GREEN` (at least `YELLOW`).

## 3. Deterministic 6-Item Pre-Signature Clearance Form (`preSignChecklist`)

Required by `review_gate.py approve --action approve_signature`. Every item must be explicitly marked `{ "status": "pass"|"fail", "note": "<verification evidence>" }` with **all 6 items `pass`** (plus zero unresolved `.docx` tracked changes or comments detected by `contract_diff.py`):

1. `final_agreed_form`: Execution copy reflects final negotiated text with zero open redlines or `[TBD]` blanks.
2. `exhibits_attached`: Every referenced Exhibit, Schedule, SOW, Order Form, and DPA is physically attached and verified.
3. `entity_names_verified`: Full legal entity names, corporate forms, and registration details on headers and signature blocks are exact.
4. `dates_verified`: Effective date, term dates, and renewal dates match intent (or are intentionally blank for execution date).
5. `signatory_authority_confirmed`: Named signers on both sides hold legal authority to bind their respective organizations.
6. `internal_approvals_obtained`: Required principal sign-off, budget approval, and counsel review (for any `RED` items) are recorded.

## 4. Structured Decision Memo Skeletons (Follow-the-Map Templates)

### A. Legal Risk Assessment Memo
1. **Header**: Date · Matter · Parties · Side · `Severity × Likelihood = Score (Band)` · Non-legal-advice notice
2. **Executive Call**: 2-sentence verdict + whether outside counsel is mandatory
3. **Facts & Source Anchor**: Grounded clauses (`file:location`) and chronological timeline
4. **Mitigation Options Table**: `Option | Risk Reduction | Commercial Cost/Friction | Recommended?`
5. **Residual Risk & Next Gate**: Remaining exposure if accepted + concrete owner and deadline

### B. Rapid Incident / Dispute Brief (Breach, Demand Letter, Regulatory Inquiry)
1. **Incident Summary & Immediate Statutory Clock** (e.g., 72h GDPR / preservation hold)
2. **Verified Timeline** (only grounded timestamps; label unknowns explicitly)
3. **Implicated Agreements** (indemnity caps, breach-notice clauses, insurance policies)
4. **Immediate Containment & Evidence Preservation** (litigation hold; zero deletion; zero unapproved external statements)
5. **Outside Counsel Handoff Package** (open questions + source files attached)
