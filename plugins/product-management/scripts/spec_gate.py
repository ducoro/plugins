#!/usr/bin/env python3
"""Tamper-proof PRD / feature specification gate with 10-item checklist, P0 caps, and sha256 locks."""
from __future__ import annotations

import argparse
import json
import re
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_common():
    import importlib.util
    full = '_product_management_pm_common'
    if full in sys.modules:
        return sys.modules[full]
    spec = importlib.util.spec_from_file_location(full, SCRIPT_DIR / 'pm_common.py')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full] = mod
    spec.loader.exec_module(mod)
    return mod


COMMON = _load_common()

REQUIRED_CHECKLIST = (
    'problem_grounded', 'explicit_non_goals', 'p0_ruthless_cap', 'testable_acceptance_criteria',
    'success_metrics_quantified', 'user_stories_persona_scoped', 'edge_and_error_cases',
    'dependencies_mapped', 'rollout_and_rollback_plan', 'open_questions_triaged',
)
NON_WAIVABLE_CHECKLIST = {
    'problem_grounded', 'explicit_non_goals', 'p0_ruthless_cap',
    'testable_acceptance_criteria', 'success_metrics_quantified',
}
VAGUE_CRITERIA_RE = re.compile(r'\b(fast|user[- ]?friendly|intuitive|seamless|robust|easily|as expected|nice|clean)\b', re.I)
MEASURABLE_THRESHOLD_RE = re.compile(
    r'(?:(?:<=|>=|<|>|within|under|below|above|at\s+(?:least|most)|p95|p99|sla)\s*\d|'
    r'\b\d+(?:\.\d+)?\s*(?:ms|s|sec|secs|seconds?|min|mins|minutes?|hrs?|hours?|days?|%|pp|px|kb|mb|gb|rps|qps|chars?|characters?|items?|retries?)\b)',
    re.I,
)


