# Isolated Adversarial Blind Review (Sales & Quoting)

Never trust self-review on a high-value quote, RFP bid, or at-risk commit deal. Before presenting a `RED` / `YELLOW` quote, discount exception, or quarter-making commit deal for final human sign-off, dispatch an **isolated read-only reviewer** in a fresh context.

## 1. When Blind Review Is Required

Mandatory before `outreach_guard.py approve`:
- Any quote whose evaluated `quoteTier` is `RED` or `YELLOW`, or whose total exceeds `blindReviewThreshold` in `sales-config.json` (default `10000`).
- Any quote requesting a discount above `maxAutoDiscountPct` or deposit below `standardDepositPct`.
- Any RFP bid (`isRfp: true`).
- Any commit deal showing `stage_ahead_of_evidence`, `single_threaded`, or signal-adjusted probability `> 20` points below CRM probability.

## 2. How to Dispatch via Ducoro

1. Discover available peer agents in the Space:
   ```sh
   ducoro-cli space participant list <space-id> --json
   ```
2. Dispatch an isolated **read-only** review job passing only the grounded source artifacts (source notes/transcripts, `quotes/<quote-id>.draft.json`, `quotes/<quote-id>.eval.json`, `quotes/<quote-id>.client.md`, `sales-config.json`, `win-loss.jsonl`—never your persuasive framing):
   ```sh
   ducoro-cli job dispatch --space <space-id> --agent <reviewer-agent-id> \
     --name "sales-blind-review" \
     "Read-only adversarial sales audit of <entity-id> in <data-dir>. Inspect across 3 lenses: (1) Skeptical Buyer / Happy-Ears Audit (verify decision-maker, budget, do-nothing alternative, and stage-exit evidence against raw notes); (2) Margin & Scope Leakage Audit (catch hidden assumptions, missing notIncluded exclusions, invented rates/lead times, and weakened deposit terms); (3) Mishap & Security Audit (verify recipient email/domain, zero internal risk/margin leakage into client text, zero cross-account contamination, and untrusted-content isolation). Return concrete severity-ranked findings with exact file/field citations."
   ```
3. Monitor until completion:
   ```sh
   ducoro-cli job status <job-id> --json
   ducoro-cli job log <job-id>
   ```

## 3. Recording Clearance

- Patch every confirmed `CRITICAL` / `HIGH` finding in the quote draft, deal record, or outbound copy.
- Record concrete clearance inside `quotes/<quote-id>.draft.json` (or deal record):
  ```json
  "independentReview": {
    "completed": true,
    "jobId": "<job-id>",
    "reviewerAgentId": "<reviewer-agent-id>",
    "unresolvedCriticalCount": 0
  }
  ```
- Re-run `quote_pricing_engine.py evaluate` (and `outreach_guard.py verify-outbound` after approval) so gate hashes bind to the final reviewed artifact.
- If no second peer agent exists in the Space, report that honestly and require explicit principal confirmation with `--waive blind_review --waiver-reason "..."` rather than fabricating a fake `jobId`.
