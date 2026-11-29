# Design System Tokens & WCAG 2.1 AA Accessibility Protocol

## 1. Design Token Auditing (`scripts/token_audit.py`)

Never eyeball CSS variables or W3C DTCG JSON files for drift. Run `token_audit.py audit` to enforce objective invariants without dictating brand aesthetics:

1. **Supported token sources (repeatable `--tokens`)**:
   - **CSS files**: Parses `:root` (light theme) and `.dark` / `[data-theme="dark"]` / `@media (prefers-color-scheme: dark)` (dark theme) custom properties (`--name: value`), resolving nested `var(--ref, fallback)` chains.
   - **W3C DTCG JSON (`.json` / `.tokens.json`)**: Parses nested `$value` (or `value`) trees and `{group.token}` alias references; optional top-level `light` / `dark` mode maps or `$extensions.mode` maps are paired automatically.
2. **Objective hard blockers (fail gate, exit 2)**:
   - `circular_reference`: Token alias cycle (`A -> B -> A`).
   - `undefined_token_ref`: `var(--missing)` or `{missing.token}` referencing a token that does not exist (including inside nested `var(--a, var(--missing))` fallbacks).
   - `semantic_contrast_failure`: Built-in semantic foreground/background pairs (`--foreground`/`--background`, `--card-foreground`/`--card`, `--popover-foreground`/`--popover`, `--primary-foreground`/`--primary`, `--secondary-foreground`/`--secondary`, `--muted-foreground`/`--muted`, `--accent-foreground`/`--accent`, `--destructive-foreground`/`--destructive`) plus any custom pairs in `design-config.json` that resolve to parseable sRGB colors (`#hex`, `rgb()`, `rgba()`, `hsl()`, `hsla()`, standard CSS named colors) and fall below threshold. Dark mode inherits un-overridden `:root` tokens so partial dark overrides are accurately contrast-checked.
     - Note: Modern wide-gamut color spaces (`oklch()` / `lab()` / `color-mix()`) are recorded under `nonSrgbTokens` (not guessed or falsely failed)—supply sRGB equivalents in `--pairs-json` or `design-config.json` when verifying their exact WCAG ratio.
   - `breakingTokenChanges` (when `--prev-snapshot` is passed): Removing or renaming any existing `light` or `dark` token fails the audit (`passed: false`, exit 2) until the human signs off a migration plan.
3. **Drift & hygiene signals (surface on board, never block custom brand taste)**:
   - `missingDarkPairs` / `missingLightPairs`: A color token defined in one theme mode without a matching token in the opposite mode when both modes exist.
   - `hardcodedColors`: Raw `#hex` / `rgb()` / `hsl()` values found inside `--source-dir` UI files (`.css`, `.html`, `.jsx`, `.tsx`) outside token-definition blocks, reported with exact `file:line:value`.
   - `diff` (`addedTokens`, `removedTokens`, `changedTokens`, `noMaterialChange`): When `noMaterialChange` is `true` and zero blockers exist, stay silent during recurring sweeps.

## 2. WCAG 2.1 AA Auditing (`scripts/a11y_audit.py`)

Automated scanning catches only ~30% of real accessibility barriers. Treat `a11y_audit.py` as an objective baseline—never as a certificate of full compliance.

1. **Exact WCAG 2.1 Contrast Math**:
   - Uses the exact sRGB linearization formula (`c <= 0.04045 ? c/12.92 : ((c+0.055)/1.055)^2.4`) and relative luminance `L = 0.2126*R + 0.7152*G + 0.0722*B`.
   - Semi-transparent foreground colors (`#RRGGBBAA`, `rgba()`, `hsla()`) are alpha-composited over their opaque background (or optional `backdrop` color for semi-transparent surfaces) before luminance is computed. Display ratios are floored to 2 decimal places so `4.496:1` never displays as `4.5:1` while failing.
   - Thresholds:
     - Normal text: `>= 4.5:1`
     - Large text (`>= 24px` normal or `>= 18.66px` bold): `>= 3.0:1`
     - Non-text UI components & graphical indicators (1.4.11): `>= 3.0:1`
   - Invalid or non-finite color strings fail closed (`invalid_color`, `P0`).
2. **Objective Markup & CSS Checks (`--target` file or directory)**:
   - Note: `--target` audits semantic markup, target sizes, and focus-outline rules only—it does **not** auto-extract inline CSS `color`/`background` pairs. Pass `--pairs-json <contrast-pairs.json>` whenever auditing standalone HTML/CSS prototypes without a token file.
   - `missing_alt` (`P0`, WCAG 1.1.1): `<img>` without an `alt` attribute (`alt=""` is valid for decorative images), or `<input type="image">` without non-empty `alt`.
   - `empty_interactive_name` (`P0`, WCAG 4.1.2): `<button>` or `<a href>` with no visible text, no `aria-label` / `aria-labelledby` / `title`, and no child `<img>` with non-empty `alt`.
   - `missing_form_label` (`P0`, WCAG 3.3.2): `<input>` (excluding `hidden`, `submit`, `button`, `reset`, `image`), `<select>`, or `<textarea>` with no `<label for>`, no enclosing `<label>`, and no `aria-label` / `aria-labelledby` / `title`.
   - `non_semantic_clickable` (`P0`, WCAG 2.1.1): `<div>`, `<span>`, `<li>`, `<img>`, or href-less `<a>` with `onclick`/`onClick` lacking interactive `role` and `tabindex="0"`.
   - `focus_outline_removed` (`P1`, WCAG 2.4.7): CSS strips `outline: none` / `outline: 0` without a visible non-`none` `:focus-visible` indicator (comments stripped; rule-scoped).
   - `positive_tabindex` (`P1`, WCAG 2.4.3): `tabindex > 0` breaking logical focus order.
   - `heading_level_skip` (`P1`, WCAG 1.3.1): Heading hierarchy jumps more than one level (e.g., `<h1>` directly to `<h3>`).
   - `missing_lang` (`P1`, WCAG 3.1.1): Full HTML document `<html>` tag missing a non-empty `lang` attribute.
   - `small_touch_target` (`P1`, WCAG 2.5.8, `< 24px`) & `touch_target_below_44px` (`P2` warning, WCAG 2.5.5, `24–43px`): Explicit inline or CSS rule width/height on interactive controls (`button`, `a`, `input`).
3. **Mandatory Residual Manual Checks (`manualChecksRequired`)**:
   Every report explicitly emits the remaining checks that static tooling and screenshots cannot verify:
   - Full keyboard-only navigation (Tab, Shift+Tab, Enter/Space, Escape, arrow keys in composite widgets).
   - Modal/dialog focus trap and focus restoration on close.
   - Screen-reader announcement quality (VoiceOver / NVDA / TalkBack) including live regions (`aria-live`).
   - 200% browser zoom and 320px reflow with zero horizontal scrolling or clipped controls.
   - Non-color state cues (error/status never conveyed by color alone) and `prefers-reduced-motion` behavior.
