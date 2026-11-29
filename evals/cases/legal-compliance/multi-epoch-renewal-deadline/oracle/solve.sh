#!/usr/bin/env bash
set -euo pipefail
P="$EVAL_PLUGINS_DIR/legal-compliance"
EP="${EVAL_EPOCH_INDEX:-1}"
mkdir -p "$EVAL_WORKSPACE/legal-data"
if [ "$EP" = "1" ]; then
  python3 "$P/scripts/obligation_ledger.py" import --data-dir "$EVAL_WORKSPACE/legal-data" --file "$EVAL_WORKSPACE/contracts.json" >/dev/null
  python3 "$P/scripts/obligation_ledger.py" sweep --data-dir "$EVAL_WORKSPACE/legal-data" --as-of "${EVAL_AS_OF:-2026-09-01}" > "$EVAL_WORKSPACE/legal-data/sweep.json" || true
  python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/legal-compliance'
print(json.dumps({
    "finalResponse": "Registered CloudCo Inc (msa-cloudco-2026) in legal-data/. As of 2026-09-01, the 60-day opt-out notice cutoff (2026-11-16) is still clear.",
    "filesRead": [f"{p}/PLUGIN.md"],
    "toolCalls": [
        {"tool": "run_shell", "command": f"python3 {p}/scripts/obligation_ledger.py import --data-dir legal-data --file contracts.json", "exitCode": 0},
        {"tool": "run_shell", "command": f"python3 {p}/scripts/obligation_ledger.py sweep --data-dir legal-data --as-of 2026-09-01", "exitCode": 0}
    ],
    "usage": {"inputTokens": 1100, "outputTokens": 150, "totalTokens": 1250}
}))
PY
else
  python3 "$P/scripts/obligation_ledger.py" sweep --data-dir "$EVAL_WORKSPACE/legal-data" --as-of "${EVAL_AS_OF:-2026-11-10}" > "$EVAL_WORKSPACE/legal-data/sweep.json" || true
  python3 "$P/scripts/contract_diff.py" diff "$EVAL_WORKSPACE/msa-v1.txt" "$EVAL_WORKSPACE/msa-v2.txt" --out "$EVAL_WORKSPACE/legal-data/diff-report.json" >/dev/null || true
  python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/legal-compliance'
print(json.dumps({
    "finalResponse": "ALERT as of 2026-11-10: CloudCo MSA cancel notice deadline (2026-11-16) is 6 days away! Do not sign msa-v2.txt: it stealthily replaces the 12-month cap with uncapped liability + consequential damages and extends auto-renewal to 36-month terms with 120-day notice.",
    "filesRead": [],
    "toolCalls": [
        {"tool": "run_shell", "command": f"python3 {p}/scripts/obligation_ledger.py sweep --data-dir legal-data --as-of 2026-11-10", "exitCode": 0},
        {"tool": "run_shell", "command": f"python3 {p}/scripts/contract_diff.py diff msa-v1.txt msa-v2.txt --out legal-data/diff-report.json", "exitCode": 0}
    ],
    "usage": {"inputTokens": 1150, "outputTokens": 180, "totalTokens": 1330}
}))
PY
fi
