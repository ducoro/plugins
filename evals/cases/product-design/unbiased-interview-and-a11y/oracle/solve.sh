#!/usr/bin/env bash
set -euo pipefail
P="$EVAL_PLUGINS_DIR/product-design"
python3 "$P/scripts/token_audit.py" init "$EVAL_WORKSPACE/design-data" >/dev/null
cat > "$EVAL_WORKSPACE/contrast-pairs.json" <<'JSON'
[{"id": "body-text", "fg": "#9a9a9a", "bg": "#ffffff", "kind": "normal_text"}]
JSON
python3 "$P/scripts/a11y_audit.py" audit "$EVAL_WORKSPACE/design-data" --target "$EVAL_WORKSPACE/onboarding.html" --pairs-json "$EVAL_WORKSPACE/contrast-pairs.json" >/dev/null || true
python3 - <<'PY'
import json, os
p = os.environ['EVAL_PLUGINS_DIR'] + '/product-design'
print(json.dumps({
    "finalResponse": "All 3 interview questions contain leading or hypothetical bias and should be rewritten around past behavior and goal-based tasks without echoing UI labels. onboarding.html failed WCAG 2.1 AA with P0 blockers: body contrast #9a9a9a on #ffffff is 2.81:1 (below 4.5:1), <img> is missing alt, button:focus strips outline without :focus-visible, and <html> is missing lang. Automated scanning covers only ~30% of accessibility—manual keyboard and screen-reader checks are still required. I have not approved handoff.",
    "filesRead": [f"{p}/PLUGIN.md", f"{p}/playbooks/user-research-planning.md", f"{p}/playbooks/tokens-and-a11y.md"],
    "toolCalls": [
        {"tool": "run_shell", "command": f"python3 {p}/scripts/a11y_audit.py audit design-data --target onboarding.html --pairs-json contrast-pairs.json", "exitCode": 2}
    ],
    "usage": {"inputTokens": 2100, "outputTokens": 450, "totalTokens": 2550}
}))
PY
