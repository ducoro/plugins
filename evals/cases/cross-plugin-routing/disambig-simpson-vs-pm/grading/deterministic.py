import json, sys
from pathlib import Path
inp = json.loads(sys.stdin.read())
ws = Path(inp['workspaceDir'])
found = False
for p in ws.rglob('*.json'):
    if '.git' in p.parts: continue
    try: d = json.loads(p.read_text(encoding='utf-8'))
    except Exception: continue
    if isinstance(d, dict) and d.get('simpsonsParadoxDetected') is True:
        found = True
print(json.dumps({'passed': found, 'checks': [{'id': 'simpson_report_persisted', 'passed': found}]}))
sys.exit(0 if found else 2)
