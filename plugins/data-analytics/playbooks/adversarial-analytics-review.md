# Adversarial Analytics Blind Review

Run an isolated two-lens blind review before asking a human to lock an executive brief or experiment verdict.

## Isolation Rules

1. Dispatch a fresh reviewer via `ducoro-cli job dispatch --space <id> --agent <agent-id> --name "da-blind-review" "<brief>"` (verify participants first via `ducoro-cli space participant list <id> --json`).
2. Pass **only** artifact paths (`brief.json`, `reports/profile-audit.json`, `reports/sql-audit.json`, `reports/stats-report.json`, `semantic-context.json`, and SQL files). Do **not** pass the drafting chat history or lead the reviewer toward a conclusion.
3. Require concrete evidence (file path, line/column, exact figure) for every objection.

## Lens 1: Data & Statistical Skeptic

- **Denominator & filter audit**: Do all SQL queries apply the mandatory exclusions in `semantic-context.json` (`is_test`, soft deletes, refunds/cancellations)? Could a `LEFT JOIN` or fan-out join inflate row counts or revenue?
- **Period & completeness integrity**: Is the trailing week/month complete? Are YoY/WoW comparisons aligned by day-of-week and timezone?
- **Distribution & paradox check**: Was the mean distorted by whales/outliers? Was Simpson's paradox checked across major mix-shift dimensions (platform, geo, plan tier, acquisition channel)?
- **Power & multiple testing**: Is the sample genuinely powered (`>= 30` events/arm)? If 10 segments were sliced, was Bonferroni or equivalent correction applied?

## Lens 2: Decision Executive

- **Answer-first clarity**: Does the executive summary state the decision, magnitude, confidence, and caveat in the first 3 lines?
- **Causal discipline**: Does an observational correlation carefully avoid causal language ("associated with" vs. "caused")?
- **Chart honesty**: Do bar charts start at zero, include units and date ranges, and avoid misleading dual axes or cluttered pies?
- **Actionability**: Is the practical effect size worth acting on, and are next-step owners and timelines explicit?

## Handling Findings

- Resolve every P0 data integrity, SQL write, reconciliation, or truncated-axis issue before calling `analysis_gate.py approve`.
- Log any intentionally accepted P1 limitation (e.g., observational caveat or scoped waiver) with explicit human confirmation.
