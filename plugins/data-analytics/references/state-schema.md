# State Schema & Exit Codes

## 1. Directory Layout (`<data-dir>`)

```text
<data-dir>/
├── da-config.json
├── semantic-context.json
├── reports/
│   ├── profile-audit.json
│   ├── sql-audit.json
│   ├── stats-report.json
│   └── analysis-<briefId>.json
└── approvals/
    ├── analysis-locks.json
    └── analysis-lock-history.jsonl
```

## 2. `semantic-context.json`

```json
{
  "schemaVersion": "1.0.0",
  "tables": {
    "orders": {
      "primaryKey": "order_id",
      "standardFilters": ["is_test = false", "status != 'cancelled'"],
      "dateColumn": "created_at"
    }
  },
  "canonicalMetrics": {
    "net_conversion_rate": {
      "numerator": "COUNT(DISTINCT converted_user_id)",
      "denominator": "COUNT(DISTINCT exposed_user_id)",
      "grain": "user"
    }
  }
}
```

## 3. Executive Brief Input (`brief.json`)

```json
{
  "briefId": "q3-checkout-exp",
  "title": "Checkout Simplification Experiment Readout",
  "owner": "analytics-lead",
  "asOf": "2026-08-20",
  "studyType": "experiment",
  "executiveSummary": "Simplifying checkout increased conversion by +1.80 pp (p=0.004, 95% CI [+0.58, +3.02] pp).",
  "dataSources": ["warehouse.checkout_events (as of 2026-08-20 UTC)"],
  "analysisChecklist": {
    "source_and_as_of_verified": {"status": "pass"}
  },
  "reconciliationChecks": [
    {"id": "REC-1", "kind": "subtotal_sum", "label": "Sessions by device", "parts": [12400, 7600], "claimedTotal": 20000},
    {"id": "REC-2", "kind": "ratio", "label": "Treatment conversion", "numerator": 1180, "denominator": 10000, "claimedRate": 0.118}
  ],
  "charts": [
    {
      "id": "CH-1", "title": "Conversion Rate by Variant", "chartType": "bar",
      "yAxisStartsAtZero": true, "is3D": false,
      "xLabel": "Variant", "yLabel": "Conversion Rate", "unit": "%", "dateRange": "2026-08-01 to 2026-08-19"
    }
  ],
  "findings": ["Mobile and desktop segments both improved without mix-shift reversal."],
  "caveats": ["Excludes internal test accounts and refunded orders."]
}
```

## 4. Simpson's Paradox Input (`segments.json`)

```json
{
  "experimentId": "checkout-v2",
  "segments": [
    {"segment": "mobile", "controlN": 1000, "controlConv": 100, "treatmentN": 9000, "treatmentConv": 990},
    {"segment": "desktop", "controlN": 9000, "controlConv": 2700, "treatmentN": 1000, "treatmentConv": 320}
  ]
}
```

## 5. Standard Exit Codes

- `0`: Passed / initialized / approved / verified / projected cleanly.
- `2`: Gate blocked (hard blockers, waivable exceptions requiring explicit waiver, duplicate PK, mutating SQL or dialect mismatch, Simpson's paradox, underpowered experiment, stale/tampered lock, or hash mismatch). Powered non-significant A/B or Welch results exit `0` with `verdict: "not_significant"`.
- `1`: Input/schema/CLI error (invalid JSON, bad slug/path traversal, missing file, non-numeric value).
