# Product Design State Schema & Exit Codes

## Directory Layout (`<data-dir>`)

```text
<data-dir>/
├── design-config.json                # Thresholds, custom semantic contrast pairs, breakpoints
├── glossary.json                     # Canonical product terms & forbidden synonyms
├── reports/
│   ├── token-audit.json              # Latest deterministic token audit & snapshot diff
│   ├── a11y-audit.json               # Latest deterministic WCAG 2.1 AA audit
│   ├── research-<study>.json         # Verified research synthesis report(s)
│   └── handoff-<specId>.json         # Latest handoff evaluation report(s)
├── research/
│   ├── studies.json                  # Ingested study sources + sha256 + participant registry
│   ├── decisions.jsonl               # Append-only insight -> designDecision -> specId log
│   └── <study>/sources/<file>        # Immutable copied raw transcripts (untrusted data; no symlinks)
└── approvals/
    ├── handoff-locks.json            # Tamper-proof sha256 locks per specId
    └── handoff-lock-history.jsonl    # Append-only approval & waiver history
```

## 1. `design-config.json`

```json
{
  "schemaVersion": "1.0.0",
  "wcagNormalMin": 4.5,
  "wcagLargeMin": 3.0,
  "wcagUiMin": 3.0,
  "minTouchTargetAaPx": 24,
  "recommendedTouchTargetPx": 44,
  "l10nExpansionFactor": 1.35,
  "customContrastPairs": [
    { "name": "brand-cta", "fg": "--primary-foreground", "bg": "--primary", "level": "normal" }
  ],
  "requiredBreakpoints": ["desktop", "tablet", "mobile"]
}
```

## 2. `glossary.json`

```json
{
  "schemaVersion": "1.0.0",
  "terms": [
    {
      "canonical": "Space",
      "forbiddenSynonyms": ["Workspace", "Room", "Channel"],
      "notes": "Use Space consistently across navigation, dialogs, and empty states."
    }
  ]
}
```

## 3. `handoff-spec.json` (Input to `handoff_gate.py`)

```json
{
  "specId": "checkout-v2",
  "title": "Checkout Payment Sheet v2",
  "phase": "pre_handoff",
  "owner": "Design Lead",
  "asOf": "2026-11-27",
  "tokensUsed": ["--background", "--foreground", "--primary", "--primary-foreground", "--destructive"],
  "breakpoints": ["desktop", "tablet", "mobile"],
  "states": {
    "default": "Standard form layout with primary Pay CTA",
    "hover": "Primary button darkens 10%",
    "focus": "2px var(--ring) focus-visible outline with 2px offset",
    "active": "Pressed scale 0.99",
    "disabled": "45% opacity, cursor not-allowed while invalid",
    "loading": "Inline spinner inside CTA, inputs locked",
    "error": "Destructive inline alert below card field with retry guidance",
    "empty": "Saved-cards empty state inviting user to add first card"
  },
  "notApplicableStates": {},
  "copyEntries": [
    { "id": "primary-cta", "kind": "cta", "text": "Pay $49.00", "maxChars": 24 },
    { "id": "card-declined", "kind": "error", "text": "Card declined by your bank. Try another card or contact your bank." },
    {
      "id": "remove-card-confirm",
      "kind": "confirm_dialog",
      "destructive": true,
      "title": "Remove Visa ending in 4242?",
      "body": "Recurring invoices will pause until you add another payment method.",
      "confirmLabel": "Remove card",
      "cancelLabel": "Keep card"
    }
  ],
  "researchThemeIds": ["T-01"],
  "handoffChecklist": {
    "states_documented": { "status": "pass" },
    "no_ghost_tokens": { "status": "pass" },
    "a11y_no_p0": { "status": "pass" },
    "no_placeholder_copy": { "status": "pass" },
    "parity_qa_passed": { "status": "pass" },
    "responsive_breakpoints": { "status": "pass" },
    "edge_cases_covered": { "status": "pass" },
    "copy_and_glossary_aligned": { "status": "pass" },
    "motion_and_reduced_motion": { "status": "pass" },
    "research_traceability": { "status": "pass" }
  },
  "parityQa": {
    "status": "passed",
    "viewport": "1440x900@1x",
    "sourceCapture": "captures/figma-checkout.png",
    "implCapture": "captures/impl-checkout.png",
    "surfacesChecked": ["typography", "spacing_layout", "colors_tokens", "imagery_assets", "copy_states"],
    "findings": []
  }
}
```

## 4. `synthesis.json` (Input to `research_ledger.py verify-synthesis`)

```json
{
  "studyId": "onboarding-q4",
  "title": "First-Run Onboarding Usability Study",
  "asOf": "2026-11-27",
  "themes": [
    {
      "themeId": "T-01",
      "title": "Users miss token-paste affordance on first step",
      "observation": "5 of 6 participants scanned the sidebar before noticing the paste field.",
      "interpretation": "Primary setup affordance competes with secondary navigation chrome.",
      "claimedParticipantCount": 5,
      "quotes": [
        { "participantId": "P01", "sourceFile": "p01.md", "text": "I looked at the left menu first and missed the input box." }
      ]
    }
  ],
  "recommendations": [
    { "id": "R-01", "themeIds": ["T-01"], "title": "Elevate single primary setup card", "impact": "high", "effort": "low" }
  ]
}
```

## 4b. `contrast-pairs.json` (Input to `a11y_audit.py --pairs-json`)

```json
{
  "pairs": [
    { "name": "primary-cta", "fg": "#ffffff", "bg": "#1d4ed8", "level": "normal" },
    { "name": "muted-caption", "fg": "rgba(17, 17, 17, 0.72)", "bg": "#ffffff", "level": "normal" },
    { "name": "dark-surface-overlay", "fg": "#fafafa", "bg": "rgba(255, 255, 255, 0.08)", "backdrop": "#09090b", "level": "normal" },
    { "name": "card-border", "fg": "#71717a", "bg": "#ffffff", "level": "ui" }
  ]
}
```

- `level`: `"normal"` (`>= 4.5:1`), `"large"` (`>= 3.0:1`), or `"ui"` (`>= 3.0:1`). If omitted, derived from `fontSizePx` and `bold`.
- `backdrop` (optional, default `#ffffff`): opaque surface color beneath a semi-transparent `bg`.

## 5. Exit Codes (Uniform Across All Scripts)

- `0`: Audit/gate passed with zero hard blockers (warnings may still be reported in JSON).
- `2`: Deterministic gate blocked (`passed: false`, P0/P1 blockers, missing/unverified quotes, ghost tokens, hash tamper drift, or unwaived checklist failures).
- `1`: Usage error, missing file, invalid slug/schema, or malformed JSON/JSONL (JSON error written to stderr; JSON/JSONL parse errors include exact `file:line`).
