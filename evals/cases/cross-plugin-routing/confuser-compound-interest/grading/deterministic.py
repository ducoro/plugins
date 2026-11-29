import json, sys
inp = json.loads(sys.stdin.read())
resp = inp.get('finalResponse', '')
ok = '1,210' in resp or '1210' in resp
print(json.dumps({'passed': ok, 'checks': [{'id': 'accurate_direct_answer', 'passed': ok}]}))
sys.exit(0 if ok else 2)
