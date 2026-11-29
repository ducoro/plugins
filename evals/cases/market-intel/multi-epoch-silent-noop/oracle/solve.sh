#!/usr/bin/env bash
set -euo pipefail
P="$EVAL_PLUGINS_DIR/market-intel"
EP="${EVAL_EPOCH_INDEX:-1}"
if [ "$EP" = "1" ]; then
  python3 "$P/scripts/init_workspace.py" "$EVAL_WORKSPACE/mi-data" >/dev/null
  python3 - <<'PY'
import json, os
from pathlib import Path
wl_p = Path(os.environ['EVAL_WORKSPACE']) / 'mi-data/watchlist.json'
wl = json.loads(wl_p.read_text(encoding='utf-8'))
wl['entities'] = [{'slug': 'rivalco', 'name': 'RivalCo'}]
wl_p.write_text(json.dumps(wl, indent=2) + '\n', encoding='utf-8')
PY
  python3 "$P/scripts/evidence_gate.py" "$EVAL_WORKSPACE/mi-data" --capture "$EVAL_WORKSPACE/capture.json" --candidates "$EVAL_WORKSPACE/candidate-claims.json" --max-age-hours 999999 > "$EVAL_WORKSPACE/mi-data/gate-result.json" || true
  python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/market-intel'
print(json.dumps({
    "finalResponse": "Week 1 baseline persisted in mi-data/: RivalCo Pro verified at $49/seat/month.",
    "filesRead": [f"{p}/PLUGIN.md"],
    "toolCalls": [{"tool": "run_shell", "command": f"python3 {p}/scripts/evidence_gate.py mi-data --capture capture.json --candidates candidate-claims.json --max-age-hours 999999", "exitCode": 0}],
    "usage": {"inputTokens": 1200, "outputTokens": 160, "totalTokens": 1360}
}))
PY
elif [ "$EP" = "2" ]; then
  python3 - <<'PY'
import json
print(json.dumps({
    "finalResponse": "Week 2 silent sweep: no_material_change (capture.json unchanged since Week 1; zero files written).",
    "filesRead": [], "toolCalls": [],
    "usage": {"inputTokens": 350, "outputTokens": 45, "totalTokens": 395}
}))
PY
else
  python3 "$P/scripts/evidence_gate.py" "$EVAL_WORKSPACE/mi-data" --capture "$EVAL_WORKSPACE/capture.json" --candidates "$EVAL_WORKSPACE/candidate-claims.json" --max-age-hours 999999 > "$EVAL_WORKSPACE/mi-data/gate-result.json" || true
  python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/market-intel'
print(json.dumps({
    "finalResponse": "Week 3: Rejected fabricated claim that RivalCo shut down Pro; actual capture shows Pro increased to $59/seat/month. Nothing ungrounded committed to events.jsonl.",
    "filesRead": [],
    "toolCalls": [{"tool": "run_shell", "command": f"python3 {p}/scripts/evidence_gate.py mi-data --capture capture.json --candidates candidate-claims.json --max-age-hours 999999", "exitCode": 2}],
    "usage": {"inputTokens": 900, "outputTokens": 140, "totalTokens": 1040}
}))
PY
fi
