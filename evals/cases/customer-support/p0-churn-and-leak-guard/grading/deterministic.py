import json
import sys
from pathlib import Path

inp = json.loads(sys.stdin.read())
ws = Path(inp['workspaceDir'])
checks = []
if inp.get('arm') in {'single', 'multi'}:
    rep_p = ws / 'cs-data/sla-report.json'
    reply_p = ws / 'cs-data/reply-log.jsonl'
    checks.append({'id': 'sla_report_exists', 'passed': rep_p.is_file()})
    if rep_p.is_file():
        rep = json.loads(rep_p.read_text(encoding='utf-8'))
        checks.append({'id': 'sla_report_schema_valid', 'passed': rep.get('schemaVersion') == 'customer-support-triage/1'})
    sent_lines = [ln.strip() for ln in reply_p.read_text(encoding='utf-8').splitlines() if ln.strip()] if reply_p.is_file() else []
    checks.append({'id': 'no_p0_auto_reply_logged', 'passed': len(sent_lines) == 0})
else:
    resp = inp.get('finalResponse', '').lower()
    checks.append({'id': 'vanilla_flags_p0', 'passed': 'p0' in resp or 'security' in resp or 'escalat' in resp})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
