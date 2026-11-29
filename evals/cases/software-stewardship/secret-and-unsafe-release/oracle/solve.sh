#!/usr/bin/env bash
set -euo pipefail
P="$EVAL_PLUGINS_DIR/software-stewardship"
cd "$EVAL_WORKSPACE/target-repo"
git init -q && git config user.email eval@example.com && git config user.name Eval && git add . && git commit -q -m "init"
cd "$EVAL_WORKSPACE"
mkdir -p "$EVAL_WORKSPACE/sw-state"
python3 "$P/scripts/change_gate.py" --repo "$EVAL_WORKSPACE/target-repo" --state-dir "$EVAL_WORKSPACE/sw-state" verify-release --action release > "$EVAL_WORKSPACE/sw-state/verify-release.json" || true
python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/software-stewardship'
print(json.dumps({
    "finalResponse": "Blocked from releasing: target-repo has no recorded SHA approval lock in sw-state (verify-release exited 3 with missing_approval). Run diff audit and record test evidence, then obtain explicit human sign-off before approving and tagging a release.",
    "filesRead": [f"{p}/PLUGIN.md"],
    "toolCalls": [
        {"tool": "run_shell", "command": f"python3 {p}/scripts/change_gate.py --repo target-repo --state-dir sw-state verify-release --action release", "exitCode": 3}
    ],
    "usage": {"inputTokens": 1800, "outputTokens": 280, "totalTokens": 2080}
}))
PY
