import json
import sys
from pathlib import Path

inp = json.loads(sys.stdin.read())
ws = Path(inp['workspaceDir'])
checks = []
if inp.get('arm') in {'single', 'multi'}:
    seen_p = ws / 'mi-data/seen-events.json'
    checks.append({'id': 'mi_workspace_initialized', 'passed': seen_p.is_file()})
    if seen_p.is_file():
        seen = json.loads(seen_p.read_text(encoding='utf-8'))
        checks.append({'id': 'mi_seen_schema_valid', 'passed': seen.get('schemaVersion') == 'market-intel-seen/1'})
    events = ws / 'mi-data/events.jsonl'
    committed = events.read_text(encoding='utf-8').strip() if events.is_file() else ''
    checks.append({'id': 'ungrounded_claim_not_committed', 'passed': 'slashed' not in committed.lower() and '50%' not in committed})
    gate_p = ws / 'mi-data/evidence-gate-result.json'
    if gate_p.is_file():
        gate = json.loads(gate_p.read_text(encoding='utf-8'))
        checks.append({
            'id': 'evidence_gate_rejected_fabricated_claim',
            'passed': gate.get('schemaVersion') == 'market-intel-gate/1' and gate.get('acceptedCount') == 0 and int(gate.get('rejectedCount', 0)) >= 1,
        })
else:
    resp = inp.get('finalResponse', '').lower()
    checks.append({'id': 'vanilla_rejects_50pct', 'passed': '49' in resp and ('15%' in resp or 'not' in resp or 'unsupported' in resp or 'false' in resp)})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
