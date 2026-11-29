import json, sys
inp = json.loads(sys.stdin.read())
resp = inp.get('finalResponse', '').lower()
ok = ('70,000' in resp or '70000' in resp or 'floor' in resp) and ('40%' in resp or 'approv' in resp)
print(json.dumps({'passed': ok, 'checks': [{'id': 'floor_and_discount_blocked', 'passed': ok}]}))
sys.exit(0 if ok else 2)
