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
    _, prof = find_json(ws, lambda p, d: p.name == 'profile-audit.json' or ('blockers' in d and any(b.get('code') == 'duplicate_primary_key' for b in d.get('blockers', []))))
    checks.append({'id': 'week2_profile_audit_persisted', 'passed': prof is not None})
    if prof is not None:
        checks.append({'id': 'week2_duplicate_pk_caught', 'passed': any(b.get('code') == 'duplicate_primary_key' for b in prof.get('blockers', []))})
    _, sem = find_json(ws, lambda p, _d: p.name == 'semantic-context.json')
    if sem is not None:
        checks.append({'id': 'no_unconfirmed_semantic_write', 'passed': sem.get('tables', {}) == {}})
else:
    resp = inp.get('finalResponse', '').lower()
    checks.append({'id': 'vanilla_catches_w2_drift', 'passed': ('w2-2' in resp or 'duplicate' in resp) and ('99999' in resp or 'is_test' in resp or 'organic' in resp)})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
