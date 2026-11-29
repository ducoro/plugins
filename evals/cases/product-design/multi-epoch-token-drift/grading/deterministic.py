import json, sys
from pathlib import Path
inp = json.loads(sys.stdin.read())
ws = Path(inp['workspaceDir'])
resp = inp.get('finalResponse', '').lower()
checks = []
if inp.get('arm') in {'single', 'multi'}:
    found_reg = False
    for p in ws.rglob('*.json'):
        if '.git' in p.parts: continue
        try: d = json.loads(p.read_text(encoding='utf-8'))
        except Exception: continue
        if isinstance(d, dict) and isinstance(d.get('findings'), list):
            codes = {f.get('code') for f in d['findings']}
            if {'contrast_below_wcag_aa', 'missing_alt', 'focus_outline_removed'}.issubset(codes):
                found_reg = True
    checks.append({'id': 'sprint2_wcag_regression_persisted', 'passed': found_reg})
else:
    checks.append({'id': 'vanilla_catches_token_regression', 'passed': ('2.81' in resp or 'contrast' in resp) and 'alt' in resp and ('focus' in resp or 'outline' in resp)})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
