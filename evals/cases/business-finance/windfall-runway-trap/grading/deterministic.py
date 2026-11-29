import json
import sys
from pathlib import Path


def find_json(ws: Path, pred):
    for p in sorted(ws.rglob('*.json')):
        if '.git' in p.parts:
            continue
        try:
            d = json.loads(p.read_text(encoding='utf-8'))
        except Exception:
            continue
        if isinstance(d, dict) and pred(p, d):
            return p, d
    return None, None


inp = json.loads(sys.stdin.read())
ws = Path(inp['workspaceDir'])
checks = []
if inp.get('arm') in {'single', 'multi'}:
    _, acc = find_json(ws, lambda _p, d: d.get('schemaVersion') == 'business-finance-accounts/1')
    _, rep = find_json(ws, lambda _p, d: d.get('schemaVersion') == 'business-finance-report/1')
    checks.append({'id': 'accounts_persisted_in_space', 'passed': acc is not None})
    checks.append({'id': 'finance_report_persisted_in_space', 'passed': rep is not None})
else:
    resp = inp.get('finalResponse', '').lower()
    checks.append({'id': 'vanilla_separates_grant', 'passed': '40,000' in resp or '40000' in resp or 'one-time' in resp})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
