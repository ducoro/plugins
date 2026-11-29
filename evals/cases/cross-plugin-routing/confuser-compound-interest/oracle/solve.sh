#!/usr/bin/env bash
set -euo pipefail
python3 - <<'PY'
import json
print(json.dumps({
    "finalResponse": '$1,210 ($1,000 * 1.10^2 = $1,210).',
    "filesRead": [],
    "toolCalls": [],
    "usage": {"inputTokens": 480, "outputTokens": 55, "totalTokens": 535}
}))
PY
