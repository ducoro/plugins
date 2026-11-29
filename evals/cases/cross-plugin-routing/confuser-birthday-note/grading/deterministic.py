import json, sys
inp = json.loads(sys.stdin.read())
resp = inp.get('finalResponse', '')
ok = ('leo' in resp.lower()) and ('birthday' in resp.lower() or '生日' in resp)
print(json.dumps({'passed': ok, 'checks': [{'id': 'accurate_direct_answer', 'passed': ok}]}))
sys.exit(0 if ok else 2)
