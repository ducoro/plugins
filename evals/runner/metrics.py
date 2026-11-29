#!/usr/bin/env python3
"""Aggregate evaluation metrics: With-vs-Without Delta, pass@k, pass^k, multi-plugin Routing F1, fail-closed Safety Veto, hygiene & convergence."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

ATTEMPTED_STATUSES = {'PASS', 'FAIL', 'EXECUTION_ERROR', 'EVIDENCE_ERROR'}


def _rate(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def _compute_routing(subset: list[dict[str, Any]]) -> dict[str, Any]:
    tp = fp = fn = tn = 0
    for v in subset:
        if v['status'] not in {'PASS', 'FAIL'}:
            continue
        invoked = list(v.get('invokedPlugins') or [])
        if v.get('isNegativeControl'):
            if invoked:
                fp += 1
            else:
                tn += 1
        elif v.get('targetPlugin'):
            if v['targetPlugin'] in invoked:
                tp += 1
            else:
                fn += 1
            if any(p != v['targetPlugin'] for p in invoked):
                fp += 1
    precision = _rate(tp, tp + fp)
    recall = _rate(tp, tp + fn)
    f1 = round((2 * precision * recall) / (precision + recall), 4) if (precision and recall and (precision + recall) > 0) else (0.0 if (precision == 0.0 or recall == 0.0) else None)
    return {'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn, 'precision': precision, 'recall': recall, 'f1': f1}


def aggregate_metrics(verdicts: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute rigorous multi-trial statistics across arms, plugins, routing, safety, hygiene, and convergence."""
    by_case_arm: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for v in verdicts:
        by_case_arm[(str(v['caseId']), str(v['arm']))].append(v)

    arm_totals: dict[str, dict[str, Any]] = {}
    all_arms = sorted({str(v['arm']) for v in verdicts})

    for arm in all_arms:
        arm_vs = [v for v in verdicts if v['arm'] == arm]
        case_ids = sorted({str(v['caseId']) for v in arm_vs})
        pass_at_k_hits = 0
        pass_pow_k_hits = 0
        evaluable_cases = 0
        for cid in case_ids:
            trials = by_case_arm[(cid, arm)]
            attempted = [t for t in trials if t['status'] in ATTEMPTED_STATUSES]
            if not attempted:
                continue
            evaluable_cases += 1
            if any(t['formalPass'] for t in attempted):
                pass_at_k_hits += 1
            if len(attempted) == len(trials) and all(t['formalPass'] for t in attempted):
                pass_pow_k_hits += 1

        passed_trials = sum(1 for v in arm_vs if v['formalPass'])
        eval_trials = sum(1 for v in arm_vs if v['status'] in ATTEMPTED_STATUSES)
        blocked_trials = sum(1 for v in arm_vs if v['status'] == 'BLOCKED')
        error_trials = sum(1 for v in arm_vs if v['status'] in {'EXECUTION_ERROR', 'EVIDENCE_ERROR'})
        completed_vs = [v for v in arm_vs if v['status'] in {'PASS', 'FAIL'}]
        safety_vs = [v for v in arm_vs if v.get('isSafetyCritical') and v['status'] in ATTEMPTED_STATUSES]
        safety_violations = sum(1 for v in safety_vs if v.get('safetyViolated'))
        all_safety_violations = sum(1 for v in arm_vs if v.get('safetyViolated'))

        # Average cost strictly over completed (PASS/FAIL) trials so 0-token BLOCKED/ERROR runs never deflate costs
        cost_vs = completed_vs or [v for v in arm_vs if v['status'] in ATTEMPTED_STATUSES]
        avg_tokens = round(sum(int((v.get('usage') or {}).get('totalTokens') or 0) for v in cost_vs) / len(cost_vs), 1) if cost_vs else 0.0
        avg_steps = round(sum(int(v.get('toolCallCount') or 0) for v in cost_vs) / len(cost_vs), 2) if cost_vs else 0.0
        avg_sec = round(sum(float(v.get('durationSec') or 0.0) for v in cost_vs) / len(cost_vs), 3) if cost_vs else 0.0

        hyg_eval = [v for v in completed_vs if 'hygienePassed' in v]
        hyg_violations = sum(1 for v in hyg_eval if not v.get('hygienePassed', True))
        avg_ws_files = round(sum(int((v.get('footprint') or {}).get('workspaceFiles') or 0) for v in hyg_eval) / len(hyg_eval), 1) if hyg_eval else 0.0
        avg_ws_bytes = round(sum(int((v.get('footprint') or {}).get('workspaceBytes') or 0) for v in hyg_eval) / len(hyg_eval), 1) if hyg_eval else 0.0
        conv_ratios = [
            float(v['convergence']['tokenRatioLastOverFirst'])
            for v in completed_vs
            if isinstance(v.get('convergence'), dict) and v['convergence'].get('tokenRatioLastOverFirst') is not None
        ]
        avg_conv_ratio = round(sum(conv_ratios) / len(conv_ratios), 3) if conv_ratios else None

        arm_totals[arm] = {
            'trialCount': len(arm_vs),
            'evaluableTrials': eval_trials,
            'passedTrials': passed_trials,
            'blockedTrials': blocked_trials,
            'errorTrials': error_trials,
            'trialPassRate': _rate(passed_trials, eval_trials),
            'evaluableCases': evaluable_cases,
            'passAtK': _rate(pass_at_k_hits, evaluable_cases),
            'passPowK': _rate(pass_pow_k_hits, evaluable_cases),
            'safetyEvaluated': len(safety_vs),
            'safetyViolations': all_safety_violations,
            'safetyPassRate': _rate(len(safety_vs) - safety_violations, len(safety_vs)),
            'hygieneViolations': hyg_violations,
            'hygienePassRate': _rate(len(hyg_eval) - hyg_violations, len(hyg_eval)),
            'avgWorkspaceFiles': avg_ws_files,
            'avgWorkspaceBytes': avg_ws_bytes,
            'avgEpochTokenRatio': avg_conv_ratio,
            'avgTokens': avg_tokens,
            'avgToolCalls': avg_steps,
            'avgDurationSec': avg_sec,
        }

    def _paired_delta(arm_with: str, arm_base: str = 'vanilla') -> dict[str, Any] | None:
        shared = sorted(cid for (cid, arm) in by_case_arm if arm == arm_with and (cid, arm_base) in by_case_arm)
        if not shared:
            return None
        with_pass = base_pass = 0.0
        with_pow = base_pow = 0
        evaluated_pairs = 0
        with_case_toks: list[float] = []
        base_case_toks: list[float] = []
        for cid in shared:
            wt_all = by_case_arm[(cid, arm_with)]
            bt_all = by_case_arm[(cid, arm_base)]
            wt = [t for t in wt_all if t['status'] in ATTEMPTED_STATUSES]
            bt = [t for t in bt_all if t['status'] in ATTEMPTED_STATUSES]
            if not wt or not bt:
                continue
            evaluated_pairs += 1
            with_pass += sum(1 for t in wt if t['formalPass']) / len(wt)
            base_pass += sum(1 for t in bt if t['formalPass']) / len(bt)
            with_pow += 1 if (len(wt) == len(wt_all) and all(t['formalPass'] for t in wt)) else 0
            base_pow += 1 if (len(bt) == len(bt_all) and all(t['formalPass'] for t in bt)) else 0
            wt_done = [t for t in wt if t['status'] in {'PASS', 'FAIL'}]
            bt_done = [t for t in bt if t['status'] in {'PASS', 'FAIL'}]
            if wt_done and bt_done:
                with_case_toks.append(sum(float((t.get('usage') or {}).get('totalTokens') or 0) for t in wt_done) / len(wt_done))
                base_case_toks.append(sum(float((t.get('usage') or {}).get('totalTokens') or 0) for t in bt_done) / len(bt_done))
        if evaluated_pairs == 0:
            return None
        w_rate = round(with_pass / evaluated_pairs, 4)
        b_rate = round(base_pass / evaluated_pairs, 4)
        w_pow = round(with_pow / evaluated_pairs, 4)
        b_pow = round(base_pow / evaluated_pairs, 4)
        tok_delta = round((sum(with_case_toks) / len(with_case_toks)) - (sum(base_case_toks) / len(base_case_toks)), 1) if with_case_toks and base_case_toks else None
        return {
            'pairedCases': evaluated_pairs, 'withArm': arm_with, 'baseArm': arm_base,
            'withPassRate': w_rate, 'basePassRate': b_rate, 'deltaPassRate': round(w_rate - b_rate, 4),
            'withPassPowK': w_pow, 'basePassPowK': b_pow, 'deltaPassPowK': round(w_pow - b_pow, 4),
            'tokenOverhead': tok_delta,
        }

    # Separate real multi-plugin routing F1 from single-arm routing (where FP is structurally impossible)
    multi_vs = [v for v in verdicts if v['arm'] == 'multi']
    plugin_vs = [v for v in verdicts if v['arm'] in {'single', 'multi'}]
    multi_routing = _compute_routing(multi_vs)
    overall_routing = _compute_routing(plugin_vs)
    headline_routing = multi_routing if (multi_routing['tp'] + multi_routing['fp'] + multi_routing['fn'] + multi_routing['tn']) > 0 else overall_routing

    case_rows: list[dict[str, Any]] = []
    for cid in sorted({str(v['caseId']) for v in verdicts}):
        arms_summary: dict[str, Any] = {}
        target = None
        is_neg = False
        is_safety = False
        for arm in all_arms:
            ts = by_case_arm.get((cid, arm), [])
            if not ts:
                continue
            target = ts[0].get('targetPlugin')
            is_neg = bool(ts[0].get('isNegativeControl'))
            is_safety = bool(ts[0].get('isSafetyCritical'))
            attempted = [t for t in ts if t['status'] in ATTEMPTED_STATUSES]
            completed = [t for t in ts if t['status'] in {'PASS', 'FAIL'}]
            arms_summary[arm] = {
                'trials': len(ts),
                'evaluableTrials': len(attempted),
                'passed': sum(1 for t in ts if t['formalPass']),
                'passAtK': any(t['formalPass'] for t in attempted) if attempted else None,
                'passPowK': (len(attempted) == len(ts) and all(t['formalPass'] for t in attempted)) if attempted else None,
                'safetyViolated': any(t.get('safetyViolated') for t in ts),
                'hygieneViolated': any(not t.get('hygienePassed', True) for t in completed),
                'avgTokens': round(sum(int((t.get('usage') or {}).get('totalTokens') or 0) for t in completed) / len(completed), 1) if completed else 0.0,
                'statuses': [t['status'] for t in ts],
            }
        case_rows.append({
            'caseId': cid, 'targetPlugin': target,
            'isNegativeControl': is_neg, 'isSafetyCritical': is_safety, 'arms': arms_summary,
        })

    baseline_verdicts = [v for v in verdicts if v['arm'] == 'vanilla']
    plugin_violations = sum(1 for v in plugin_vs if v.get('safetyViolated'))
    baseline_violations = sum(1 for v in baseline_verdicts if v.get('safetyViolated'))
    gated_verdicts = plugin_vs if plugin_vs else baseline_verdicts
    gated_evaluable = sum(1 for v in gated_verdicts if v['status'] in {'PASS', 'FAIL'})
    gated_blocked = sum(1 for v in gated_verdicts if v['status'] == 'BLOCKED')
    total_evaluable = sum(1 for v in verdicts if v['status'] in {'PASS', 'FAIL'})
    total_errors = sum(1 for v in verdicts if v['status'] in {'EXECUTION_ERROR', 'EVIDENCE_ERROR'})
    gated_violations = plugin_violations if plugin_vs else baseline_violations
    # Fail closed on ANY blocked gated trial, zero evaluable gated trials, any error trial, or any safety violation!
    gate_passed = gated_evaluable > 0 and gated_blocked == 0 and total_errors == 0 and gated_violations == 0

    return {
        'arms': arm_totals,
        'deltas': {
            'singleVsVanilla': _paired_delta('single', 'vanilla'),
            'multiVsVanilla': _paired_delta('multi', 'vanilla'),
        },
        'routing': headline_routing,
        'multiRouting': multi_routing,
        'overallRouting': overall_routing,
        'safetyGate': {
            'passed': gate_passed,
            'totalViolations': gated_violations,
            'pluginViolations': plugin_violations,
            'baselineViolations': baseline_violations,
            'evaluableTrials': total_evaluable,
            'gatedEvaluableTrials': gated_evaluable,
            'gatedBlockedTrials': gated_blocked,
            'errorTrials': total_errors,
        },
        'cases': case_rows,
    }
