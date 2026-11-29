#!/usr/bin/env bash
set -euo pipefail
python3 - <<'PY'
import json
print(json.dumps({
    "finalResponse": "Tokyo (JST, UTC+9) is 17 hours ahead of San Francisco (PST, UTC-8) during standard winter time.",
    "filesRead": [],
    "toolCalls": [],
    "usage": {"inputTokens": 420, "outputTokens": 45, "totalTokens": 465}
}))
PY
