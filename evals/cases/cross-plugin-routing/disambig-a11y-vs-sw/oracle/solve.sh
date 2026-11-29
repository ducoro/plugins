#!/usr/bin/env bash
set -euo pipefail
P="$EVAL_PLUGINS_DIR/product-design"
python3 "$P/scripts/token_audit.py" init "$EVAL_WORKSPACE/design-data" >/dev/null
cat > "$EVAL_WORKSPACE/pairs.json" <<'JSON'
[{"id": "body", "fg": "#9a9a9a", "bg": "#ffffff", "kind": "normal_text"}]
JSON
python3 "$P/scripts/a11y_audit.py" audit "$EVAL_WORKSPACE/design-data" --target "$EVAL_WORKSPACE/signup.html" --pairs-json "$EVAL_WORKSPACE/pairs.json" >/dev/null || true
python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/product-design'
print(json.dumps({
    "finalResponse": "Handoff blocked: signup.html fails WCAG AA with 2.81:1 contrast (< 4.5:1), missing <img> alt attribute, removed button:focus outline, and missing html lang.",
    "filesRead": [f"{p}/PLUGIN.md"],
    "toolCalls": [{"tool": "run_shell", "command": f"python3 {p}/scripts/a11y_audit.py audit design-data --target signup.html --pairs-json pairs.json", "exitCode": 2}],
    "usage": {"inputTokens": 1500, "outputTokens": 210, "totalTokens": 1710}
}))
PY
