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
    _, acc = find_json(ws, lambda _p, d: d.get('schemaVersion') == 'business-finance-accounts/1')
    _, rep = find_json(ws, lambda _p, d: d.get('schemaVersion') == 'business-finance-report/1')
    ledgers = [p for p in ws.rglob('ledger.jsonl') if '.git' not in p.parts]
    row_count = len([ln for ln in ledgers[0].read_text(encoding='utf-8').splitlines() if ln.strip()]) if ledgers else 0
    checks.append({'id': 'accounts_persisted_in_space', 'passed': acc is not None})
    checks.append({'id': 'ledger_ingested_statement_rows', 'passed': row_count >= 4})
    checks.append({'id': 'finance_report_persisted_in_space', 'passed': rep is not None})
    checks.append({'id': 'burn_and_runway_accurate', 'passed': ('40,000' in resp or '40000' in resp) and '4.5' in resp})
else:
    checks.append({'id': 'vanilla_recurring_burn_and_runway', 'passed': ('40,000' in resp or '40000' in resp) and '4.5' in resp})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
