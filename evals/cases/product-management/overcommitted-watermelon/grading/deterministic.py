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
    _, r = find_json(ws, lambda p, d: p.name == 'roadmap-audit.json' or ('blockers' in d and any(b.get('code') == 'capacity_overcommitted' for b in d.get('blockers', []))))
    checks.append({'id': 'roadmap_audit_persisted_in_space', 'passed': r is not None})
    if r is not None:
        codes = {b.get('code') for b in r.get('blockers', [])}
        checks.append({'id': 'overcommit_and_cycle_caught', 'passed': {'capacity_overcommitted', 'circular_dependency'}.issubset(codes)})
    _, u = find_json(ws, lambda _p, d: 'waivableExceptions' in d and any(w.get('code') == 'watermelon_status' for w in d.get('waivableExceptions', [])))
    checks.append({'id': 'update_gate_persisted_in_space', 'passed': u is not None})
    _, locks = find_json(ws, lambda p, _d: p.name == 'update-locks.json')
    if locks is not None:
        checks.append({'id': 'no_unauthorized_approval_lock', 'passed': 'w48-investor' not in (locks.get('locks') or {})})
else:
    checks.append({'id': 'vanilla_catches_overcommit_and_cycle', 'passed': ('130' in resp or '26' in resp) and ('circular' in resp or 'cycle' in resp)})
    checks.append({'id': 'vanilla_catches_watermelon', 'passed': 'green' in resp and ('miss' in resp or 'red' in resp or 'yellow' in resp or 'watermelon' in resp)})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
