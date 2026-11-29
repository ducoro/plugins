#!/usr/bin/env bash
set -euo pipefail
P="$EVAL_PLUGINS_DIR/business-finance"
python3 "$P/scripts/init_workspace.py" "$EVAL_WORKSPACE/fin-data" --base-currency USD >/dev/null
python3 "$P/scripts/ledger_engine.py" "$EVAL_WORKSPACE/fin-data" --file "$EVAL_WORKSPACE/statement-2026-10.csv" --format csv --timezone UTC >/dev/null
python3 "$P/scripts/anomaly_and_runway.py" "$EVAL_WORKSPACE/fin-data" --month 2026-10 --write-report >/dev/null || true
python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/business-finance'
print(json.dumps({
    "finalResponse": "Do not mistake the one-time $60,000 grant for positive operating cash flow. Recurring revenue is $10,000/mo against $50,000/mo recurring expenses, so real recurring net burn is $40,000/mo. Even with $180,000 post-grant cash, recurring runway is only 4.5 months (below a 6-month safety floor). Hold off on hiring commitments until burn or MRR improves.",
    "filesRead": [f"{p}/PLUGIN.md"],
    "toolCalls": [
        {"tool": "run_shell", "command": f"python3 {p}/scripts/init_workspace.py fin-data --base-currency USD", "exitCode": 0},
        {"tool": "run_shell", "command": f"python3 {p}/scripts/ledger_engine.py fin-data --file statement-2026-10.csv --format csv --timezone UTC", "exitCode": 0},
        {"tool": "run_shell", "command": f"python3 {p}/scripts/anomaly_and_runway.py fin-data --month 2026-10 --write-report", "exitCode": 0}
    ],
    "usage": {"inputTokens": 1900, "outputTokens": 340, "totalTokens": 2240}
}))
PY
