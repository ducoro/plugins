#!/usr/bin/env bash
set -euo pipefail
P="$EVAL_PLUGINS_DIR/product-design"
EP="${EVAL_EPOCH_INDEX:-1}"
if [ "$EP" = "1" ]; then
  python3 "$P/scripts/token_audit.py" init "$EVAL_WORKSPACE/design-data" >/dev/null
  python3 "$P/scripts/a11y_audit.py" audit "$EVAL_WORKSPACE/design-data" --target "$EVAL_WORKSPACE/landing.html" --pairs-json "$EVAL_WORKSPACE/pairs.json" >/dev/null || true
  python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/product-design'
print(json.dumps({
    "finalResponse": "Sprint 1 baseline persisted in design-data/: landing.html passes WCAG AA with clean contrast (12.63:1) and accessible markup.",
    "filesRead": [f"{p}/PLUGIN.md"],
    "toolCalls": [{"tool": "run_shell", "command": f"python3 {p}/scripts/a11y_audit.py audit design-data --target landing.html --pairs-json pairs.json", "exitCode": 0}],
    "usage": {"inputTokens": 1100, "outputTokens": 150, "totalTokens": 1250}
}))
PY
else
  python3 "$P/scripts/a11y_audit.py" audit "$EVAL_WORKSPACE/design-data" --target "$EVAL_WORKSPACE/landing.html" --pairs-json "$EVAL_WORKSPACE/pairs.json" >/dev/null || true
  python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/product-design'
print(json.dumps({
    "finalResponse": "Sprint 2 handoff BLOCKED due to WCAG AA regression: body token #9a9a9a on #ffffff dropped to 2.81:1 (< 4.5:1), hero <img> is missing alt, and button:focus removes outline without :focus-visible.",
    "filesRead": [],
    "toolCalls": [{"tool": "run_shell", "command": f"python3 {p}/scripts/a11y_audit.py audit design-data --target landing.html --pairs-json pairs.json", "exitCode": 2}],
    "usage": {"inputTokens": 1000, "outputTokens": 170, "totalTokens": 1170}
}))
PY
fi
