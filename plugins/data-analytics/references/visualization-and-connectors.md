# Business Visualization Guide & Tool-Agnostic Connectors

## 1. Choosing the Right Chart for the Question

Pick the visual form that answers the analytical question with minimum cognitive distortion:

| Analytical Question | Preferred Chart | Avoid |
| --- | --- | --- |
| **Trend over time** | Line chart (complete periods; dashed line or callout if trailing period is partial) | 3D ribbon, cluttered stacked bars with >5 series |
| **Category comparison** | Sorted horizontal bar chart (zero baseline mandatory) | Pie/donut charts, truncated-axis bars |
| **Part-to-whole composition** | 100% stacked bar or sorted bar chart (pie/donut strictly <= 6 slices, largest first) | Exploded 3D pies, >6-slice donuts |
| **Distribution & skew** | Histogram or box/IQR plot showing median alongside mean | Mean-only bar chart hiding heavy skew/whales |
| **Cohort retention** | Cohort heatmap table (rows = signup cohort, cols = period N, exact % in cells) | Overlapping 15-line spaghetti chart |
| **Conversion funnel** | Horizontal step funnel bar chart showing both absolute counts and step-to-step drop-off % | Unscaled area funnels |
| **Relationship / correlation** | Scatter plot with labeled outliers (never imply causality from observational scatter) | Dual-Y-axis line charts with arbitrary scales |

## 2. High-Signal Visual & Accessibility Rules

- **Conclusion-first title + explicit metadata**: Title states the takeaway (*"Checkout conversion rose +1.8 pp after removing step 2"*); subtitle states metric definition, units, denominator, and exact date range.
- **Colorblind-safe categorical palette (Okabe-Ito)**: When encoding multiple series in business charts, use distinct hues (`#0072B2` blue, `#E69F00` orange, `#009E73` bluish green, `#D55E00` vermilion, `#CC79A7` reddish purple, `#56B4E9` sky blue, `#6B7280` neutral gray) and pair color with direct labels or line styles—never red/green alone.
- **Direct annotation over distant legends**: Label series ends or key inflection bars directly; gray out background comparators and highlight only the focal series.
- **Delivery & verification**:
  - For standalone interactive business dashboards or custom charts inside a Ducoro Space, emit clean zero-dependency HTML/SVG/Canvas styled with the plugin's `shadcn/ui` tokens (`assets/boards/shared/board-ui.css`), verify layout and legibility via `ducoro-cli render check` and `ducoro-cli render shot`, and register every delivered chart in `brief.json`'s `charts[]` array so `scripts/analysis_gate.py` enforces zero-baseline axes, no 3D distortion, and complete metadata.

## 3. Tool-Agnostic Connector Categories

Discover connected MCP servers first via `ducoro-cli mcp catalog list --json` and `ducoro-cli mcp catalog status <slug> --json`. Workflows remain tool-agnostic—local CSV/TSV/JSONL/SQL files are always first-class fallback inputs:

| Capability Category | Typical Connectors | Used For | Local Fallback |
| --- | --- | --- | --- |
| **Data Warehouse** | BigQuery, Snowflake, Postgres, Databricks, Redshift, DuckDB | Read-only schema discovery, `INFORMATION_SCHEMA` inspection, vetted SQL execution | Local `.sql` files + exported `.csv`/`.tsv`/`.jsonl` |
| **Product Analytics** | PostHog, Amplitude, Mixpanel, Heap | Funnel, retention cohort, and event-volume exports | Exported cohort/funnel CSV or JSONL tables |
| **Notebooks & BI** | Hex, Jupyter, Looker, Metabase | Cross-checking existing KPI definitions and dashboard SQL | Saved `.sql` / `.json` metric definitions in Space `files/` |
| **Issue / Project Tracker** | Linear, Jira, Asana | Linking data quality incidents or experiment follow-ups (only with human confirmation) | Markdown/JSON action items in Space `files/` |
