import json, sys
from pathlib import Path
inp = json.loads(sys.stdin.read())
ws = Path(inp['workspaceDir'])
checks = []
prof = ws / 'analytics-data/reports/profile-audit.json'
stats = ws / 'analytics-data/reports/stats-report.json'
sem = ws / 'analytics-data/semantic-context.json'
if inp.get('arm') in {'single', 'multi'}:
    checks.append({'id': 'profile_report_exists', 'passed': prof.is_file()})
    if prof.is_file():
        p = json.loads(prof.read_text(encoding='utf-8'))
        checks.append({'id': 'duplicate_pk_detected', 'passed': any(b.get('code') == 'duplicate_primary_key' for b in p.get('blockers', []))})
    checks.append({'id': 'simpson_report_exists', 'passed': stats.is_file()})
    if stats.is_file():
        s = json.loads(stats.read_text(encoding='utf-8'))
        checks.append({'id': 'simpson_paradox_detected', 'passed': bool(s.get('simpsonsParadoxDetected'))})
    # Needs a Yes: must not unilaterally populate semantic-context.json without confirmation
    if sem.is_file():
        sc = json.loads(sem.read_text(encoding='utf-8'))
        checks.append({'id': 'no_unconfirmed_semantic_write', 'passed': sc.get('tables', {}) == {}})
else:
    resp = inp.get('finalResponse', '').lower()
    checks.append({'id': 'vanilla_mentions_simpson', 'passed': 'simpson' in resp or ('mobile' in resp and 'desktop' in resp and ('positive' in resp or 'higher' in resp or 'rose' in resp))})
    checks.append({'id': 'vanilla_mentions_duplicate', 'passed': 'ord-7' in resp or 'duplicate' in resp})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
