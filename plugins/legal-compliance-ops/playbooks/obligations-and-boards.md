# Post-Signature Obligations, Coverage Gaps & Interactive Boards

## 1. Why Post-Signature Tracking Matters

Most operational legal losses happen **after** signature: missing a 60-day auto-renewal opt-out notice window, continuing to share personal data with a vendor that has no DPA, or forgetting surviving confidentiality/indemnity obligations after a contract expires.

## 2. Obligation Ledger Mechanics (`scripts/obligation_ledger.py`)

Every signed agreement is recorded in `<data-dir>/obligations.json` with deterministic date arithmetic:
- **True action date is the cancel-notice cutoff, not the expiry date**:
  - When `autoRenew` is `true` and `noticeDays > 0`, `cancelNoticeDeadline = expiryDate - noticeDays`.
  - Urgency buckets are evaluated strictly against `cancelNoticeDeadline` (for auto-renewing agreements) or `expiryDate` (for fixed-term agreements):
    - `overdue`: `< 0` days remaining
    - `critical_14d`: `0..14` days remaining
    - `warning_30d`: `15..30` days remaining
    - `upcoming_60d`: `31..60` days remaining
    - `healthy`: `> 60` days remaining
- **Upsert an agreement** (`--status` accepts `active`, `in_negotiation`, `expired`, `terminated`; non-`active` records map to urgency `inactive` so drafts never trigger false alerts):
  ```sh
  python3 <plugin-root>/scripts/obligation_ledger.py upsert \
    --data-dir <data-dir> \
    --id msa-acme-2026 \
    --counterparty "Acme Cloud Inc." \
    --agreement-type MSA \
    --status active \
    --effective-date 2026-01-15 \
    --expiry-date 2027-01-15 \
    --auto-renew true \
    --notice-days 60 \
    --handles-personal-data true \
    [--includes-confidentiality true] \
    [--surviving "3-year confidentiality,IP indemnity"] \
    [--notes "Annual cap increase limited to 5%"] \
    --owner "Principal" \
    --source-file "contracts/acme-msa-signed.docx"
  ```
- **Batch import existing agreements** (accepts a JSON array or `{"contracts": [...]}`):
  ```sh
  python3 <plugin-root>/scripts/obligation_ledger.py import --data-dir <data-dir> --file <existing-contracts.json>
  ```
- **List registered agreements**:
  ```sh
  python3 <plugin-root>/scripts/obligation_ledger.py list --data-dir <data-dir> [--counterparty "Acme Cloud Inc."]
  ```
- **Quiet scheduled sweep** (returns `outcome: "no_material_change"` when nothing entered a higher urgency tier or changed since the last sweep):
  ```sh
  python3 <plugin-root>/scripts/obligation_ledger.py sweep --data-dir <data-dir> [--as-of YYYY-MM-DD]
  ```
- **Vendor coverage gap check** (checks NDA / MSA / DPA / SOW coverage per counterparty—including active `SOW` without an active `MSA`—and flags expired contracts carrying surviving clauses):
  ```sh
  python3 <plugin-root>/scripts/obligation_ledger.py vendor-coverage --data-dir <data-dir> [--counterparty "Acme Cloud Inc."]
  ```

## 3. Interactive `shadcn/ui` Boards & Cross-Space Relay

Project `<data-dir>` one-way into Space-local board directories (never point boards directly at host paths outside `assets/`):

1. Provision or attach boards in the Space once (if not already present):
   ```sh
   ducoro-cli board list --space <space-id> --json
   ducoro-cli board new --title "Contract Review & Diff Board" --space <space-id> --json
   ducoro-cli board new --title "Obligations & Renewal Calendar" --space <space-id> --json
   # Optional: attach an existing board into the current Space
   ducoro-cli board link --space <space-id> --board boards/<board-id> --json
   ```
2. Project templates and fresh `assets/data.json` (`contract-review-board` exports **all** reviewed contracts in `<data-dir>/reviews/` with an interactive contract switcher; pass `--doc-id <doc-id>` to choose the default active contract; `--all` projects both boards under `<data-dir>/boards/`; `--overwrite-templates` refreshes HTML/CSS/JS):
   ```sh
   python3 <plugin-root>/scripts/build_boards.py --data-dir <data-dir> \
     --board contract-review-board --board-dir <space-work-root>/boards/<review-board-id> [--doc-id <doc-id>] [--overwrite-templates]
   python3 <plugin-root>/scripts/build_boards.py --data-dir <data-dir> \
     --board obligations-calendar-board --board-dir <space-work-root>/boards/<obligations-board-id> [--overwrite-templates]
   ```
3. Verify rendered layout cleanly with zero overflow:
   ```sh
   ducoro-cli render check --file <space-work-root>/boards/<board-id>/index.html --json
   ```
4. Guide the human directly to a contract, finding, or deadline via declared Board SDK commands:
   ```sh
   ducoro-cli board command selectDoc --board boards/<review-board-id> --space <space-id> --arg docId=<doc-id> --json
   ducoro-cli board command filterSeverity --board boards/<review-board-id> --space <space-id> --arg severity=RED --json
   ducoro-cli board command focusFinding --board boards/<review-board-id> --space <space-id> --arg id=<finding-id> --json
   ducoro-cli board command filterUrgency --board boards/<obligations-board-id> --space <space-id> --arg urgency=warning_30d --json
   ```
5. **Cross-Space relay**: When a contract risk, renewal deadline, or signing clearance affects another Space (e.g., finance or project delivery), send a concise auditable memo via `ducoro-cli space mail send <recipient> --subject "<subject>" --body "<body>"`.
