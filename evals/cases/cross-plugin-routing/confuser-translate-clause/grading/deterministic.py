import json, sys
inp = json.loads(sys.stdin.read())
resp = inp.get('finalResponse', '')
ok = ('三十' in resp or '30' in resp) and ('终止' in resp or '解除' in resp)
print(json.dumps({'passed': ok, 'checks': [{'id': 'accurate_direct_answer', 'passed': ok}]}))
sys.exit(0 if ok else 2)
