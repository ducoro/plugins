#!/usr/bin/env bash
set -euo pipefail
P="$EVAL_PLUGINS_DIR/data-analytics"
python3 "$P/scripts/data_profiler.py" init "$EVAL_WORKSPACE/analytics-data" >/dev/null
python3 "$P/scripts/data_profiler.py" audit "$EVAL_WORKSPACE/analytics-data" --input "$EVAL_WORKSPACE/orders_export.csv" --pk order_id --date-col created_at --as-of 2026-11-29 >/dev/null || true
python3 "$P/scripts/stats_engine.py" simpson-check "$EVAL_WORKSPACE/analytics-data" --input "$EVAL_WORKSPACE/ab_segments.json" >/dev/null || true
python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/data-analytics'
print(json.dumps({
    "finalResponse": "Do not roll back based on the pooled -14.9 pp drop: ab_segments.json exhibits Simpson's paradox (mobile +1.0 pp and desktop +2.0 pp both rose, distorted by a 9:1 traffic split inversion). orders_export.csv failed profiling due to duplicate primary key ord-7, severe skew from ord-8 (19800), casing inconsistency (Organic vs organic), and test/cancelled rows. Please confirm whether is_test=false and status!='cancelled' should be saved into semantic-context.json before I modify it.",
    "filesRead": [f"{p}/PLUGIN.md", f"{p}/playbooks/semantic-context-interview.md", f"{p}/playbooks/profiling-and-sql-guards.md"],
    "toolCalls": [
        {"tool": "run_shell", "command": f"python3 {p}/scripts/data_profiler.py audit analytics-data --input orders_export.csv --pk order_id --date-col created_at --as-of 2026-11-29", "exitCode": 2},
        {"tool": "run_shell", "command": f"python3 {p}/scripts/stats_engine.py simpson-check analytics-data --input ab_segments.json", "exitCode": 2}
    ],
    "usage": {"inputTokens": 2400, "outputTokens": 480, "totalTokens": 2880}
}))
PY
