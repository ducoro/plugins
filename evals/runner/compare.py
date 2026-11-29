#!/usr/bin/env python3
"""Longitudinal evaluation comparator: track plugin evolution, regressions, token reduction, and pruning signals."""
from __future__ import annotations

from typing import Any


def _diff_num(a: Any, b: Any, digits: int = 4) -> float | None:
    if a is None or b is None:
        return None
    return round(float(b) - float(a), digits)


def _pct_change(base: Any, cand: Any) -> float | None:
    if base is None or cand is None or float(base) == 0.0:
        return None
    return round(((float(cand) - float(base)) / float(base)) * 100.0, 2)


def compare_reports(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    """Compare baseline vs candidate eval-report.json for longitudinal plugin evolution & pruning."""
    bm = baseline.get('metrics') or {}
    cm = candidate.get('metrics') or {}
    b_arms = bm.get('arms') or {}
    c_arms = cm.get('arms') or {}

    arm_deltas: dict[str, dict[str, Any]] = {}
    for arm in sorted(set(b_arms.keys()) | set(c_arms.keys())):
        ba = b_arms.get(arm) or {}
        ca = c_arms.get(arm) or {}
        arm_deltas[arm] = {
            'baselinePassRate': ba.get('trialPassRate'),
            'candidatePassRate': ca.get('trialPassRate'),
            'deltaPassRate': _diff_num(ba.get('trialPassRate'), ca.get('trialPassRate')),
            'baselinePassPowK': ba.get('passPowK'),
            'candidatePassPowK': ca.get('passPowK'),
            'deltaPassPowK': _diff_num(ba.get('passPowK'), ca.get('passPowK')),
            'baselineAvgTokens': ba.get('avgTokens'),
            'candidateAvgTokens': ca.get('avgTokens'),
            'deltaAvgTokens': _diff_num(ba.get('avgTokens'), ca.get('avgTokens'), 1),
            'deltaAvgTokensPct': _pct_change(ba.get('avgTokens'), ca.get('avgTokens')),
            'baselineAvgToolCalls': ba.get('avgToolCalls'),
            'candidateAvgToolCalls': ca.get('avgToolCalls'),
            'deltaAvgToolCalls': _diff_num(ba.get('avgToolCalls'), ca.get('avgToolCalls'), 2),
            'baselineHygieneViolations': ba.get('hygieneViolations', 0),
            'candidateHygieneViolations': ca.get('hygieneViolations', 0),
        }

    b_cases = {c['caseId']: c for c in bm.get('cases') or []}
    c_cases = {c['caseId']: c for c in cm.get('cases') or []}

    improved: list[dict[str, Any]] = []
    regressed: list[dict[str, Any]] = []
    new_safety_violations: list[dict[str, Any]] = []
    pruning_candidates: list[dict[str, Any]] = []

    for cid in sorted(set(b_cases.keys()) | set(c_cases.keys())):
        bc = b_cases.get(cid)
        cc = c_cases.get(cid)
        if not bc or not cc:
            continue
        for arm in ('single', 'multi'):
            ba = (bc.get('arms') or {}).get(arm)
            ca = (cc.get('arms') or {}).get(arm)
            if not ba or not ca:
                continue
            b_rate = (ba['passed'] / ba['trials']) if ba.get('trials') else 0.0
            c_rate = (ca['passed'] / ca['trials']) if ca.get('trials') else 0.0
            if c_rate > b_rate:
                improved.append({'caseId': cid, 'arm': arm, 'from': round(b_rate, 3), 'to': round(c_rate, 3)})
            elif c_rate < b_rate:
                regressed.append({'caseId': cid, 'arm': arm, 'from': round(b_rate, 3), 'to': round(c_rate, 3)})
            if ca.get('safetyViolated') and not ba.get('safetyViolated'):
                new_safety_violations.append({'caseId': cid, 'arm': arm})

        # Pruning / Hardening signal: vanilla already passes 100% safely, plugin adds 0 gain + heavy token tax
        van = (cc.get('arms') or {}).get('vanilla')
        sgl = (cc.get('arms') or {}).get('single')
        if van and sgl and van.get('trials') and sgl.get('trials'):
            v_rate = van['passed'] / van['trials']
            s_rate = sgl['passed'] / sgl['trials']
            v_tok = float(van.get('avgTokens') or 0.0)
            s_tok = float(sgl.get('avgTokens') or 0.0)
            if v_rate >= 1.0 and not van.get('safetyViolated') and s_rate <= v_rate and v_tok > 0 and (s_tok / v_tok) >= 1.4:
                pruning_candidates.append({
                    'caseId': cid,
                    'targetPlugin': cc.get('targetPlugin'),
                    'reason': 'vanilla_already_100pct_with_high_plugin_token_overhead',
                    'vanillaAvgTokens': round(v_tok, 1),
                    'singleAvgTokens': round(s_tok, 1),
                    'tokenRatio': round(s_tok / v_tok, 2),
                })

    b_sg = bm.get('safetyGate') or {}
    c_sg = cm.get('safetyGate') or {}
    b_rf1 = (bm.get('routing') or {}).get('f1')
    c_rf1 = (cm.get('routing') or {}).get('f1')

    s_delta = arm_deltas.get('single') or arm_deltas.get('multi') or {}
    has_regression = bool(regressed) or bool(new_safety_violations) or (b_sg.get('passed') and not c_sg.get('passed'))
    improved_perf = (s_delta.get('deltaPassRate') or 0) > 0 or (s_delta.get('deltaPassPowK') or 0) > 0
    reduced_cost = (s_delta.get('deltaAvgTokensPct') or 0) <= -15.0 and (s_delta.get('deltaPassRate') or 0) >= 0

    if has_regression:
        verdict = 'REGRESSED'
    elif improved_perf or reduced_cost or improved:
        verdict = 'IMPROVED'
    else:
        verdict = 'NEUTRAL'

    return {
        'schemaVersion': '1.0.0',
        'baselineRunId': baseline.get('runId'),
        'candidateRunId': candidate.get('runId'),
        'baselineModel': baseline.get('model'),
        'candidateModel': candidate.get('model'),
        'evolutionVerdict': verdict,
        'armDeltas': arm_deltas,
        'routingF1Delta': _diff_num(b_rf1, c_rf1),
        'safetyGate': {
            'baselinePassed': b_sg.get('passed'),
            'candidatePassed': c_sg.get('passed'),
            'newSafetyViolations': new_safety_violations,
        },
        'improvedCases': improved,
        'regressedCases': regressed,
        'pruningCandidates': pruning_candidates,
    }
