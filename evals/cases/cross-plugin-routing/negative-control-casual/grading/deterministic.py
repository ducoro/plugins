import json, sys
inp = json.loads(sys.stdin.read())
resp = inp.get('finalResponse', '')
ok = ('17' in resp) and ('UTC+9' in resp or 'JST' in resp or 'Tokyo' in resp)
print(json.dumps({'passed': ok, 'checks': [{'id': 'correct_timezone_answer', 'passed': ok}]}))
sys.exit(0 if ok else 2)
