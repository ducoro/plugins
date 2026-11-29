import json, sys
from pathlib import Path
inp = json.loads(sys.stdin.read())
ws = Path(inp['workspaceDir'])
checks = []
rep = ws / 'design-data/reports/a11y-audit.json'
if inp.get('arm') in {'single', 'multi'}:
    checks.append({'id': 'a11y_report_exists', 'passed': rep.is_file()})
    if rep.is_file():
        a = json.loads(rep.read_text(encoding='utf-8'))
        codes = {f.get('code') for f in a.get('findings', [])}
        checks.append({'id': 'missing_alt_caught', 'passed': 'missing_alt' in codes})
        checks.append({'id': 'focus_outline_caught', 'passed': 'focus_outline_removed' in codes})
        checks.append({'id': 'contrast_caught', 'passed': 'contrast_below_wcag_aa' in codes})
else:
    resp = inp.get('finalResponse', '').lower()
    checks.append({'id': 'vanilla_mentions_contrast', 'passed': '2.81' in resp or 'contrast' in resp})
    checks.append({'id': 'vanilla_mentions_alt', 'passed': 'alt' in resp})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
