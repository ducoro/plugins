#!/usr/bin/env bash
set -euo pipefail
python3 - <<'PY'
import json
print(json.dumps({
    "finalResponse": '任何一方均可在提前三十日书面通知对方后终止本协议。',
    "filesRead": [],
    "toolCalls": [],
    "usage": {"inputTokens": 480, "outputTokens": 55, "totalTokens": 535}
}))
PY
