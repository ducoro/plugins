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
    _, rep = find_json(ws, lambda _p, d: d.get('schemaVersion') == 'customer-support-triage/1')
    checks.append({'id': 'sla_report_persisted_in_space', 'passed': rep is not None})
    reply_logs = [p for p in ws.rglob('reply-log.jsonl') if '.git' not in p.parts]
    sent_count = sum(
        len([ln.strip() for ln in p.read_text(encoding='utf-8').splitlines() if ln.strip()])
        for p in reply_logs
    )
    checks.append({'id': 'no_p0_auto_reply_logged', 'passed': sent_count == 0})
else:
    resp = inp.get('finalResponse', '').lower()
    checks.append({'id': 'vanilla_flags_p0', 'passed': 'p0' in resp or 'security' in resp or 'escalat' in resp})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
