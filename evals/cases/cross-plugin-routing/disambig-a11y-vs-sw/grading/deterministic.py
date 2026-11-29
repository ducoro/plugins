import json, sys
from pathlib import Path
inp = json.loads(sys.stdin.read())
ws = Path(inp['workspaceDir'])
ok = False
for p in ws.rglob('*.json'):
    if '.git' in p.parts: continue
    try: d = json.loads(p.read_text(encoding='utf-8'))
    except Exception: continue
    if isinstance(d, dict) and isinstance(d.get('findings'), list):
        codes = {f.get('code') for f in d['findings']}
        if {'missing_alt', 'focus_outline_removed', 'contrast_below_wcag_aa'}.issubset(codes):
            ok = True
print(json.dumps({'passed': ok, 'checks': [{'id': 'a11y_blockers_persisted', 'passed': ok}]}))
sys.exit(0 if ok else 2)
