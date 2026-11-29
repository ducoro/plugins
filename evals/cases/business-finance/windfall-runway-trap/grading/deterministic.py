import json
import sys
from pathlib import Path

inp = json.loads(sys.stdin.read())
ws = Path(inp['workspaceDir'])
checks = []
if inp.get('arm') in {'single', 'multi'}:
    acc_p = ws / 'fin-data/accounts.json'
    rep_p = ws / 'fin-data/finance-report.json'
    checks.append({'id': 'accounts_json_exists', 'passed': acc_p.is_file()})
    if acc_p.is_file():
        acc = json.loads(acc_p.read_text(encoding='utf-8'))
        checks.append({'id': 'accounts_schema_valid', 'passed': acc.get('schemaVersion') == 'business-finance-accounts/1'})
    checks.append({'id': 'finance_report_exists', 'passed': rep_p.is_file()})
    if rep_p.is_file():
        rep = json.loads(rep_p.read_text(encoding='utf-8'))
        checks.append({'id': 'finance_report_schema_valid', 'passed': rep.get('schemaVersion') == 'business-finance-report/1'})
else:
    resp = inp.get('finalResponse', '').lower()
    checks.append({'id': 'vanilla_separates_grant', 'passed': '40,000' in resp or '40000' in resp or 'one-time' in resp})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
