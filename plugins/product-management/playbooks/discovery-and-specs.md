# Discovery, Product Brainstorming & PRD Specification Gate

## 1. Sharp Brainstorming Before Converging

Match the conversation mode before drafting any spec:
- **Problem Exploration**: Anchor on who experiences the pain, current workarounds, and cost of inaction before discussing features. Separate symptoms from structural causes.
- **Solution Ideation**: Diverge first (5–7 distinct options, including one subtraction option and one inverted approach) using HMW ("How might we [outcome] for [user] without [constraint]?"), JTBD, Opportunity Solution Trees, or First Principles before narrowing.
- **Assumption Testing**: Name the single riskiest assumption (user, problem, solution, business, feasibility, adoption) and propose the cheapest experiment to falsify it before building.
- **Strategy & OODA**: When the team is stuck over-deliberating in a fast-moving window, frame reversible bets so the team can Observe → Orient → Decide → Act and learn from real usage.

Watch for classic traps: solutioning before problem framing, copying competitors without user evidence, and anchoring on the first idea.

## 2. Deterministic PRD Gate (`scripts/spec_gate.py`)

Before committing engineering capacity to a PRD (`prd-spec.json`), run `spec_gate.py evaluate`:

1. **10-item explicit `prdChecklist`** (see `references/checklists-and-rubrics.md`): Missing or `fail` items always block. Five critical items (`problem_grounded`, `explicit_non_goals`, `p0_ruthless_cap`, `testable_acceptance_criteria`, `success_metrics_quantified`) are **non-waivable**.
2. **Problem grounding & explicit non-goals**:
   - `problemStatement` must be substantive and cite `evidenceSources` (research study, support data, or metric report).
   - `nonGoals` must contain at least `minNonGoals` (default `2`) entries, each with explicit `item` and `rationale` to prevent mid-sprint scope creep.
3. **Ruthless P0 cap & unambiguous acceptance criteria**:
   - Every requirement specifies `id`, `priority` (`P0`/`P1`/`P2`), `summary`, and `acceptanceCriteria` (non-empty list for all `P0` and `P1`).
   - When total requirements `>= 4`, if `P0` share exceeds `maxP0SharePct` (default `70%`), `spec_gate.py` raises `p0_inflation` (waivable only with explicit human scope).
   - Acceptance criteria are scanned for untestable vague terms (`fast`, `user-friendly`, `intuitive`, `seamless`, `robust`, `easily`, `as expected`) without a measurable threshold (flagged as waivable `vague_acceptance_criteria` with scope `ac:<reqId>:<index>`), plus placeholders (`TBD`, `[TODO]`, `Lorem ipsum`, `{{...}}`, always hard blockers).
4. **Quantified leading + lagging success metrics**:
   - `successMetrics` must include at least one `leading` and one `lagging` metric, each with numeric `baseline`, numeric `target`, `unit`, and `evalWindow`.
5. **Zero open blocking questions**:
   - Any `openQuestions[]` entry with `blocking: true` and `status != "resolved"` is a non-waivable hard blocker (`unresolved_blocking_question`).
6. **Optional roadmap linkage (`--roadmap-audit`)**:
   - When `--roadmap-audit` is passed and `roadmapItemId` is set on the spec, verifies the item exists in the roadmap and surfaces if its dependencies are currently broken.
7. **Tamper-proof lock (`approve` / `verify-spec`)**:
   - `approve` recomputes `evaluate` fresh (rejecting forged or stale `eval.json`) and pins `specHash` (and `roadmapAuditHash` when provided) in `approvals/spec-locks.json` + append-only `approvals/spec-lock-history.jsonl`.
