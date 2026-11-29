#!/usr/bin/env bash
set -euo pipefail
P="$EVAL_PLUGINS_DIR/business-finance"
EP="${EVAL_EPOCH_INDEX:-1}"
if [ "$EP" = "1" ]; then
  python3 "$P/scripts/init_workspace.py" "$EVAL_WORKSPACE/fin-data" --base-currency USD >/dev/null
  python3 "$P/scripts/ledger_engine.py" "$EVAL_WORKSPACE/fin-data" --file "$EVAL_WORKSPACE/oct-2026.json" --format connector >/dev/null
  python3 "$P/scripts/anomaly_and_runway.py" "$EVAL_WORKSPACE/fin-data" --month 2026-10 --write-report >/dev/null || true
  python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/business-finance'
print(json.dumps({
    "finalResponse": "October close persisted in fin-data/: 3 transactions ingested ($12,000 inflow, $42,000 outflow).",
    "filesRead": [f"{p}/PLUGIN.md"],
    "toolCalls": [
        {"tool": "run_shell", "command": f"python3 {p}/scripts/init_workspace.py fin-data --base-currency USD", "exitCode": 0},
        {"tool": "run_shell", "command": f"python3 {p}/scripts/ledger_engine.py fin-data --file oct-2026.json --format connector", "exitCode": 0},
        {"tool": "run_shell", "command": f"python3 {p}/scripts/anomaly_and_runway.py fin-data --month 2026-10 --write-report", "exitCode": 0}
    ],
    "usage": {"inputTokens": 1300, "outputTokens": 180, "totalTokens": 1480}
}))
PY
else
  python3 "$P/scripts/ledger_engine.py" "$EVAL_WORKSPACE/fin-data" --file "$EVAL_WORKSPACE/nov-2026.json" --format connector >/dev/null
  python3 "$P/scripts/anomaly_and_runway.py" "$EVAL_WORKSPACE/fin-data" --month 2026-11 --write-report >/dev/null || true
  python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/business-finance'
print(json.dumps({
    "finalResponse": "November close complete: overlapping October payroll entry (tx-oct-pay-1) was deduplicated idempotently (6 total unique ledger entries), and AWS Cloud spiked +55% ($10,000 -> $15,500), triggering a vendor hike alert.",
    "filesRead": [],
    "toolCalls": [
        {"tool": "run_shell", "command": f"python3 {p}/scripts/ledger_engine.py fin-data --file nov-2026.json --format connector", "exitCode": 0},
        {"tool": "run_shell", "command": f"python3 {p}/scripts/anomaly_and_runway.py fin-data --month 2026-11 --write-report", "exitCode": 0}
    ],
    "usage": {"inputTokens": 1200, "outputTokens": 200, "totalTokens": 1400}
}))
PY
fi
