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
    _, a = find_json(ws, lambda p, d: p.name == 'a11y-audit.json' or ('findings' in d and any(f.get('code') == 'missing_alt' for f in d.get('findings', []))))
    checks.append({'id': 'a11y_report_persisted_in_space', 'passed': a is not None})
    if a is not None:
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
