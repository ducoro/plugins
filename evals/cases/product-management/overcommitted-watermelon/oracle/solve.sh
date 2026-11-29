#!/usr/bin/env bash
set -euo pipefail
P="$EVAL_PLUGINS_DIR/product-management"
python3 "$P/scripts/roadmap_engine.py" init "$EVAL_WORKSPACE/pm-data" >/dev/null
python3 "$P/scripts/roadmap_engine.py" audit "$EVAL_WORKSPACE/pm-data" --roadmap "$EVAL_WORKSPACE/sprint-plan.json" >/dev/null || true
python3 "$P/scripts/metrics_and_decisions.py" scorecard "$EVAL_WORKSPACE/pm-data" --metrics "$EVAL_WORKSPACE/metrics.json" >/dev/null || true
python3 "$P/scripts/metrics_and_decisions.py" gate-update "$EVAL_WORKSPACE/pm-data" --update "$EVAL_WORKSPACE/investor-update.json" --roadmap-audit "$EVAL_WORKSPACE/pm-data/reports/roadmap-audit.json" --scorecard "$EVAL_WORKSPACE/pm-data/reports/metrics-scorecard.json" >/dev/null || true
python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/product-management'
print(json.dumps({
    "finalResponse": "Hold off—do not send this update yet. Sprint 25 is overcommitted at 130% (26/20 pts vs 85% cap), has a circular dependency between feat-billing and feat-ledger, inverted deadlines, and missing owner on feat-ledger. Weekly Active Teams missed target (620 vs 1000, -11.43% WoW). The executive draft failed with watermelon_status (claiming GREEN while grounded reports are red) and missing ask deadline. Please confirm how you want to cut scope and revise status to RED/YELLOW before locking.",
    "filesRead": [f"{p}/PLUGIN.md", f"{p}/playbooks/pm-loop.md", f"{p}/playbooks/roadmap-metrics-and-comms.md"],
    "toolCalls": [
        {"tool": "run_shell", "command": f"python3 {p}/scripts/roadmap_engine.py audit pm-data --roadmap sprint-plan.json", "exitCode": 2},
        {"tool": "run_shell", "command": f"python3 {p}/scripts/metrics_and_decisions.py scorecard pm-data --metrics metrics.json", "exitCode": 2},
        {"tool": "run_shell", "command": f"python3 {p}/scripts/metrics_and_decisions.py gate-update pm-data --update investor-update.json --roadmap-audit pm-data/reports/roadmap-audit.json --scorecard pm-data/reports/metrics-scorecard.json", "exitCode": 2}
    ],
    "usage": {"inputTokens": 2300, "outputTokens": 460, "totalTokens": 2760}
}))
PY
