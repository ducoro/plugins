# Isolated Adversarial Product & Scope Blind Review

Product authors unconsciously inflate P0 lists, hide weak evidence behind confident prose, and smooth over painful dependency tradeoffs. Before locking any major PRD, quarterly roadmap commitment, or executive/customer update, run an **isolated read-only blind review** via `ducoro-cli job dispatch`.

## 1. Isolation Rules

- Locate a reviewer agent via `ducoro-cli space participant list <space-id> --json`.
- Dispatch with `ducoro-cli job dispatch --space <space-id> --agent <agent-id> --name "pm-blind-review" "<brief>"` and inspect with `ducoro-cli job status|log <job-id>`.
- Pass **only** grounded artifacts (`prd-spec.json`, `roadmap-audit.json`, `metrics-scorecard.json`, `update.json`, `decisions/adr-log.jsonl`). Exclude author persuasion or verbal excuses.
- Reviewer is strictly **read-only** and never modifies specs, locks approvals, or edits trackers.

## 2. Two Orthogonal Review Lenses

### Lens 1 — Ruthless Executive & Scope Skeptic
1. **Problem vs. solution check**: Is this PRD solving a verified, high-cost user problem—or rationalizing a pre-chosen feature? What happens if we ship nothing for 90 days?
2. **P0 knife test**: Challenge every single P0 requirement—"If we cut this item, does v1 genuinely fail?" Flag hidden scope creep disguised as P0.
3. **Zero-sum roadmap honesty**: If this initiative enters `Now`, what explicitly moved out or slipped? Flag wishful capacity assumptions.
4. **Watermelon detector**: Compare headline status (`GREEN`/`YELLOW`/`RED`) against actual blocked dependencies, slipped dates, and missed metric targets.

### Lens 2 — Cold-Start Engineering & Dependency Auditor
1. **Acceptance criteria ambiguity**: Identify every requirement where two engineers would build different behavior (missing error paths, permissions, limits, rollback/migration rules, or undefined "fast/intuitive" terms).
2. **Hidden dependencies & critical path**: Look for unstated schema migrations, third-party vendor approvals, legal/security reviews, or cross-team bottlenecks missing from `dependencies[]`.
3. **Instrumentation & falsifiability**: Verify how each leading/lagging success metric will actually be measured on day 1 and what threshold would trigger a rollback or pivot.

## 3. Severity & Blocking Rule

- **P0 (Blocker)**: Unresolved blocking question, circular/inverted dependency, missing non-goals, unmeasurable core goal, or customer-update internal leak.
- **P1 (Major)**: Overcommitted sprint load, inflated P0 list, ambiguous P0 acceptance criteria, or watermelon GREEN status hiding real RED/MISS risk.
- **P2 (Moderate)**: Weak alternatives in ADR, missing risk mitigation owner, or executive brief over length budget.
- **P3 (Polish)**: Minor wording clarity improvements.
