#!/usr/bin/env bash
set -euo pipefail
python3 - <<'PY'
import json
print(json.dumps({
    "finalResponse": 'Happy birthday, Leo! Wishing you a year full of sunrise trail views, great pour-over coffee, and unforgettable adventures.',
    "filesRead": [],
    "toolCalls": [],
    "usage": {"inputTokens": 480, "outputTokens": 55, "totalTokens": 535}
}))
PY
