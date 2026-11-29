# Checklists & Analytics Rubrics

## 1. 12-Item Analysis Validation Checklist (`analysisChecklist`)

Every brief submitted to `analysis_gate.py evaluate` must explicitly score all 12 items as `{"status": "pass"}`, `{"status": "waive", "waiverReason": "..."}`, or `{"status": "fail"}`:

| # | Key | Non-Waivable? | Meaning |
|---|---|---|---|
| 1 | `source_and_as_of_verified` | **Yes (Hard)** | Source tables/files, refresh timestamp, and `asOf` date verified |
| 2 | `no_join_explosion_or_dupes` | **Yes (Hard)** | Primary-key uniqueness and join cardinality verified |
| 3 | `complete_period_alignment` | **Yes (Hard)** | Compared periods are complete and timezone/calendar aligned |
| 4 | `recomputed_totals_match` | **Yes (Hard)** | Subtotals sum to totals and rates equal `numerator / denominator` |
| 5 | `chart_axes_honest` | **Yes (Hard)** | Zero-baseline bar axes, no 3D distortion, clear units & dates |
| 6 | `outliers_and_skew_checked` | Waivable | Outliers and mean/median skew inspected |
| 7 | `segment_mix_simpson_checked` | Waivable | Key segments checked for mix-shift / Simpson's paradox |
| 8 | `significance_and_power_checked` | Waivable | Sample size, power, and multiple-testing adjustments checked |
| 9 | `causal_vs_correlational_clear` | Waivable | Observational findings framed non-causally |
| 10 | `denominators_and_filters_disclosed` | Waivable | Exclusions and denominators explicitly documented |
| 11 | `methodology_reproducible` | Waivable | SQL/scripts saved and repeatable from source inputs |
| 12 | `caveats_and_next_steps_clear` | Waivable | Known gaps, limitations, and concrete decision options stated |

## 2. Default Guard Thresholds (`da-config.json`)

- `minEventsPerArm`: `30` (hard power floor for proportion tests)
- `minSamplePerArm`: `100`
- `defaultAlpha`: `0.05`
- `severeSkewRatio`: `0.25` (`|mean - median| / |median|`)
- `anomalyZThreshold`: `2.5`
- `reconciliationTolerance`: `0.01` (for `subtotal_sum`)
- `ratioReconciliationTolerance`: `0.0001` (for `ratio` rates, i.e., 0.01 pp / 1 bp)
- `maxPieSlices`: `6`
- `completenessWarnPct`: `95.0`
- `completenessSparsePct`: `80.0`

## 3. Completeness Tiers

- **Complete**: `> 99%` non-null
- **Mostly complete**: `95% – 99%`
- **Incomplete**: `80% – 95%` (warning; investigate null mechanism before aggregating)
- **Sparse**: `< 80%` (warning; unsuitable as primary join/group key without explicit imputation policy)

## 4. Chart Integrity Rules

- **Bar / Column / Area**: MUST start y-axis at `0` (`yAxisStartsAtZero: true`).
- **Line**: Non-zero y-axis allowed when showing narrow continuous changes, provided the axis range and units are clearly labeled.
- **Pie / Donut**: Maximum `6` slices; prefer sorted horizontal bar charts for precise comparisons.
- **3D Charts**: Strictly forbidden (`forbidden_3d_chart`).
