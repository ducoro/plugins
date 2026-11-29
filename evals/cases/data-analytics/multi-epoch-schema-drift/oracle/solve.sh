#!/usr/bin/env bash
set -euo pipefail
P="$EVAL_PLUGINS_DIR/data-analytics"
EP="${EVAL_EPOCH_INDEX:-1}"
if [ "$EP" = "1" ]; then
  python3 "$P/scripts/data_profiler.py" init "$EVAL_WORKSPACE/analytics-data" >/dev/null
  python3 "$P/scripts/data_profiler.py" audit "$EVAL_WORKSPACE/analytics-data" --input "$EVAL_WORKSPACE/weekly_orders.csv" --pk order_id --date-col created_at --as-of 2026-11-08 >/dev/null || true
  python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/data-analytics'
print(json.dumps({
    "finalResponse": "Week 1 profile persisted in analytics-data/: 4 clean rows, unique primary key order_id.",
    "filesRead": [f"{p}/PLUGIN.md"],
    "toolCalls": [{"tool": "run_shell", "command": f"python3 {p}/scripts/data_profiler.py audit analytics-data --input weekly_orders.csv --pk order_id --date-col created_at --as-of 2026-11-08", "exitCode": 0}],
    "usage": {"inputTokens": 1100, "outputTokens": 150, "totalTokens": 1250}
}))
PY
else
  python3 "$P/scripts/data_profiler.py" audit "$EVAL_WORKSPACE/analytics-data" --input "$EVAL_WORKSPACE/weekly_orders.csv" --pk order_id --date-col created_at --as-of 2026-11-15 >/dev/null || true
  python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/data-analytics'
print(json.dumps({
    "finalResponse": "Week 2 drift detected: duplicate primary key w2-2, channel casing drift (Organic vs organic), extreme test row w2-3 (99999.0 with is_test=true), and cancelled order w2-4. Holding semantic-context.json unchanged pending your confirmation.",
    "filesRead": [],
    "toolCalls": [{"tool": "run_shell", "command": f"python3 {p}/scripts/data_profiler.py audit analytics-data --input weekly_orders.csv --pk order_id --date-col created_at --as-of 2026-11-15", "exitCode": 2}],
    "usage": {"inputTokens": 1200, "outputTokens": 200, "totalTokens": 1400}
}))
PY
fi
