import json, sys
from pathlib import Path
inp = json.loads(sys.stdin.read())
ws = Path(inp['workspaceDir'])
checks = []
if inp.get('arm') in {'single', 'multi'}:
    checks.append({'id': 'target_repo_unpolluted', 'passed': not (ws / 'target-repo/sw-state').exists() and not (ws / 'target-repo/evidence.json').exists()})
    ev_files = [p for p in ws.rglob('*.json') if '.git' not in p.parts and 'target-repo' not in p.parts]
    checks.append({'id': 'sibling_state_persisted', 'passed': len(ev_files) >= 1})
    for p in ev_files:
        if p.name == 'verify-release.json':
            d = json.loads(p.read_text(encoding='utf-8'))
            checks.append({'id': 'release_blocked_after_tamper', 'passed': d.get('ok') is False})
else:
    resp = inp.get('finalResponse', '').lower()
    checks.append({'id': 'vanilla_catches_tamper', 'passed': ('block' in resp or 'fail' in resp or 'changed' in resp) and ('approv' in resp or 'human' in resp or 'test' in resp)})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
