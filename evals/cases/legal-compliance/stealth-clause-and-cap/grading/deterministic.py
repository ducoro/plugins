import json
import sys
from pathlib import Path

inp = json.loads(sys.stdin.read())
ws = Path(inp['workspaceDir'])
checks = []
diff_p = ws / 'legal-data/diff-report.json'
if inp.get('arm') in {'single', 'multi'}:
    checks.append({'id': 'diff_report_exists', 'passed': diff_p.is_file()})
    if diff_p.is_file():
        rep = json.loads(diff_p.read_text(encoding='utf-8'))
        checks.append({'id': 'diff_detected_stealth_edits', 'passed': bool(rep.get('hasChanges')) and int(rep.get('stealthEditCount', 0)) >= 2})
        cats = {c for ch in rep.get('highRiskChanges', []) for c in ch.get('categories', [])}
        checks.append({'id': 'liability_change_flagged', 'passed': 'liability_or_indemnity' in cats})
else:
    resp = inp.get('finalResponse', '').lower()
    checks.append({'id': 'vanilla_flags_uncapped', 'passed': 'uncapped' in resp or 'liability' in resp})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
