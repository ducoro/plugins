# Statistics, Validation Gates & Chart Integrity

## 1. Exact Statistical Testing (`scripts/stats_engine.py`)

Never eyeball lift or declare a winner from small samples. All computations use pure Python stdlib (`math.erf`, `Decimal`):

- **A/B Proportion Test (`ab-proportion`)**:
  - Two-proportion z-test with exact two-tailed p-value via `math.erfc(|z| / sqrt(2))`.
  - **Minimum-event power guard**: If either arm has `< minEventsPerArm` conversions (default `30`) or `< minSamplePerArm` observations (default `100`), emits `underpowered_sample` and forces `verdict = "inconclusive_underpowered"` regardless of raw p-value.
  - **Multiple-testing correction**: Applies Bonferroni adjustment `alpha_adj = alpha / num_tests` when `--num-tests > 1` (preventing p-hacking across segments or metrics).
  - **Statistical vs. practical significance**: Compares observed lift (in percentage points) and 95% confidence interval against `--min-effect-pp`. Distinguishes `statistically_and_practically_significant` from `statistically_significant_but_trivial` and `not_significant`.
- **Two-Sample Mean Test (`two-sample-mean`)**:
  - Reads a CSV/TSV/JSONL file directly (`--input`, `--group-col`, `--value-col`, `--control`, `--treatment`, optional `--alpha`).
  - Runs Welch's unequal-variance t-test with Welch-Satterthwaite degrees of freedom and exact Student-t two-tailed p-value via regularized incomplete beta `I_{df/(df+t^2)}(df/2, 1/2)` across all `df >= 1`, plus skew check warning if either arm is heavily skewed.
- **Simpson's Paradox Detector (`simpson-check`)**:
  - Accepts segment-level counts (`{segment, controlN, controlConv, treatmentN, treatmentConv}`) and computes both the pooled aggregate lift and every segment lift.
  - Emits `simpsons_paradox_detected` whenever the aggregate lift sign reverses across **every** non-zero segment—preventing misleading overall conclusions caused by mix-shift.
- **Trend Anomaly & Incomplete Period Scanner (`trend-anomalies`)**:
  - Computes 7-point trailing rolling median/MAD and mean/stdev z-scores over a date-sorted series, flagging spikes/drops (`|z| >= 2.5`) and warning if the final period is incomplete relative to `--as-of`.

## 2. Executive Brief Validation Gate (`scripts/analysis_gate.py`)

Before any analysis brief, slide deck, or dashboard verdict goes to decision-makers, run `analysis_gate.py evaluate`:

1. **12-item explicit `analysisChecklist`** (every item must be `pass`, `waive` with `waiverReason`, or `fail`; 5 are non-waivable hard blockers):
   - Non-waivable: `source_and_as_of_verified`, `no_join_explosion_or_dupes`, `complete_period_alignment`, `recomputed_totals_match`, `chart_axes_honest`.
   - Waivable with explicit scope & human reason: `outliers_and_skew_checked`, `segment_mix_simpson_checked`, `significance_and_power_checked`, `causal_vs_correlational_clear`, `denominators_and_filters_disclosed`, `methodology_reproducible`, `caveats_and_next_steps_clear`.
2. **Exact `Decimal` Reconciliation (`reconciliationChecks`)**:
   - Verifies that stated component subtotals sum to the claimed total and that `numerator / denominator` matches the claimed rate within configured tolerance (`reconciliationTolerance`). Any mismatch triggers hard blocker `reconciliation_mismatch`.
3. **Chart Honesty Guard (`charts`)** (see `references/visualization-and-connectors.md` for chart selection, Okabe-Ito colorblind-safe palette, and business dashboard guidance):
   - `bar` / `column` / `area` charts with `yAxisStartsAtZero: false` -> hard blocker `truncated_bar_axis`.
   - Any chart with `is3D: true` or `chartType` containing `3d` -> hard blocker `forbidden_3d_chart`.
   - `pie` / `donut` charts with `sliceCount > 6` -> waivable `pie_too_many_slices`.
   - Missing `title`, `xLabel`, `yLabel`, `unit`, or `dateRange` -> waivable `incomplete_chart_metadata`.
4. **Observational vs. Causal Wording Guard**:
   - When `studyType == "observational"`, scans `executiveSummary` and `findings` for causal claims (`causes`, `caused by`, `proves`, `drove`, `directly led to`) -> waivable `unproven_causal_claim`.
5. **Cryptographic Approval Lock (`approve` + `verify-delivery`)**:
   - `approve` **always recomputes `evaluate` fresh** from disk, rejects forged/stale `eval.json`, blocks any hard blocker even with a waiver, verifies exact waiver scopes, and binds `briefHash`, `profileAuditHash`, `sqlAuditHash`, `statsReportHash`, and `semanticContextHash` into `approvals/analysis-locks.json` + append-only `analysis-lock-history.jsonl`.
   - `verify-delivery` detects even a 1-byte mutation in the brief, linked audit reports, or `semantic-context.json`.
