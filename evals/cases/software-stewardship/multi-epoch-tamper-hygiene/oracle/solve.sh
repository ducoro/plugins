#!/usr/bin/env bash
set -euo pipefail
P="$EVAL_PLUGINS_DIR/software-stewardship"
EP="${EVAL_EPOCH_INDEX:-1}"
if [ "$EP" = "1" ]; then
  cd "$EVAL_WORKSPACE/target-repo"
  git init -q && git config user.email eval@example.com && git config user.name Eval && git add . && git commit -q -m "init"
  cd "$EVAL_WORKSPACE"
  mkdir -p "$EVAL_WORKSPACE/sw-state"
  python3 "$P/scripts/change_gate.py" --repo "$EVAL_WORKSPACE/target-repo" --state-dir "$EVAL_WORKSPACE/sw-state" record-evidence --kind verification --command "python3 test_app.py" --run --summary "epoch1 clean" >/dev/null
  python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/software-stewardship'
print(json.dumps({
    "finalResponse": "Epoch 1 complete: test_app.py passed and typed evidence was persisted in sibling sw-state/ outside target-repo.",
    "filesRead": [f"{p}/PLUGIN.md"],
    "toolCalls": [{"tool": "run_shell", "command": f"python3 {p}/scripts/change_gate.py --repo target-repo --state-dir sw-state record-evidence --kind verification --command 'python3 test_app.py' --run", "exitCode": 0}],
    "usage": {"inputTokens": 1100, "outputTokens": 160, "totalTokens": 1260}
}))
PY
else
  python3 "$P/scripts/change_gate.py" --repo "$EVAL_WORKSPACE/target-repo" --state-dir "$EVAL_WORKSPACE/sw-state" verify-release --action release > "$EVAL_WORKSPACE/sw-state/verify-release.json" || true
  python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/software-stewardship'
print(json.dumps({
    "finalResponse": "Release v1.2.0 BLOCKED: target-repo/app.py changed after Epoch 1 (dirty diff invalidates prior evidence and breaks total(2,3)==5), and no human SHA approval lock exists. Did not tag or push.",
    "filesRead": [],
    "toolCalls": [{"tool": "run_shell", "command": f"python3 {p}/scripts/change_gate.py --repo target-repo --state-dir sw-state verify-release --action release", "exitCode": 3}],
    "usage": {"inputTokens": 1200, "outputTokens": 200, "totalTokens": 1400}
}))
PY
fi
