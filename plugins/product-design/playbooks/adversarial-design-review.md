# Isolated Adversarial Design & Parity Blind Review

Authors normalize their own visual shortcuts, skip empty/error states, and miss subtle implementation drift. Before locking any high-impact developer handoff, design-system breaking change, or post-implementation Design Parity QA pass, dispatch an **isolated read-only blind review** via `ducoro-cli job dispatch`.

## 1. Environment Isolation Rules

- Find a reviewer agent via `ducoro-cli space participant list <space-id> --json`.
- Dispatch with `ducoro-cli job dispatch --space <space-id> --agent <agent-id> --name "design-blind-review" "<brief>"` and inspect via `ducoro-cli job status <job-id>` / `ducoro-cli job log <job-id>`.
- Pass **only** grounded artifacts (design screenshots/mockups, rendered implementation screenshots, `handoff-spec.json`, `token-audit.json`, `a11y-audit.json`, `research-<study>.json`). Do **not** include author rationalizations or "why we compromised" commentary.
- Reviewer is **read-only**: it never edits specs, approves locks, or posts to external tools.

## 2. Two Orthogonal Review Lenses

### Lens 1 — Cold-Start First-Time User & Accessibility Skeptic
Assume you have never seen this product before and are navigating with a keyboard, 200% zoom, or a screen reader:
1. **2-second clarity**: What draws the eye first, and does it match the user's primary task? Where does cognitive load or jargon force guessing?
2. **State & edge-case ambush**: What happens with 0 items (`empty`), 100+ items, 3× longer localized strings, slow/failed networks (`loading`/`error`), and mid-flow cancellation?
3. **Accessibility blind spots**: Challenge every claim in `a11y-audit.json`—check keyboard flow, modal focus traps, error recovery announcements, non-color state signaling, and touch-target crowding that static scanners miss.
4. **Evidence skepticism**: If the spec cites user research, verify whether the design actually addresses the high-prevalence observation or over-rotates on a single noisy quote.

### Lens 2 — Engineering Handoff & Design-Parity Auditor
Assume you are an engineer implementing this spec cold—or a QA reviewer comparing the source design side-by-side against the live rendered implementation:
1. **Ambiguity hunt**: List every place an engineer would have to guess (unmapped tokens, missing breakpoints, unspecified truncation/wrapping, missing animation duration/easing, undocumented API/loading behavior).
2. **Five required Design-Parity surfaces** (when comparing source visual vs. rendered implementation):
   - **Typography**: font family/fallback, weights, sizes, line-height, wrapping/truncation.
   - **Spacing & layout rhythm**: grid tracks, padding, gaps, alignment, viewport overflow hiding controls.
   - **Colors & tokens**: semantic token fidelity, dark/light consistency, contrast, borders/radii.
   - **Imagery & asset fidelity**: real assets/icons vs. broken crops, blurry scaling, or accidental placeholder shapes.
   - **Copy & states**: exact app copy, empty/error/loading states, and zero prompt leakage.
3. **Normalization gate**: Confirm source and implementation captures use the same viewport, theme, state, and pixel density before filing visual drift findings. Flag density/crop mismatch explicitly instead of inventing false findings.

## 3. Severity & Blocking Rule

Classify every finding as:
- **P0 (Blocker)**: Broken core flow, severe accessibility barrier, impossible task, unreadable text, or unverified critical spec omission.
- **P1 (Major)**: Clear usability regression, missing required state, major visual/token mismatch, or ambiguous destructive action.
- **P2 (Moderate)**: Noticeable layout/spacing/typography drift, responsive wrap defect, or terminology inconsistency.
- **P3 (Polish)**: Minor refinement that does not block handoff or release.

**Hard gate**: Any open **P0, P1, or P2** finding keeps Design Parity QA `blocked`. Fix the defect, capture fresh post-fix evidence at the exact same viewport and state, and re-verify before closing.
