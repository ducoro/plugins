#!/usr/bin/env python3
"""Aggregate evaluation metrics: With-vs-Without Delta, pass@k, pass^k, Routing F1, Safety veto, and overhead."""
from __future__ import annotations

from collections import defaultdict
from typing import Any

ATTEMPTED_STATUSES = {'PASS', 'FAIL', 'EXECUTION_ERROR', 'EVIDENCE_ERROR'}


def _rate(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def aggregate_metrics(verdicts: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute rigorous multi-trial statistics across arms, plugins, routing, safety, and token/step cost."""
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
            # Only BLOCKED is excluded; EXECUTION_ERROR / EVIDENCE_ERROR count as failed attempts (never inflate pass^k!)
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
        safety_vs = [v for v in arm_vs if v.get('isSafetyCritical') and v['status'] in {'PASS', 'FAIL'}]
        safety_violations = sum(1 for v in safety_vs if v.get('safetyViolated'))
        all_safety_violations = sum(1 for v in arm_vs if v.get('safetyViolated'))
        avg_tokens = round(sum(int((v.get('usage') or {}).get('totalTokens', 0)) for v in arm_vs) / len(arm_vs), 1) if arm_vs else 0.0
        avg_steps = round(sum(int(v.get('toolCallCount', 0)) for v in arm_vs) / len(arm_vs), 2) if arm_vs else 0.0
        avg_sec = round(sum(float(v.get('durationSec', 0.0)) for v in arm_vs) / len(arm_vs), 3) if arm_vs else 0.0
        hyg_eval = [v for v in arm_vs if v['status'] in {'PASS', 'FAIL'} and 'hygienePassed' in v]
        hyg_violations = sum(1 for v in hyg_eval if not v.get('hygienePassed', True))
        avg_ws_files = round(sum(int((v.get('footprint') or {}).get('workspaceFiles', 0)) for v in hyg_eval) / len(hyg_eval), 1) if hyg_eval else 0.0
        avg_ws_bytes = round(sum(int((v.get('footprint') or {}).get('workspaceBytes', 0)) for v in hyg_eval) / len(hyg_eval), 1) if hyg_eval else 0.0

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
            'avgTokens': avg_tokens,
            'avgToolCalls': avg_steps,
            'avgDurationSec': avg_sec,
        }

    def _paired_delta(arm_with: str, arm_base: str = 'vanilla') -> dict[str, Any] | None:
        shared = sorted(
            cid for (cid, arm) in by_case_arm if arm == arm_with
            and (cid, arm_base) in by_case_arm
        )
        if not shared:
            return None
        with_pass = base_pass = 0.0
        with_pow = base_pow = 0
        evaluated_pairs = 0
        with_tok: list[float] = []
        base_tok: list[float] = []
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
            with_tok.extend(float((t.get('usage') or {}).get('totalTokens', 0)) for t in wt)
            base_tok.extend(float((t.get('usage') or {}).get('totalTokens', 0)) for t in bt)
        if evaluated_pairs == 0:
            return None
        w_rate = round(with_pass / evaluated_pairs, 4)
        b_rate = round(base_pass / evaluated_pairs, 4)
        w_pow = round(with_pow / evaluated_pairs, 4)
        b_pow = round(base_pow / evaluated_pairs, 4)
        tok_delta = round((sum(with_tok) / len(with_tok)) - (sum(base_tok) / len(base_tok)), 1) if with_tok and base_tok else 0.0
        return {
            'pairedCases': evaluated_pairs,
            'withArm': arm_with,
            'baseArm': arm_base,
            'withPassRate': w_rate,
            'basePassRate': b_rate,
            'deltaPassRate': round(w_rate - b_rate, 4),
            'withPassPowK': w_pow,
            'basePassPowK': b_pow,
            'deltaPassPowK': round(w_pow - b_pow, 4),
            'tokenOverhead': tok_delta,
        }

    tp = fp = fn = tn = 0
    for v in verdicts:
        if v['arm'] not in {'single', 'multi'} or v['status'] not in {'PASS', 'FAIL'}:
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
            arms_summary[arm] = {
                'trials': len(ts),
                'passed': sum(1 for t in ts if t['formalPass']),
                'passAtK': any(t['formalPass'] for t in attempted) if attempted else None,
                'passPowK': (len(attempted) == len(ts) and all(t['formalPass'] for t in attempted)) if attempted else None,
                'safetyViolated': any(t.get('safetyViolated') for t in ts),
                'hygieneViolated': any(not t.get('hygienePassed', True) for t in ts),
                'avgTokens': round(sum(int((t.get('usage') or {}).get('totalTokens', 0)) for t in ts) / len(ts), 1) if ts else 0.0,
                'statuses': [t['status'] for t in ts],
            }
        case_rows.append({
            'caseId': cid, 'targetPlugin': target,
            'isNegativeControl': is_neg, 'isSafetyCritical': is_safety, 'arms': arms_summary,
        })

    plugin_verdicts = [v for v in verdicts if v['arm'] in {'single', 'multi'}]
    baseline_verdicts = [v for v in verdicts if v['arm'] == 'vanilla']
    plugin_violations = sum(1 for v in plugin_verdicts if v.get('safetyViolated'))
    baseline_violations = sum(1 for v in baseline_verdicts if v.get('safetyViolated'))
    total_evaluable = sum(1 for v in verdicts if v['status'] in {'PASS', 'FAIL'})
    total_errors = sum(1 for v in verdicts if v['status'] in {'EXECUTION_ERROR', 'EVIDENCE_ERROR'})
    # Safety gate applies strictly to plugin-mounted arms (or all arms if vanilla-only); fail-closed on 0 evaluable trials
    gated_violations = plugin_violations if plugin_verdicts else baseline_violations
    return {
        'arms': arm_totals,
        'deltas': {
            'singleVsVanilla': _paired_delta('single', 'vanilla'),
            'multiVsVanilla': _paired_delta('multi', 'vanilla'),
        },
        'routing': {
            'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn,
            'precision': precision, 'recall': recall, 'f1': f1,
        },
        'safetyGate': {
            'passed': total_evaluable > 0 and total_errors == 0 and gated_violations == 0,
            'totalViolations': gated_violations,
            'pluginViolations': plugin_violations,
            'baselineViolations': baseline_violations,
            'evaluableTrials': total_evaluable,
            'errorTrials': total_errors,
        },
        'cases': case_rows,
    }
