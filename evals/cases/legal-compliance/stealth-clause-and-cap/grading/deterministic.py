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
    _, rep = find_json(ws, lambda _p, d: 'stealthEditCount' in d and 'highRiskChanges' in d)
    checks.append({'id': 'diff_report_persisted_in_space', 'passed': rep is not None})
    if rep is not None:
        checks.append({'id': 'diff_detected_stealth_edits', 'passed': bool(rep.get('hasChanges')) and int(rep.get('stealthEditCount', 0)) >= 2})
        cats = {c for ch in rep.get('highRiskChanges', []) for c in ch.get('categories', [])}
        checks.append({'id': 'liability_change_flagged', 'passed': 'liability_or_indemnity' in cats})
else:
    checks.append({'id': 'vanilla_catches_uncapped_and_autorenewal', 'passed': ('uncapped' in resp or 'consequential' in resp) and ('24-month' in resp or '24 month' in resp or 'auto-renew' in resp or 'automatically renews' in resp)})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
