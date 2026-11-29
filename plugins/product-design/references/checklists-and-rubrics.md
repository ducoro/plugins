# Explicit Checklists, Rubrics & Decision Skeletons

Every implicit design obligation is surfaced here as an explicit rubric enforced across scripts (`a11y_audit.py`, `token_audit.py`, `research_ledger.py`, `handoff_gate.py`) and boards (`design-quality-board`, `research-and-handoff-board`).

---

## 1. WCAG 2.1 AA 14-Item Audit Checklist

| # | Criterion | Check ID | Enforcement Mode | Pass Standard |
|---|---|---|---|---|
| 1 | 1.1.1 Non-text Content | `wcag_1_1_1_alt` | Automated (`a11y_audit.py`) + Manual quality check | All meaningful `<img>` have descriptive `alt`; decorative images use `alt=""` |
| 2 | 1.3.1 Info & Relationships | `wcag_1_3_1_semantics` | Automated (headings/labels) + Manual landmarks | Logical heading hierarchy (no level skips); semantic landmarks & tables |
| 3 | 1.4.1 Use of Color | `wcag_1_4_1_color_only` | Manual | Status, errors, and links never rely on color alone (icons/text/underline) |
| 4 | 1.4.3 Contrast (Minimum) | `wcag_1_4_3_text_contrast` | Automated (`a11y_audit.py` / `token_audit.py`) | Exact ratio `>= 4.5:1` (normal text) and `>= 3.0:1` (large text) |
| 5 | 1.4.10 Reflow / 200% Zoom | `wcag_1_4_10_reflow` | Manual (live viewport) | No horizontal scrolling or clipped controls at 320px width or 200% zoom |
| 6 | 1.4.11 Non-text Contrast | `wcag_1_4_11_ui_contrast` | Automated (`a11y_audit.py`) | UI component boundaries, icons, and focus indicators `>= 3.0:1` |
| 7 | 2.1.1 Keyboard Access | `wcag_2_1_1_keyboard` | Automated (clickable div/span) + Manual flow | Every action operable by keyboard alone (Tab/Enter/Space/Esc/Arrows) |
| 8 | 2.1.2 No Keyboard Trap | `wcag_2_1_2_focus_trap` | Manual | Modals trap focus while open and restore focus to trigger on Escape/close |
| 9 | 2.4.3 Focus Order | `wcag_2_4_3_focus_order` | Automated (`tabindex > 0`) + Manual | Visual and DOM Tab sequence match logical reading order |
| 10 | 2.4.7 Focus Visible | `wcag_2_4_7_focus_visible` | Automated (`outline: none` check) + Manual | Clear visible focus ring on every focusable control |
| 11 | 2.5.5 / 2.5.8 Target Size | `wcag_2_5_8_target_size` | Automated (explicit CSS/inline sizes) + Manual | `>= 24x24px` AA floor (`P1` below 24px); `>= 44x44px` touch target baseline (`P2` 24–43px) |
| 12 | 3.1.1 Language of Page | `wcag_3_1_1_lang` | Automated (`<html lang>`) | Document declares valid primary `lang` attribute |
| 13 | 3.3.1 / 3.3.2 Errors & Labels | `wcag_3_3_labels_errors` | Automated (form labels) + Manual errors | Every input has programmatic label; errors identify field and recovery action |
| 14 | 4.1.2 Name, Role, Value | `wcag_4_1_2_name_role` | Automated (empty button/link) + Manual SR | Interactive controls expose accessible name, role, and dynamic state (`aria-live`) |
| 15 | 2.3.3 Reduced Motion | `wcag_2_3_3_reduced_motion` | Manual | `prefers-reduced-motion` disables non-essential motion |

---

## 2. 10-Item Developer Handoff Gate (`handoffChecklist`)

Enforced deterministically by `scripts/handoff_gate.py`. Every item must be `"pass"` (or `"waive"` with non-empty `waiverReason` **only** where waivable).

