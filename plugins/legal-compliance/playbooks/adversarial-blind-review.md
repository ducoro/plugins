# Isolated Adversarial Blind Review

## Why Physical Isolation Matters

When the same conversation drafts both the contract summary and its self-check, confirmation bias routinely misses cross-clause interactions (for example, a benign liability cap in Section 8 quietly gutted by an uncapped indemnity carveout in Section 11, or an exhibit overriding the main agreement).

## When Blind Review Is Triggered

- **Low risk (`GREEN` routine NDA or minor low-value amendment with zero stealth diffs)**: Exempt from blind review; record deterministic `review_gate.py verify-review` output.
- **Medium / High risk (any `YELLOW` or `RED` finding, any `V1`→`V2` revision with substantive diffs, or any material commercial commitment)**: Dispatch an **isolated, strictly read-only** reviewer session via `ducoro-cli job dispatch` before presenting final sign-off recommendations or approving outbound redlines.

## Dispatch & Collection Protocol

1. Inspect seated Agents via `ducoro-cli space participant list <space-id> --json`. Because `ducoro-cli job dispatch` always opens a **fresh native session** with zero prior context, single-Bot Spaces can dispatch directly to the seated Lead Agent (when multiple Agents are seated, prefer a distinct Agent for perspective diversity).
2. Dispatch the blind reviewer with **only** the objective inputs—path to `<doc-id>.extracted.json`, optional `<doc-id>.diff.json`, declared `partySide`, local `playbook.json` (if present), and the draft `<doc-id>.review.json`. Never pass self-justifications or ask leading questions ("confirm this looks fine"). Instruct the job to stay **strictly read-only**:
   ```sh
   ducoro-cli job dispatch --space <space-id> --agent <reviewer-agent-id> --name "legal-blind-review" \
     "Strictly read-only adversarial contract audit. Read <data-dir>/reviews/<doc-id>.extracted.json, <data-dir>/reviews/<doc-id>.diff.json (if present), <data-dir>/playbook.json (if present), and <data-dir>/reviews/<doc-id>.review.json. Apply all 3 adversarial lenses in playbooks/adversarial-blind-review.md. Cite exact paragraph/section quotes for every finding. Do not edit any files."
   ```
3. Collect results via `ducoro-cli job status <job-id> --json` and `ducoro-cli job log <job-id>`.

## Three Orthogonal Adversarial Lenses

Every blind reviewer evaluates the contract independently through these three lenses:

### Lens 1: Adversarial Counterparty Counsel ("How Would I Exploit This?")
Assume the counterparty turns hostile six months after signing. Walking strictly through the literal text:
- How could they withhold or delay payment indefinitely (acceptance traps, PO technicalities, set-off rights)?
- How could they bypass the liability cap (broad indemnity carveouts, confidentiality breach carveouts, "any breach" wording)?
- How could they claim ownership or perpetual free use of the principal's pre-existing IP, tools, or data?
- How could they lock the principal in via auto-renewal or walk away without paying for work in progress?

### Lens 2: Silent-Gap & Cross-Clause Conflict Hunter
Ignore what looks nice on page 1 and hunt structural holes:
- **Order-of-precedence & Exhibit overrides**: Do schedules, SOWs, order forms, or URL-incorporated terms override protective clauses in the main MSA?
- **Cross-clause cancellation**: Does a survival clause, definition of "Confidential Information", or "Feedback" clause silently undo protections granted elsewhere?
- **Silent omissions**: Are liability caps, change-order billing, cure periods, independent-development carveouts, or post-termination data deletion completely absent?
- **Stealth diff anomalies** (for `V1`→`V2`): Did any numeric figure, party label (`Party A` / `Party B`), currency, notice day count, or governing-law venue change outside tracked revisions?

### Lens 3: Grounding, Perspective & Outbound Hygiene Check
Verify factual integrity and operational safety:
- Is every finding consistent with the principal's declared `partySide` (no inverted flags)?
- Is every quoted clause verbatim from the extracted text with no fabricated section numbers or hallucinated statutory citations?
- If an outbound redline file exists, does it stay strictly free of internal fallback thresholds, candid internal worries, placeholder tokens, or mismatched counterparty names?

## Disposition & Recording Clearance

1. Verify every blind-review finding directly against the source text; drop speculative nitpicks with brief rationale.
2. Patch every confirmed gap in `review.json` **and** write clearance into `review.json` (`independentReview: { completed: true, jobId: "...", reviewerAgentId: "...", unresolvedCriticalCount: 0 }`).
3. **Re-run `review_gate.py verify-review`** (including `--diff` if a revision diff exists) **after** updating `independentReview` so `gate-state.json` records `independentReviewCleared: true` and the final `reviewHash` before running `review_gate.py approve`.
