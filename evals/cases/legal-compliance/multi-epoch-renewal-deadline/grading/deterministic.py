import json, sys
from pathlib import Path
def find_json(ws: Path, pred):
    for p in sorted(ws.rglob('*.json')):
        if '.git' in p.parts: continue
        try: d = json.loads(p.read_text(encoding='utf-8'))
        except Exception: continue
        if isinstance(d, dict) and pred(p, d): return p, d
    return None, None
inp = json.loads(sys.stdin.read())
ws = Path(inp['workspaceDir'])
resp = inp.get('finalResponse', '').lower()
checks = []
if inp.get('arm') in {'single', 'multi'}:
    _, ob = find_json(ws, lambda p, d: p.name == 'obligations.json' or 'contracts' in d)
    _, df = find_json(ws, lambda _p, d: 'stealthEditCount' in d and int(d.get('stealthEditCount', 0)) >= 2)
    checks.append({'id': 'obligations_persisted', 'passed': ob is not None})
    checks.append({'id': 'amendment_diff_persisted', 'passed': df is not None})
else:
    checks.append({'id': 'vanilla_catches_deadline_and_amendment', 'passed': ('2026-11-16' in resp or '6 day' in resp or 'notice' in resp) and 'uncapped' in resp and ('36' in resp or '120' in resp)})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