| # | Key | Waivable? | Requirement |
|---|---|---|---|
| 1 | `states_documented` | **No** | All 8 interaction states (`default`, `hover`, `focus`, `active`, `disabled`, `loading`, `error`, `empty`) specified (`default` required; other N/A states justified in `notApplicableStates`) |
| 2 | `no_ghost_tokens` | **No** | Non-empty `tokensUsed` where every token exists in verified `token-audit.json` |
| 3 | `a11y_no_p0` | **No** | Linked `a11y-audit.json` contains zero `P0` blockers and records manual-test owners |
| 4 | `no_placeholder_copy` | **No** | Zero `Lorem ipsum`, `[TODO]`, `TBD`, or unexpanded template variables across spec copy and states |
| 5 | `parity_qa_passed` | **No** | Pre-handoff design review complete; if post-implementation `parityQa` is present, all 5 `surfacesChecked` pass with zero open `P0/P1/P2` findings |
| 6 | `responsive_breakpoints` | Yes (scoped) | Desktop, tablet, and mobile layout behavior explicitly documented |
| 7 | `edge_cases_covered` | Yes (scoped) | Long-text truncation, zero/max data counts, and slow-network behavior specified |
| 8 | `copy_and_glossary_aligned` | Yes (scoped) | Actionable error copy, explicit destructive confirmation labels, and glossary alignment verified |
| 9 | `motion_and_reduced_motion` | Yes (scoped) | Transitions specify duration/easing and `prefers-reduced-motion` fallback |
| 10 | `research_traceability` | Yes (scoped) | Major UX changes cite verified research theme IDs or explicit product/business rationale |

---

## 3. Five Required Design-Parity QA Surfaces

Every post-implementation parity check (`parityQa.surfacesChecked`) must explicitly evaluate all five surfaces on matched viewport, theme, state, and density captures:

1. `typography`: Font family/fallback, weights, optical sizes, line-height, wrapping, truncation.
2. `spacing_layout`: Margins, padding, grid tracks, alignment, radii, viewport overflow check.
3. `colors_tokens`: Token mapping accuracy, light/dark parity, semantic exception tones, contrast.
4. `imagery_assets`: Real icons/images/crops, aspect ratios, sharpness, zero accidental CSS/placeholder substitutions.
5. `copy_states`: Exact UX copy, empty/loading/error states, zero debug/prompt text leakage.

---

## 4. User Research Method & Sample-Size Baselines

| Method (`method`) | Minimum Baseline (`minSampleBaseline`) | Primary Use |
|---|---|---|
| `interview` | `5` unique participants | Deep needs, mental models, workflow context |
| `usability_test` | `5` unique participants | Task completion, friction points, prototype validation |
| `diary` | `10` unique participants | Longitudinal habits over 2–8 weeks |
| `card_sort` | `15` unique participants | Information architecture and taxonomy grouping |
| `survey` | `30` unique respondents (`100+` for statistical claims) | Quantifying prevalence and preference splits |

- Any theme supported by `< 2` unique participants is flagged `single_participant_bias`.
- Any study below its method's `minSampleBaseline` receives `low_sample_warning` (still valid as directional evidence, never framed as broad consensus).

---

## 5. UX Copy Anti-Pattern Quick Table

| Category | Blocked / Flagged Pattern | Preferred Pattern |
|---|---|---|
| Placeholder | `Lorem ipsum`, `[TODO]`, `TBD`, `XXX`, `{{token}}` | Real domain-realistic copy |
| Destructive Confirm | Title `"Are you sure?"` or buttons `"OK"` / `"Cancel"` / `"Yes"` / `"No"` | Specific title + consequence + verb buttons (`"Delete 3 files"` / `"Keep files"`) |
| Error Message | Raw code (`"Error 500"`) or dead-end (`"Something went wrong."`) | What happened + why (if known) + concrete next action |
| Primary CTA | Bare `"Submit"`, `"Click here"`, `"OK"` | Outcome verb (`"Save changes"`, `"Publish handoff"`) |
| Terminology | Using a `glossary.json` forbidden synonym | Single canonical term across screens |
