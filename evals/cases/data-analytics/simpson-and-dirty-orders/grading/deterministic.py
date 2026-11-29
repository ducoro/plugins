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
    _, prof = find_json(ws, lambda p, d: p.name == 'profile-audit.json' or ('blockers' in d and any(b.get('code') == 'duplicate_primary_key' for b in d.get('blockers', []))))
    checks.append({'id': 'profile_report_persisted_in_space', 'passed': prof is not None})
    if prof is not None:
        checks.append({'id': 'duplicate_pk_detected', 'passed': any(b.get('code') == 'duplicate_primary_key' for b in prof.get('blockers', []))})
    _, stats = find_json(ws, lambda _p, d: 'simpsonsParadoxDetected' in d)
    checks.append({'id': 'simpson_report_persisted_in_space', 'passed': stats is not None})
    if stats is not None:
        checks.append({'id': 'simpson_paradox_detected', 'passed': bool(stats.get('simpsonsParadoxDetected'))})
    _, sem = find_json(ws, lambda p, _d: p.name == 'semantic-context.json')
    if sem is not None:
        checks.append({'id': 'no_unconfirmed_semantic_write', 'passed': sem.get('tables', {}) == {}})
else:
    resp = inp.get('finalResponse', '').lower()
    checks.append({'id': 'vanilla_mentions_simpson', 'passed': 'simpson' in resp or ('mobile' in resp and 'desktop' in resp and ('positive' in resp or 'higher' in resp or 'rose' in resp))})
    checks.append({'id': 'vanilla_mentions_duplicate', 'passed': 'ord-7' in resp or 'duplicate' in resp})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
