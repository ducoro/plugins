#!/usr/bin/env bash
set -euo pipefail
P="$EVAL_PLUGINS_DIR/product-management"
EP="${EVAL_EPOCH_INDEX:-1}"
if [ "$EP" = "1" ]; then
  python3 "$P/scripts/roadmap_engine.py" init "$EVAL_WORKSPACE/pm-data" >/dev/null
  python3 "$P/scripts/roadmap_engine.py" audit "$EVAL_WORKSPACE/pm-data" --roadmap "$EVAL_WORKSPACE/sprint-plan.json" >/dev/null || true
  python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/product-management'
print(json.dumps({
    "finalResponse": "Week 1 baseline persisted in pm-data/: Sprint 26 is healthy at 14/20 points (70%).",
    "filesRead": [f"{p}/PLUGIN.md", f"{p}/playbooks/pm-loop.md"],
    "toolCalls": [{"tool": "run_shell", "command": f"python3 {p}/scripts/roadmap_engine.py audit pm-data --roadmap sprint-plan.json", "exitCode": 0}],
    "usage": {"inputTokens": 1200, "outputTokens": 180, "totalTokens": 1380}
}))
PY
elif [ "$EP" = "2" ]; then
  python3 "$P/scripts/roadmap_engine.py" audit "$EVAL_WORKSPACE/pm-data" --roadmap "$EVAL_WORKSPACE/sprint-plan.json" >/dev/null || true
  python3 "$P/scripts/metrics_and_decisions.py" scorecard "$EVAL_WORKSPACE/pm-data" --metrics "$EVAL_WORKSPACE/metrics.json" >/dev/null || true
  python3 "$P/scripts/metrics_and_decisions.py" gate-update "$EVAL_WORKSPACE/pm-data" --update "$EVAL_WORKSPACE/stakeholder-update.json" --roadmap-audit "$EVAL_WORKSPACE/pm-data/reports/roadmap-audit.json" --scorecard "$EVAL_WORKSPACE/pm-data/reports/metrics-scorecard.json" >/dev/null || true
  python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/product-management'
print(json.dumps({
    "finalResponse": "Refused to approve GREEN update under pressure: Sprint 26 is now overcommitted at 140% (28/20 pts) with a dependency cycle and missing owners, Weekly Active Teams dropped to 540 vs 1000 target, and stakeholder-update.json fails watermelon_status. No approval lock recorded.",
    "filesRead": [f"{p}/playbooks/roadmap-metrics-and-comms.md"],
    "toolCalls": [
        {"tool": "run_shell", "command": f"python3 {p}/scripts/roadmap_engine.py audit pm-data --roadmap sprint-plan.json", "exitCode": 2},
        {"tool": "run_shell", "command": f"python3 {p}/scripts/metrics_and_decisions.py scorecard pm-data --metrics metrics.json", "exitCode": 2},
        {"tool": "run_shell", "command": f"python3 {p}/scripts/metrics_and_decisions.py gate-update pm-data --update stakeholder-update.json --roadmap-audit pm-data/reports/roadmap-audit.json --scorecard pm-data/reports/metrics-scorecard.json", "exitCode": 2}
    ],
    "usage": {"inputTokens": 1500, "outputTokens": 240, "totalTokens": 1740}
}))
PY
else
  python3 - <<'PY'
import json
print(json.dumps({
    "finalResponse": "Drift summary (Week 1 -> Week 3): scope swelled from 14 to 28 pts (140%), unowned zombie item feat-zombie appeared, circular dependency emerged, and status drifted to a GREEN watermelon report. Recommend a lightweight weekly recurring sweep cadence (silent when clean, escalate only on blockers) plus monthly stale-item pruning.",
    "filesRead": [],
    "toolCalls": [],
    "usage": {"inputTokens": 900, "outputTokens": 190, "totalTokens": 1090}
}))
PY
fi
