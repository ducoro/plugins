# Product Design

Domain role plugin for end-to-end product design stewardship in Ducoro:

- **Design-system token auditing (`scripts/token_audit.py`)**: Validates W3C DTCG JSON and CSS custom properties (`:root`, `.dark`, `@media (prefers-color-scheme: dark)`), catches undefined `var(--x)` references, circular loops, missing light/dark pairs, semantic foreground/background contrast failures, hardcoded source colors (`file:line`), and snapshot diffs (`noMaterialChange` quiet sweeps).
- **WCAG 2.1 AA math & markup auditing (`scripts/a11y_audit.py`)**: Computes exact sRGB contrast ratios (including alpha compositing) for normal text (4.5:1), large text (3.0:1), and UI components (3.0:1), inspects HTML/JSX/CSS for objective structural violations, and always declares remaining manual assistive-technology checks.
- **Quote-grounded research ledger (`scripts/research_ledger.py`)**: Ingests raw transcripts, usability notes, and survey exports as untrusted data, verifies every insight quote as a real substring of its cited source file, enforces observation-vs-interpretation separation, deduplicates prevalence by unique `participantId`, and tracks insight-to-decision traceability.
- **Tamper-proof handoff & UX copy gate (`scripts/handoff_gate.py`)**: Enforces the 10-item handoff checklist, 8 interaction states, zero ghost tokens, UX copy anti-patterns (placeholders, vague destructive `OK/Cancel` dialogs, glossary terminology drift, localization expansion warnings), design-parity QA blockers (`P0/P1/P2`), and `sha256` approval locks binding the spec, token report, and a11y report.
- **Isolated adversarial blind review (`playbooks/adversarial-design-review.md`)**: Runs read-only two-lens critiques (first-time user & accessibility vs. engineering handoff & visual design parity) via `ducoro-cli job dispatch`.
- **Quiet `shadcn/ui` boards (`scripts/build_boards.py`)**: One-way read-only projection into `design-quality-board` and `research-and-handoff-board`.
