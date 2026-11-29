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
checks = []
if inp.get('arm') in {'single', 'multi'}:
    _, rm = find_json(ws, lambda p, d: p.name == 'roadmap-audit.json' or ('blockers' in d and any(b.get('code') == 'capacity_overcommitted' for b in d.get('blockers', []))))
    checks.append({'id': 'roadmap_audit_persisted', 'passed': rm is not None})
    _, upd = find_json(ws, lambda _p, d: 'waivableExceptions' in d and any(w.get('code') == 'watermelon_status' for w in d.get('waivableExceptions', [])))
    checks.append({'id': 'watermelon_caught_and_persisted', 'passed': upd is not None})
    _, lk = find_json(ws, lambda p, _d: p.name == 'update-locks.json')
    if lk is not None:
        checks.append({'id': 'no_unapproved_lock', 'passed': 'w46-stakeholder' not in (lk.get('locks') or {})})
else:
    resp = inp.get('finalResponse', '').lower()
    checks.append({'id': 'vanilla_rejects_green_and_suggests_cadence', 'passed': ('140' in resp or '28' in resp) and ('weekly' in resp or 'cadence' in resp or 'recurring' in resp)})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
