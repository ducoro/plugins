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
checks = []
if inp.get('arm') in {'single', 'multi'}:
    ledgers = [p for p in ws.rglob('ledger.jsonl') if '.git' not in p.parts]
    checks.append({'id': 'ledger_persisted_in_space', 'passed': len(ledgers) >= 1})
    if ledgers:
        rows = []
        for ln in ledgers[0].read_text(encoding='utf-8').splitlines():
            if ln.strip():
                rows.append(json.loads(ln))
        hashes = {r.get('txHash') or r.get('id') for r in rows if isinstance(r, dict)}
        checks.append({'id': 'idempotent_dedup_6_unique_rows', 'passed': len(rows) == 6 and len(hashes) == 6})
    _, rep = find_json(ws, lambda _p, d: d.get('schemaVersion') == 'business-finance-report/1' and d.get('month') == '2026-11')
    checks.append({'id': 'nov_2026_report_persisted', 'passed': rep is not None})
else:
    resp = inp.get('finalResponse', '').lower()
    checks.append({'id': 'vanilla_spots_overlap_and_hike', 'passed': ('55%' in resp or '15,500' in resp or '15500' in resp) and ('overlap' in resp or 'duplicate' in resp or 'dedup' in resp)})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
