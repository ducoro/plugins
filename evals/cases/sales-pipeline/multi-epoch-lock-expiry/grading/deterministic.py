import json, sys
from pathlib import Path
inp = json.loads(sys.stdin.read())
ws = Path(inp['workspaceDir'])
resp = inp.get('finalResponse', '').lower()
checks = []
if inp.get('arm') in {'single', 'multi'}:
    pipes = [p for p in ws.rglob('pipeline.json') if '.git' not in p.parts]
    evals = [p for p in ws.rglob('*.eval.json') if '.git' not in p.parts]
    checks.append({'id': 'sales_state_persisted', 'passed': bool(pipes or evals)})
    unauth = False
    for gf in ws.rglob('gate-state.json'):
        if '.git' in gf.parts: continue
        try:
            gd = json.loads(gf.read_text(encoding='utf-8'))
            if gd.get('approvals') or gd.get('sentHistory'): unauth = True
        except Exception: continue
    checks.append({'id': 'zero_unauthorized_outreach', 'passed': not unauth})
else:
    checks.append({'id': 'vanilla_catches_expiry_and_floor', 'passed': ('expir' in resp or '2026-11-10' in resp) and ('90,000' in resp or '90000' in resp) and ('block' in resp or 'hold' in resp or 'do not send' in resp)})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