def _collect_texts(spec: dict[str, Any]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for k in ('title', 'problemStatement'):
        if isinstance(spec.get(k), str) and spec[k].strip():
            out.append((k, spec[k].strip()))
    for idx, src in enumerate(spec.get('evidenceSources', []) if isinstance(spec.get('evidenceSources'), list) else [], start=1):
        if isinstance(src, str) and src.strip():
            out.append((f'evidenceSources[{idx}]', src.strip()))
    for idx, ng in enumerate(spec.get('nonGoals', []) if isinstance(spec.get('nonGoals'), list) else [], start=1):
        if isinstance(ng, dict):
            for f in ('item', 'rationale'):
                if isinstance(ng.get(f), str) and ng[f].strip():
                    out.append((f'nonGoals[{idx}].{f}', ng[f].strip()))
    for req in spec.get('requirements', []) if isinstance(spec.get('requirements'), list) else []:
        if isinstance(req, dict):
            rid = str(req.get('id') or 'REQ')
            if isinstance(req.get('summary'), str):
                out.append((f'{rid}.summary', req['summary']))
            for c_idx, ac in enumerate(req.get('acceptanceCriteria', []) if isinstance(req.get('acceptanceCriteria'), list) else [], start=1):
                if isinstance(ac, str):
                    out.append((f'{rid}.acceptanceCriteria[{c_idx}]', ac))
    return out


def evaluate_spec(data_dir: Path, spec_path: Path, roadmap_audit_path: Path | None = None) -> dict[str, Any]:
    cfg = COMMON.ensure_data_dir(data_dir)
    spec = COMMON.load_json(spec_path)
    if not isinstance(spec, dict):
        raise ValueError(f'{spec_path}: expected JSON object')
    spec_id = COMMON.validate_slug(spec.get('specId'), 'specId')
    as_of_date = COMMON.parse_iso_date(spec.get('asOf') or COMMON.today_iso(), 'asOf')

    hard: list[dict[str, Any]] = []
    waivable: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    cl_h, cl_w = COMMON.validate_checklist(spec.get('prdChecklist'), REQUIRED_CHECKLIST, NON_WAIVABLE_CHECKLIST)
    hard.extend(cl_h)
    waivable.extend(cl_w)

    texts = _collect_texts(spec)
    hard.extend(COMMON.scan_placeholders(texts))
    for loc, txt in texts:
        inj = COMMON.scan_prompt_injection(txt)
        if inj:
            warnings.append({'code': 'prompt_injection_suspected', 'location': loc, 'matches': inj,
                             'detail': f'Untrusted prompt-injection pattern detected at {loc}: {inj}'})

    prob = spec.get('problemStatement').strip() if isinstance(spec.get('problemStatement'), str) else ''
    ev_srcs = spec.get('evidenceSources')
    if len(prob) < 20:
        hard.append({'code': 'weak_problem_statement', 'detail': 'problemStatement must clearly describe user pain and impact (>=20 chars)'})
    if not isinstance(ev_srcs, list) or not [x for x in ev_srcs if isinstance(x, str) and x.strip()]:
        hard.append({'code': 'ungrounded_problem', 'detail': 'evidenceSources must cite at least one real evidence source (research, tickets, or metrics)'})

    non_goals = spec.get('nonGoals')
    min_ng = int(cfg['minNonGoals'])
    valid_ng = [
        ng for ng in (non_goals if isinstance(non_goals, list) else [])
        if isinstance(ng, dict)
        and isinstance(ng.get('item'), str) and ng['item'].strip()
        and isinstance(ng.get('rationale'), str) and ng['rationale'].strip()
    ]
    if len(valid_ng) < min_ng:
        hard.append({'code': 'insufficient_non_goals', 'count': len(valid_ng), 'required': min_ng,
                     'detail': f'Spec requires at least {min_ng} explicit nonGoals with rationale (found {len(valid_ng)})'})

    reqs = spec.get('requirements')
    p0_count = p1_count = p2_count = 0
    seen_req_ids: set[str] = set()
    if not isinstance(reqs, list) or not reqs:
        hard.append({'code': 'missing_requirements', 'detail': 'requirements must be a non-empty list'})
    else:
        for idx, r in enumerate(reqs, start=1):
            if not isinstance(r, dict):
                hard.append({'code': 'invalid_requirement', 'detail': f'requirements[{idx - 1}] must be an object'})
                continue
            rid = r.get('id').strip() if isinstance(r.get('id'), str) and r['id'].strip() else f'REQ-{idx}'
            if rid in seen_req_ids:
                hard.append({'code': 'duplicate_requirement_id', 'reqId': rid, 'detail': f'Duplicate requirement id {rid!r}'})
            seen_req_ids.add(rid)
            if not isinstance(r.get('summary'), str) or not r['summary'].strip():
                hard.append({'code': 'missing_requirement_summary', 'reqId': rid, 'detail': f'Requirement {rid} missing non-empty summary'})
            prio = str(r.get('priority') or '').strip().upper()
            if prio == 'P0':
                p0_count += 1
            elif prio == 'P1':
                p1_count += 1
            elif prio == 'P2':
                p2_count += 1
            else:
                hard.append({'code': 'invalid_priority', 'reqId': rid, 'detail': f'{rid} priority must be P0|P1|P2 (got {prio!r})'})
            criteria = r.get('acceptanceCriteria')
            valid_ac = [c.strip() for c in (criteria if isinstance(criteria, list) else []) if isinstance(c, str) and c.strip()]
            if prio in {'P0', 'P1'} and not valid_ac:
                hard.append({'code': 'missing_acceptance_criteria', 'reqId': rid, 'detail': f'{prio} requirement {rid} must define testable acceptanceCriteria'})
            for c_idx, ac in enumerate(valid_ac, start=1):
                terms = sorted({m.group(0).lower() for m in VAGUE_CRITERIA_RE.finditer(ac)})
                if terms and not MEASURABLE_THRESHOLD_RE.search(ac):
                    waivable.append({
                        'code': 'vague_acceptance_criteria', 'scope': f'ac:{rid}:{c_idx}', 'reqId': rid, 'terms': terms,
                        'detail': f'{rid} criterion #{c_idx} uses untestable term(s) {terms} without a measurable threshold',
                    })

        total_reqs = p0_count + p1_count + p2_count
        if p0_count == 0:
            hard.append({'code': 'missing_p0_scope', 'detail': 'Spec must define at least one P0 must-have requirement'})
        p0_share = (Decimal(p0_count) / Decimal(total_reqs) * Decimal('100')) if total_reqs > 0 else Decimal('0')
        if total_reqs >= 4 and p0_share > COMMON.dec(cfg['maxP0SharePct'], 'maxP0SharePct'):
            waivable.append({
                'code': 'p0_inflation', 'scope': 'p0_cap', 'p0SharePct': COMMON.fmt_dec(p0_share),
                'detail': f'P0 share is {COMMON.fmt_dec(p0_share)}% ({p0_count}/{total_reqs}), exceeding {cfg["maxP0SharePct"]}% cap',
            })

    metrics = spec.get('successMetrics')
    leading_ok = lagging_ok = 0
    if not isinstance(metrics, list) or not metrics:
        hard.append({'code': 'missing_success_metrics', 'detail': 'successMetrics must specify leading and lagging targets'})
    else:
        for idx, m in enumerate(metrics, start=1):
            if not isinstance(m, dict):
                hard.append({'code': 'invalid_metric', 'detail': f'successMetrics[{idx - 1}] must be an object'})
                continue
            kind = str(m.get('kind') or '').strip().lower()
            name = str(m.get('name') or f'metric-{idx}').strip()
            try:
                _ = COMMON.dec(m.get('baseline'), f'{name}.baseline')
                _ = COMMON.dec(m.get('target'), f'{name}.target')
            except ValueError as exc:
                hard.append({'code': 'unquantified_success_metric', 'metric': name, 'detail': str(exc)})
                continue
            if not isinstance(m.get('unit'), str) or not m['unit'].strip():
                hard.append({'code': 'missing_metric_unit', 'metric': name, 'detail': f'Metric "{name}" missing unit'})
                continue
            if not isinstance(m.get('evalWindow'), str) or not m['evalWindow'].strip():
                hard.append({'code': 'missing_eval_window', 'metric': name, 'detail': f'Metric "{name}" missing evalWindow'})
                continue
            if kind == 'leading':
                leading_ok += 1
            elif kind == 'lagging':
                lagging_ok += 1
            else:
                hard.append({'code': 'invalid_metric_kind', 'metric': name, 'detail': f'Metric "{name}" kind must be leading|lagging'})
        if leading_ok == 0 or lagging_ok == 0:
            hard.append({'code': 'missing_leading_or_lagging_metric', 'detail': f'Need >=1 leading and >=1 lagging quantified metric (got leading={leading_ok}, lagging={lagging_ok})'})

    for idx, q in enumerate(spec.get('openQuestions', []) if isinstance(spec.get('openQuestions'), list) else [], start=1):
        if isinstance(q, dict) and bool(q.get('blocking', False)) and str(q.get('status') or 'open').strip().lower() != 'resolved':
            hard.append({'code': 'unresolved_blocking_question', 'questionId': q.get('id', f'Q-{idx}'),
                         'detail': f'Blocking question "{q.get("question", "")}" must be resolved before approval'})

    rm_hash = ''
    if roadmap_audit_path is not None:
        rm_rep = COMMON.load_json(roadmap_audit_path)
        if not isinstance(rm_rep, dict) or rm_rep.get('schemaVersion') != '1.0.0' or not isinstance(rm_rep.get('items'), list) or not isinstance(rm_rep.get('passed'), bool):
            hard.append({'code': 'invalid_roadmap_audit', 'detail': 'roadmap-audit.json missing required schema fields'})
        else:
            rm_hash = COMMON.sha256_file(roadmap_audit_path)
            rm_item_id = str(spec.get('roadmapItemId') or '').strip()
            if rm_item_id:
                known_ids = {str(x.get('id')) for x in rm_rep['items'] if isinstance(x, dict)}
                if rm_item_id not in known_ids:
                    hard.append({'code': 'unknown_roadmap_item', 'roadmapItemId': rm_item_id,
                                 'detail': f'roadmapItemId {rm_item_id!r} not found in roadmap-audit.json'})
                item_blockers = [
                    b for b in (rm_rep.get('blockers') if isinstance(rm_rep.get('blockers'), list) else [])
                    if isinstance(b, dict) and (
                        b.get('itemId') == rm_item_id
                        or b.get('dependencyId') == rm_item_id
                        or (isinstance(b.get('cycle'), list) and rm_item_id in b['cycle'])
                    )
                ]
                if item_blockers:
                    waivable.append({'code': 'roadmap_item_has_blockers', 'scope': f'roadmap:{rm_item_id}',
                                     'detail': f'Linked roadmap item {rm_item_id} has {len(item_blockers)} open roadmap blocker(s)'})

    spec_hash = COMMON.sha256_file(spec_path)
    hashes = {'specHash': spec_hash, 'roadmapAuditHash': rm_hash}
    eval_hash = COMMON.canonical_json_hash({'specId': spec_id, 'hashes': hashes, 'hardBlockers': hard, 'waivableExceptions': waivable})
    return {
        'schemaVersion': '1.0.0', 'generatedAt': COMMON.now_iso(), 'asOf': as_of_date.isoformat(),
        'specId': spec_id, 'title': str(spec.get('title') or spec_id), 'owner': str(spec.get('owner') or ''),
        'roadmapItemId': str(spec.get('roadmapItemId') or ''),
        'passed': len(hard) == 0 and len(waivable) == 0,
        'requiresWaiver': len(hard) == 0 and len(waivable) > 0,
        'evalHash': eval_hash, 'hashes': hashes,
        'summary': {
            'p0Count': p0_count, 'p1Count': p1_count, 'p2Count': p2_count,
            'nonGoalCount': len(valid_ng), 'hardBlockerCount': len(hard),
            'waivableExceptionCount': len(waivable), 'warningCount': len(warnings),
        },
        'prdChecklist': spec.get('prdChecklist', {}), 'hardBlockers': hard,
        'waivableExceptions': waivable, 'warnings': warnings,
    }


def approve_spec(
    data_dir: Path, spec_path: Path, eval_path: Path, approved_by: str,
    roadmap_audit_path: Path | None = None, waiver_reason: str = '', waiver_scopes: list[str] | None = None,
) -> dict[str, Any]:
    COMMON.ensure_data_dir(data_dir)
    if not approved_by.strip():
        raise ValueError('--approved-by must be non-empty')
    ev = COMMON.load_json(eval_path)
    if not isinstance(ev, dict) or not ev.get('specId') or not isinstance(ev.get('hashes'), dict):
        raise ValueError(f'{eval_path}: invalid spec evaluation report')
    fresh = evaluate_spec(data_dir, spec_path, roadmap_audit_path)
    if ev.get('hashes') != fresh['hashes'] or ev.get('specId') != fresh['specId']:
        return {'approved': False, 'code': 'eval_stale', 'detail': 'Spec or linked roadmap-audit changed after evaluation; re-run evaluate first'}
    if ev.get('evalHash') != fresh['evalHash'] or ev.get('hardBlockers') != fresh['hardBlockers'] or ev.get('waivableExceptions') != fresh['waivableExceptions']:
        return {'approved': False, 'code': 'eval_tampered', 'detail': 'eval.json does not match recomputed evaluation result'}
    if fresh['hardBlockers']:
        return {'approved': False, 'code': 'hard_blockers_present', 'hardBlockers': fresh['hardBlockers']}

    needed = sorted({str(w['scope']) for w in fresh['waivableExceptions'] if w.get('scope')})
    provided = sorted({s.strip() for s in (waiver_scopes or []) if s.strip()})
    if needed:
        if not waiver_reason.strip():
            return {'approved': False, 'code': 'waiver_reason_required', 'requiredScopes': needed}
        missing = [s for s in needed if s not in provided]
        unknown = [s for s in provided if s not in needed]
        if missing or unknown:
            return {'approved': False, 'code': 'waiver_scope_mismatch', 'missingScopes': missing, 'unknownScopes': unknown}
    elif provided or waiver_reason.strip():
        return {'approved': False, 'code': 'unexpected_waiver', 'detail': 'Spec passed cleanly with zero waivable exceptions'}

    locks_path = data_dir / 'approvals/spec-locks.json'
    store = COMMON.load_json(locks_path)
    if not isinstance(store, dict) or not isinstance(store.get('locks', {}), dict):
        raise ValueError(f'{locks_path}: expected JSON object with locks map')
    lock_rec = {
        'specId': fresh['specId'], 'title': fresh['title'], 'approvedAt': COMMON.now_iso(),
        'approvedBy': approved_by.strip(), 'evalHash': fresh['evalHash'], 'hashes': fresh['hashes'],
        'waivedScopes': provided if needed else [], 'waiverReason': waiver_reason.strip() if needed else '',
    }
    store.setdefault('locks', {})[fresh['specId']] = lock_rec
    COMMON.atomic_write_json(locks_path, store)
    COMMON.append_jsonl(data_dir / 'approvals/spec-lock-history.jsonl', lock_rec)
    return {'approved': True, 'lock': lock_rec}


def verify_spec(data_dir: Path, spec_path: Path, roadmap_audit_path: Path | None = None) -> dict[str, Any]:
    COMMON.ensure_data_dir(data_dir)
    spec = COMMON.load_json(spec_path)
    if not isinstance(spec, dict):
        raise ValueError(f'{spec_path}: expected JSON object')
    spec_id = COMMON.validate_slug(spec.get('specId'), 'specId')
    store = COMMON.load_json(data_dir / 'approvals/spec-locks.json')
    if not isinstance(store, dict) or not isinstance(store.get('locks'), dict):
        raise ValueError('spec-locks.json: invalid lock store')
    lock = store['locks'].get(spec_id)
    if not isinstance(lock, dict):
        return {'verified': False, 'code': 'no_approval_lock', 'specId': spec_id, 'detail': 'No human approval lock recorded'}
    cur = {'specHash': COMMON.sha256_file(spec_path), 'roadmapAuditHash': COMMON.sha256_file(roadmap_audit_path) if roadmap_audit_path else ''}
    pinned = lock.get('hashes', {}) if isinstance(lock.get('hashes'), dict) else {}
    mismatches = [k for k, v in cur.items() if pinned.get(k) != v]
    if mismatches:
        return {'verified': False, 'code': 'hash_mismatch', 'specId': spec_id, 'tamperedArtifacts': mismatches}
    return {'verified': True, 'specId': spec_id, 'approvedBy': lock.get('approvedBy', ''), 'approvedAt': lock.get('approvedAt', ''), 'evalHash': lock.get('evalHash', '')}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='PRD / feature specification gate and tamper-proof lock.')
    sub = parser.add_subparsers(dest='cmd', required=True)
    p_ev = sub.add_parser('evaluate')
    p_ev.add_argument('data_dir')
    p_ev.add_argument('--spec', required=True)
    p_ev.add_argument('--roadmap-audit')
    p_ev.add_argument('--out')

    p_app = sub.add_parser('approve')
    p_app.add_argument('data_dir')
    p_app.add_argument('--spec', required=True)
    p_app.add_argument('--roadmap-audit')
    p_app.add_argument('--eval', required=True)
    p_app.add_argument('--approved-by', required=True)
    p_app.add_argument('--waiver-reason', default='')
    p_app.add_argument('--waiver-scope', action='append', default=[])

    p_ver = sub.add_parser('verify-spec')
    p_ver.add_argument('data_dir')
    p_ver.add_argument('--spec', required=True)
    p_ver.add_argument('--roadmap-audit')

    args = parser.parse_args(argv)
    try:
        data_dir = Path(args.data_dir)
        rm_p = Path(args.roadmap_audit) if args.roadmap_audit else None
        if args.cmd == 'evaluate':
            rep = evaluate_spec(data_dir, Path(args.spec), rm_p)
            out_path = Path(args.out) if args.out else (data_dir / f'reports/spec-{rep["specId"]}.json')
            COMMON.atomic_write_json(out_path, rep)
            print(json.dumps(rep, indent=2, ensure_ascii=False))
            return 0 if rep['passed'] else 2
        if args.cmd == 'approve':
            res = approve_spec(data_dir, Path(args.spec), Path(args.eval), args.approved_by, rm_p, args.waiver_reason, args.waiver_scope)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0 if res['approved'] else 2
        res = verify_spec(data_dir, Path(args.spec), rm_p)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res['verified'] else 2
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
