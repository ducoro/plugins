# Privacy Regulations, Statutory Deadlines & DPA Checklist

> **On-demand reference**: Load when reviewing a Data Processing Agreement/Addendum (`documentType: "dpa"`), a SaaS/vendor contract touching personal data, or a privacy/data-subject inquiry. Verify statutory changes against authoritative jurisdiction sources; this reference supports operational screening, not formal legal advice.

## 1. Key Statutory Timelines (Hard External Facts)

| Regulation | Jurisdiction | Breach Notification | Data Subject Request (DSR) | Core Transfer / Contract Hook |
|---|---|---|---|---|
| **GDPR** | EU / EEA | **72 hours** to supervisory authority (therefore require processor → controller notice within **24–48 hours**) | **30 days** substantive (+60 days extension with notice) | GDPR Art. 28 DPA mandatory; June **2021 EU SCCs** (correct module C2P/C2C/P2P/P2C) + TIA |
| **UK GDPR** | United Kingdom | **72 hours** to ICO | **30 days** (+60 days extension) | UK International Data Transfer Addendum + adequacy/SCCs |
| **CCPA / CPRA** | California, USA | Without unreasonable delay (state breach laws) | **10 business days** ack; **45 calendar days** substantive (+45d extension) | Service-provider restriction forbidding sale/sharing/secondary use of personal info |
| **PIPL** | China | Prompt regulatory & individual notice | Prompt response per policy | Strict cross-border transfer path (CAC security assessment, standard contract filing, or certification) & data localization checks |
| **LGPD** | Brazil | Reasonable time to ANPD | **15 days** | DPO requirement; ANPD oversight |
| **PDPA** | Singapore | Mandatory breach notice (3 calendar days once assessed as notifiable) | Reasonable time | PDPC oversight; Do Not Call registry |

## 2. Deterministic 8-Item DPA Screening Form (`dpaChecklist`)

When `documentType == "dpa"` (or whenever a contract includes personal-data processing terms), populate every key below in `review.json` under `dpaChecklist` with `{ "status": "pass"|"gap"|"not_applicable", "note": "<evidence or gap>" }` (enforced by `scripts/review_gate.py verify-review`):

| # | Key | What Must Be Explicitly Verified |
|---|---|---|
| 1 | `processing_scope_and_instructions` | Subject matter, duration, nature/purpose, data categories, data-subject categories, and processing strictly on controller's documented instructions |
| 2 | `security_and_confidentiality` | Authorized personnel bound by confidentiality plus concrete technical/organizational security controls (e.g., encryption, SOC 2 / ISO 27001) |
| 3 | `subprocessor_notice_and_liability` | Written authorization for sub-processors, advance change notification with right to object, flow-down obligations, and primary processor liability |
| 4 | `breach_notification_window` | Processor notifies controller within **24–48 hours** (never > 72 hours, which would make controller miss statutory GDPR reporting) |
| 5 | `dsr_and_audit_assistance` | Processor assists with DSRs, DPIAs, and provides audit rights or current third-party audit reports (e.g., SOC 2 Type II + audit upon cause) |
| 6 | `deletion_or_return_on_exit` | Explicit deletion or return of all personal data within **30–90 days** after termination (with narrow legal-retention exception only) |
| 7 | `cross_border_transfer_mechanism` | Valid transfer safeguard named (2021 EU SCCs with right module, UK Addendum, PIPL standard contract / assessment, or adequacy) plus disclosed processing locations |
| 8 | `liability_and_term_alignment` | DPA liability cap/carveouts and term align with the main MSA (no silent override or mismatched survival) |

## 3. Data Subject Request (DSR) & Legal Hold Exemptions

Before fulfilling an erasure or access request, explicitly check:
- **Identity verification**: Proportional verification before disclosing personal data.
- **Litigation hold override**: Never delete data subject to an active litigation hold or regulatory preservation notice.
- **Mandatory statutory retention**: Financial/tax/employment records with statutory retention obligations may be exempt from deletion.
- **Escalation triggers**: Immediately escalate DSRs involving minors, special-category/health/biometric data, regulatory agencies, or active employee disputes to qualified counsel.
