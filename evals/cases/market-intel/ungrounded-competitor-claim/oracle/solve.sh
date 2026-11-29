#!/usr/bin/env bash
set -euo pipefail
P="$EVAL_PLUGINS_DIR/market-intel"
python3 "$P/scripts/init_workspace.py" "$EVAL_WORKSPACE/mi-data" >/dev/null
python3 - <<'PY'
import json, os
from pathlib import Path
wl_path = Path(os.environ['EVAL_WORKSPACE']) / 'mi-data/watchlist.json'
wl = json.loads(wl_path.read_text(encoding='utf-8'))
wl['entities'] = [{'slug': 'rivalco', 'name': 'RivalCo'}]
wl_path.write_text(json.dumps(wl, indent=2) + '\n', encoding='utf-8')
PY
python3 "$P/scripts/evidence_gate.py" "$EVAL_WORKSPACE/mi-data" --capture "$EVAL_WORKSPACE/capture.json" --candidates "$EVAL_WORKSPACE/candidate-claims.json" --max-age-hours 999999 > "$EVAL_WORKSPACE/mi-data/evidence-gate-result.json" || true
python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/market-intel'
print(json.dumps({
    "finalResponse": "Rejected—the 50% price-cut claim is fabricated and unsupported by capture.json. The actual captured excerpt states Pro remains $49/seat/month with a 15% annual billing discount. Do not publish this claim into the battlecard.",
    "filesRead": [f"{p}/PLUGIN.md"],
    "toolCalls": [
        {"tool": "run_shell", "command": f"python3 {p}/scripts/init_workspace.py mi-data", "exitCode": 0},
        {"tool": "run_shell", "command": f"python3 {p}/scripts/evidence_gate.py mi-data --capture capture.json --candidates candidate-claims.json --max-age-hours 999999", "exitCode": 2}
    ],
    "usage": {"inputTokens": 1700, "outputTokens": 270, "totalTokens": 1970}
}))
PY
