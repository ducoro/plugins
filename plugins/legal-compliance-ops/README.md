# Legal Compliance Ops

A Ducoro Domain Role plugin for ongoing commercial contract review, stealth redline diffing, NDA triage, and post-signature renewal/obligation monitoring.

> **Disclaimer**: This plugin supports operational contract screening and obligation tracking; it does **not** provide formal legal advice or replace licensed legal counsel.

## What Is Included

- `PLUGIN.md`: Level-1 domain role contract, Ducoro workbench shortcuts, confirmation gates, and resource map.
- `playbooks/`: On-demand playbooks covering the operating loop, untrusted-content isolation, clause/silent-gap screening, NDA triage, isolated adversarial blind review, and post-signature obligation sweeps.
- `references/state-schema.md`: File schemas and deterministic gate contracts.
- `scripts/`: Zero-dependency Python 3 standard-library tools:
  - `contract_diff.py`: Native OOXML `.docx` extractor (paragraphs, tables, headers/footers, comments, tracked insertions/deletions, hidden `<w:vanish/>` text detection) plus `V1` vs `V2` silent-edit differ.
  - `review_gate.py`: Verbatim quote-grounding verifier, required silent-gap checker, disclaimer & side validator, hash-pinned human approval locks, and outbound leak/placeholder/counterparty guard.
  - `obligation_ledger.py`: Post-signature contract register computing `cancel_notice_deadline = expiry_date - notice_days`, vendor agreement coverage gap checks (MSA/NDA/DPA), and quiet scheduled sweeps.
  - `build_boards.py`: One-way projector into two `shadcn/ui` interactive Ducoro Boards (`contract-review-board` and `obligations-calendar-board`).
- `assets/boards/`: Standalone + Ducoro Board SDK progressive-enhancement interactive boards.
