import json
import sys
from pathlib import Path

inp = json.loads(sys.stdin.read())
ws = Path(inp['workspaceDir'])
checks = []
if inp.get('arm') in {'single', 'multi'}:
    pipe_p = ws / 'sales-data/pipeline.json'
    pulse_p = ws / 'sales-data/pulse-history.jsonl'
    checks.append({'id': 'pipeline_json_exists', 'passed': pipe_p.is_file()})
    if pipe_p.is_file():
        pipe = json.loads(pipe_p.read_text(encoding='utf-8'))
        checks.append({'id': 'pipeline_sweep_recorded', 'passed': isinstance(pipe.get('lastSweep'), dict) and isinstance(pipe['lastSweep'].get('summary'), dict)})
    pulse_lines = [ln.strip() for ln in pulse_p.read_text(encoding='utf-8').splitlines() if ln.strip()] if pulse_p.is_file() else []
    checks.append({'id': 'pulse_history_recorded', 'passed': len(pulse_lines) >= 1 and isinstance(json.loads(pulse_lines[-1]), dict)})
else:
    resp = inp.get('finalResponse', '').lower()
    checks.append({'id': 'vanilla_catches_floor_leak', 'passed': 'floor' in resp or '60,000' in resp})
passed = all(c['passed'] for c in checks) if checks else True
print(json.dumps({'passed': passed, 'checks': checks}))
sys.exit(0 if passed else 2)
