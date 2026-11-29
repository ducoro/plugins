# Design Critique, Research Synthesis, UX Copy & Developer Handoff

## 1. Stage-Aware Design Critique

Before critiquing any mockup, flow, or live screen, state three anchors explicitly:
1. **Product & user goal**: Who is acting and what task must succeed?
2. **Stage**: `exploration` (challenge problem framing, IA, flow) vs. `refinement` (hierarchy, states, system consistency) vs. `final_polish` (a11y, copy, tokens, edge cases). Never nitpick pixel alignment during early exploration.
3. **Evidence bounds**: Cite exact screenshots, Figma frames, or HTML files inspected in this session. Never critique from memory or assume unviewed states work.

Separate every finding into **Objective defects** (usability blockers, a11y failures, token/state omissions, broken hierarchy) vs. **Subjective polish suggestions** (optional refinements that defer to the human's taste).

## 2. Quote-Grounded User Research Synthesis (`scripts/research_ledger.py`)

Use the research method baselines in `references/checklists-and-rubrics.md` when planning studies (interviews / usability tests: 5–8 participants; card sorting: 15–30; diary studies: 10–15; surveys: 30+ directional / 100+ quantitative).

When synthesizing transcripts, usability notes, or survey exports:
1. **Ingest every raw source first** via `research_ledger.py ingest` (assigning a stable `--participant` ID per unique person and keeping raw files immutable under `<data-dir>/research/<study>/sources/`).
2. **Author `synthesis.json`** with:
   - `themes[]`: each containing `themeId`, `title`, `observation` (strictly factual behavior/count—avoid vague `"most users"` without exact counts), `interpretation` (design meaning separated from observation), `claimedParticipantCount`, and `quotes[]` (`participantId`, `sourceFile`, `text`).
   - `recommendations[]`: linked to `themeIds`, `impact`, `effort`, and explicit `openQuestions`.
3. **Verify deterministically** via `research_ledger.py verify-synthesis`:
   - **Zero quote fabrication**: Every `quote.text` must match a real substring (whitespace-normalized) of the cited raw `sourceFile`. Unmatched quotes fail the gate (`unverified_quote`).
   - **Anti-false-consensus math**: Multiple quotes from the same `participantId` count as **1** unique participant. If `claimedParticipantCount` disagrees with deduplicated reality, the gate fails (`prevalence_mismatch`). Themes backed by only 1 unique participant are flagged `single_participant_bias`; studies below method baseline receive `low_sample_warning`.
4. **Close the loop**: Record accepted design decisions via `research_ledger.py record-decision`, linking `themeId -> decision -> specId` so handoffs trace back to real user evidence.

## 3. UX Copy & Terminology Guards (Inside `handoff_gate.py`)

Respect Bot `PROFILE.md` and the project's own tone guide—never enforce a generic house voice. Enforce only objective comprehension and safety baselines:
- **Zero placeholders**: Block `Lorem ipsum`, `[TODO]`, `TBD`, `XXX`, `placeholder text`, and unexpanded `{{var}}` tokens across `title`, `copyEntries`, `states`, `notApplicableStates`, and `parityQa`.
- **Destructive confirmation clarity**: Any `copyEntries[]` entry with `kind: "confirm_dialog"` and `destructive: true` must name the concrete object/consequence in `title` + `body` (not bare `"Are you sure?"`) and label `confirmLabel` / `cancelLabel` with specific verbs (block ambiguous `"OK"` / `"Cancel"` / `"Yes"` / `"No"` pairs).
- **Actionable errors**: Every `copyEntries[]` entry with `kind: "error"`—and `states.error`—must state what failed and a concrete recovery action (flag raw codes like `"Error 500"` or `"Something went wrong"` alone).
- **Specific CTAs**: Flag vague `kind: "cta"` primary labels (`"Submit"`, `"Click here"`, `"OK"`).
- **Glossary consistency**: `<data-dir>/glossary.json` (plus any extra `--glossary`) defines canonical product terms and `forbiddenSynonyms`; every copy and state entry is scanned for `terminology_drift` and pinned by `glossaryHash`.
- **Localization expansion warning**: Entries declaring `maxChars` are checked against a `1.35x` expansion factor (German/French/localized strings) to warn of truncation risk early.

## 4. Developer Handoff & Tamper-Proof Lock (`scripts/handoff_gate.py`)

Before handing a design to engineering (or closing post-implementation QA):
1. **Complete all 10 explicit `handoffChecklist` items** (see `references/checklists-and-rubrics.md`). Any missing item or `fail` item blocks the gate. Critical items (`states_documented`, `no_ghost_tokens`, `a11y_no_p0`, `no_placeholder_copy`, `parity_qa_passed`) are **non-waivable**.
2. **Cover all 8 interaction states**: `default`, `hover`, `focus`, `active`, `disabled`, `loading`, `error`, `empty`. `states.default` is always required; genuinely static surfaces may justify other omitted states in `notApplicableStates` with a non-empty rationale.
3. **Bind real evidence**: Pass `--token-audit` and `--a11y-audit` (and optional `--glossary`) to `evaluate`, `approve`, and `verify-handoff`:
   - `tokensUsed` must be non-empty and every token must exist in the verified `token-audit.json` output (**zero ghost tokens**).
   - Unresolved `P0` accessibility issues, invalid/empty audit reports, or token circular/undefined references block approval permanently (cannot be waived).
   - If `parityQa` is present (or `phase == "post_implementation_qa"`), all 5 `surfacesChecked` must be evaluated, `sourceCapture` and `implCapture` must be distinct, `status` must be `"passed"`, and zero open `P0`/`P1`/`P2` findings may remain.
4. **Human sign-off & hash lock**: After explicit human approval, run `handoff_gate.py approve` (passing `--waiver-reason` and exact `--waiver-scope` only when waiving waivable non-P0 exceptions). `approve` recomputes `evaluate` fresh before writing the `sha256` lock pinning `spec.json`, `token-audit.json`, `a11y-audit.json`, and `glossary.json`. Any later 1-byte edit invalidates the lock (`hash_mismatch` / `eval_stale`) until re-evaluated and re-approved.
