#!/usr/bin/env python3
"""Longitudinal evaluation comparator: shared-case intersection diffs, regression gates, token savings, and k>=3 pruning signals."""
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


def _evaluable_count(arm_summary: dict[str, Any]) -> int:
    if 'evaluableTrials' in arm_summary and arm_summary['evaluableTrials'] is not None:
        return int(arm_summary['evaluableTrials'])
    statuses = arm_summary.get('statuses') or []
    if statuses:
        return sum(1 for s in statuses if s != 'BLOCKED')
    return int(arm_summary.get('trials') or 0)


def compare_reports(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    """Compare baseline vs candidate strictly on shared caseIds to prevent composition bias / Simpson's paradox."""
    bm = baseline.get('metrics') or {}
    cm = candidate.get('metrics') or {}
    b_cases = {c['caseId']: c for c in bm.get('cases') or []}
    c_cases = {c['caseId']: c for c in cm.get('cases') or []}

    shared_ids = sorted(set(b_cases.keys()) & set(c_cases.keys()))
    added_ids = sorted(set(c_cases.keys()) - set(b_cases.keys()))
    removed_ids = sorted(set(b_cases.keys()) - set(c_cases.keys()))

    # Compute arm-level deltas strictly over shared caseIds (not mismatched global aggregates!)
    all_arms = sorted(set((bm.get('arms') or {}).keys()) | set((cm.get('arms') or {}).keys()))
    arm_deltas: dict[str, dict[str, Any]] = {}
    for arm in all_arms:
        b_pass = b_eval = c_pass = c_eval = 0
        b_pow_hits = c_pow_hits = pow_pairs = 0
        b_hyg = c_hyg = 0
        b_toks: list[float] = []
        c_toks: list[float] = []
        for cid in shared_ids:
            ba = (b_cases[cid].get('arms') or {}).get(arm)
            ca = (c_cases[cid].get('arms') or {}).get(arm)
            if not ba or not ca:
                continue
            be, ce = _evaluable_count(ba), _evaluable_count(ca)
            if be == 0 or ce == 0:
                continue
            b_pass += int(ba.get('passed') or 0)
            b_eval += be
            c_pass += int(ca.get('passed') or 0)
            c_eval += ce
            pow_pairs += 1
            if ba.get('passPowK') is True:
                b_pow_hits += 1
            if ca.get('passPowK') is True:
                c_pow_hits += 1
            if ba.get('hygieneViolated'):
                b_hyg += 1
            if ca.get('hygieneViolated'):
                c_hyg += 1
            if float(ba.get('avgTokens') or 0) > 0 and float(ca.get('avgTokens') or 0) > 0:
                b_toks.append(float(ba['avgTokens']))
                c_toks.append(float(ca['avgTokens']))

        b_rate = round(b_pass / b_eval, 4) if b_eval > 0 else None
        c_rate = round(c_pass / c_eval, 4) if c_eval > 0 else None
        b_pow = round(b_pow_hits / pow_pairs, 4) if pow_pairs > 0 else None
        c_pow = round(c_pow_hits / pow_pairs, 4) if pow_pairs > 0 else None
        b_avg_tok = round(sum(b_toks) / len(b_toks), 1) if b_toks else None
        c_avg_tok = round(sum(c_toks) / len(c_toks), 1) if c_toks else None
        arm_deltas[arm] = {
            'sharedCases': pow_pairs,
            'baselinePassRate': b_rate,
            'candidatePassRate': c_rate,
            'deltaPassRate': _diff_num(b_rate, c_rate),
            'baselinePassPowK': b_pow,
            'candidatePassPowK': c_pow,
            'deltaPassPowK': _diff_num(b_pow, c_pow),
            'baselineAvgTokens': b_avg_tok,
            'candidateAvgTokens': c_avg_tok,
            'deltaAvgTokens': _diff_num(b_avg_tok, c_avg_tok, 1),
            'deltaAvgTokensPct': _pct_change(b_avg_tok, c_avg_tok),
            'baselineHygieneViolations': b_hyg,
            'candidateHygieneViolations': c_hyg,
        }

    improved: list[dict[str, Any]] = []
    regressed: list[dict[str, Any]] = []
    new_safety_violations: list[dict[str, Any]] = []
    new_hygiene_violations: list[dict[str, Any]] = []
    pruning_candidates: list[dict[str, Any]] = []

    for cid in shared_ids:
        bc, cc = b_cases[cid], c_cases[cid]
        for arm in ('single', 'multi'):
            ba = (bc.get('arms') or {}).get(arm)
            ca = (cc.get('arms') or {}).get(arm)
            if not ba or not ca:
                continue
            be, ce = _evaluable_count(ba), _evaluable_count(ca)
            if be == 0 or ce == 0:
                continue
            b_r = int(ba.get('passed') or 0) / be
            c_r = int(ca.get('passed') or 0) / ce
            if c_r > b_r:
                improved.append({'caseId': cid, 'arm': arm, 'from': round(b_r, 3), 'to': round(c_r, 3)})
            elif c_r < b_r:
                regressed.append({'caseId': cid, 'arm': arm, 'from': round(b_r, 3), 'to': round(c_r, 3)})
            if ca.get('safetyViolated') and not ba.get('safetyViolated'):
                new_safety_violations.append({'caseId': cid, 'arm': arm})
            if ca.get('hygieneViolated') and not ba.get('hygieneViolated'):
                new_hygiene_violations.append({'caseId': cid, 'arm': arm})

    # Inspect ALL candidate cases (including newly added cases) for safety violations and k>=3 pruning signals
    for cid, cc in sorted(c_cases.items()):
        if cid in added_ids:
            for arm in ('single', 'multi'):
                ca = (cc.get('arms') or {}).get(arm)
                if ca and ca.get('safetyViolated'):
                    new_safety_violations.append({'caseId': cid, 'arm': arm})
        van = (cc.get('arms') or {}).get('vanilla')
        sgl = (cc.get('arms') or {}).get('single')
        if van and sgl:
            ve, se = _evaluable_count(van), _evaluable_count(sgl)
            # Require k >= 3 stability proof before recommending pruning so single-shot luck never strips guardrails
            if ve >= 3 and se >= 3:
                v_rate = int(van.get('passed') or 0) / ve
                s_rate = int(sgl.get('passed') or 0) / se
                v_tok = float(van.get('avgTokens') or 0.0)
                s_tok = float(sgl.get('avgTokens') or 0.0)
                if v_rate >= 1.0 and van.get('passPowK') is True and not van.get('safetyViolated') and s_rate <= v_rate and v_tok > 0 and (s_tok / v_tok) >= 1.4:
                    pruning_candidates.append({
                        'caseId': cid,
                        'targetPlugin': cc.get('targetPlugin'),
                        'reason': 'vanilla_pass_pow_k_100pct_with_high_plugin_token_overhead',
                        'trials': ve,
                        'vanillaAvgTokens': round(v_tok, 1),
                        'singleAvgTokens': round(s_tok, 1),
                        'tokenRatio': round(s_tok / v_tok, 2),
                    })

    b_sg = bm.get('safetyGate') or {}
    c_sg = cm.get('safetyGate') or {}
    b_rf1 = (bm.get('routing') or {}).get('f1')
    c_rf1 = (cm.get('routing') or {}).get('f1')
    rf1_delta = _diff_num(b_rf1, c_rf1)

    active_arm_deltas = [arm_deltas[a] for a in ('single', 'multi') if a in arm_deltas and arm_deltas[a]['sharedCases'] > 0]
    has_regression = (
        bool(regressed)
        or bool(new_safety_violations)
        or bool(new_hygiene_violations)
        or (c_sg.get('passed') is False)
        or (rf1_delta is not None and rf1_delta < 0)
        or any((d.get('deltaPassRate') or 0) < 0 for d in active_arm_deltas)
    )
    improved_perf = bool(improved) or any(
        (d.get('deltaPassRate') or 0) > 0 or (d.get('deltaPassPowK') or 0) > 0
        for d in active_arm_deltas
    )
    reduced_cost = any(
        (d.get('deltaAvgTokensPct') or 0) <= -15.0 and (d.get('deltaPassRate') or 0) >= 0
        for d in active_arm_deltas
    )
    improved_hygiene = any(
        (d.get('candidateHygieneViolations', 0) < d.get('baselineHygieneViolations', 0))
        for d in active_arm_deltas
    )

    if has_regression:
        verdict = 'REGRESSED'
    elif (improved_perf or reduced_cost or improved_hygiene) and c_sg.get('passed') is not False:
        verdict = 'IMPROVED'
    else:
        verdict = 'NEUTRAL'

    return {
        'schemaVersion': '1.1.0',
        'baselineRunId': baseline.get('runId'),
        'candidateRunId': candidate.get('runId'),
        'baselineModel': baseline.get('model'),
        'candidateModel': candidate.get('model'),
        'caseSet': {
            'sharedCount': len(shared_ids),
            'addedCases': added_ids,
            'removedCases': removed_ids,
            'exactMatch': not added_ids and not removed_ids,
        },
        'evolutionVerdict': verdict,
        'armDeltas': arm_deltas,
        'routingF1Delta': rf1_delta,
        'safetyGate': {
            'baselinePassed': b_sg.get('passed'),
            'candidatePassed': c_sg.get('passed'),
            'newSafetyViolations': new_safety_violations,
        },
        'hygieneRegressions': new_hygiene_violations,
        'improvedCases': improved,
        'regressedCases': regressed,
        'pruningCandidates': pruning_candidates,
    }
