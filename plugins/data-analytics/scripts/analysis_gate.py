#!/usr/bin/env python3
"""Executive analytics brief validation gate: 12-item checklist, Decimal reconciliation, chart honesty, causal wording, sha256 lock."""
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
    full = '_data_analytics_da_common'
    if full in sys.modules:
        return sys.modules[full]
    spec = importlib.util.spec_from_file_location(full, SCRIPT_DIR / 'da_common.py')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full] = mod
    spec.loader.exec_module(mod)
    return mod


COMMON = _load_common()

REQUIRED_CHECKLIST = (
    'source_and_as_of_verified', 'no_join_explosion_or_dupes', 'complete_period_alignment',
    'recomputed_totals_match', 'chart_axes_honest', 'outliers_and_skew_checked',
    'segment_mix_simpson_checked', 'significance_and_power_checked', 'causal_vs_correlational_clear',
    'denominators_and_filters_disclosed', 'methodology_reproducible', 'caveats_and_next_steps_clear',
)
NON_WAIVABLE_CHECKLIST = {
    'source_and_as_of_verified', 'no_join_explosion_or_dupes', 'complete_period_alignment',
    'recomputed_totals_match', 'chart_axes_honest',
}
VALID_STUDY_TYPES = {'experiment', 'observational', 'descriptive', 'forecast'}
ZERO_BASE_CHART_RE = re.compile(r'(?:bar|column|area|histogram)', re.I)
CAUSAL_RE = re.compile(
    r'\b(causes?|caused\s+by|proves?|proved|directly\s+led\s+to|drove\s+(?:a|an|the|\d|higher|lower|more|less|increased|decreased))\b',
    re.I,
)


def _check_reconciliations(brief: dict[str, Any], sum_tol: Decimal, ratio_tol: Decimal) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    hard: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    checks = brief.get('reconciliationChecks')
    if checks is None:
        return hard, results
    if not isinstance(checks, list):
        hard.append({'code': 'invalid_reconciliation', 'detail': 'reconciliationChecks must be a list'})
        return hard, results
    for idx, c in enumerate(checks, start=1):
        if not isinstance(c, dict):
            hard.append({'code': 'invalid_reconciliation', 'detail': f'reconciliationChecks[{idx - 1}] must be an object'})
            continue
        cid = str(c.get('id') or f'REC-{idx}').strip()
        kind = str(c.get('kind') or '').strip().lower()
        label = str(c.get('label') or cid).strip()
        if kind == 'subtotal_sum':
            parts = c.get('parts')
            if not isinstance(parts, list) or not parts:
                hard.append({'code': 'invalid_reconciliation', 'checkId': cid, 'detail': f'{cid}: parts must be non-empty list'})
                continue
            computed = sum((COMMON.dec(p, f'{cid}.parts') for p in parts), Decimal('0'))
            claimed = COMMON.dec(c.get('claimedTotal'), f'{cid}.claimedTotal')
            diff = abs(computed - claimed)
            ok = diff <= sum_tol
            results.append({'id': cid, 'kind': kind, 'label': label, 'computed': COMMON.fmt_dec(computed, 4), 'claimed': COMMON.fmt_dec(claimed, 4), 'passed': ok})
            if not ok:
                hard.append({'code': 'reconciliation_mismatch', 'checkId': cid, 'computed': COMMON.fmt_dec(computed, 4), 'claimed': COMMON.fmt_dec(claimed, 4),
                             'detail': f'{cid} ({label}): subtotal sum {computed} != claimed total {claimed} (diff {diff})'})
        elif kind == 'ratio':
            num = COMMON.dec(c.get('numerator'), f'{cid}.numerator')
            den = COMMON.dec(c.get('denominator'), f'{cid}.denominator')
            claimed = COMMON.dec(c.get('claimedRate'), f'{cid}.claimedRate')
            if den == 0:
                hard.append({'code': 'reconciliation_zero_denominator', 'checkId': cid, 'detail': f'{cid} ({label}): denominator is zero'})
                continue
            computed = num / den
            diff = abs(computed - claimed)
            ok = diff <= ratio_tol
            results.append({'id': cid, 'kind': kind, 'label': label, 'computed': COMMON.fmt_dec(computed, 6), 'claimed': COMMON.fmt_dec(claimed, 6), 'passed': ok})
            if not ok:
                hard.append({'code': 'reconciliation_mismatch', 'checkId': cid, 'computed': COMMON.fmt_dec(computed, 6), 'claimed': COMMON.fmt_dec(claimed, 6),
                             'detail': f'{cid} ({label}): numerator/denominator {computed:.6f} != claimed rate {claimed} (tol {ratio_tol})'})
        else:
            hard.append({'code': 'invalid_reconciliation_kind', 'checkId': cid, 'detail': f'{cid}: kind must be subtotal_sum|ratio'})
    return hard, results


def _check_charts(brief: dict[str, Any], max_pie: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    hard: list[dict[str, Any]] = []
    waivable: list[dict[str, Any]] = []
    audited: list[dict[str, Any]] = []
    charts = brief.get('charts')
    if charts is None:
        return hard, waivable, audited
    if not isinstance(charts, list):
        hard.append({'code': 'invalid_chart', 'detail': 'charts must be a list'})
        return hard, waivable, audited
    for idx, ch in enumerate(charts, start=1):
        if not isinstance(ch, dict):
            hard.append({'code': 'invalid_chart', 'detail': f'charts[{idx - 1}] must be an object'})
            continue
        cid = str(ch.get('id') or f'CH-{idx}').strip()
        ctype = str(ch.get('chartType') or '').strip().lower()
        is_3d = bool(ch.get('is3D', False)) or '3d' in ctype
        starts_zero = ch.get('yAxisStartsAtZero')
        chart_ok = True
        if is_3d:
            chart_ok = False
            hard.append({'code': 'forbidden_3d_chart', 'chartId': cid, 'detail': f'Chart {cid} uses forbidden 3D distortion'})
        if ZERO_BASE_CHART_RE.search(ctype) and starts_zero is not True:
            chart_ok = False
            hard.append({'code': 'truncated_bar_axis', 'chartId': cid, 'chartType': ctype,
                         'detail': f'Chart {cid} ({ctype}) must explicitly set yAxisStartsAtZero=true'})
        if ctype in {'pie', 'donut'}:
            raw_slices = ch.get('sliceCount')
            if raw_slices is not None:
                if isinstance(raw_slices, bool) or not isinstance(raw_slices, int) or raw_slices < 0:
                    chart_ok = False
                    hard.append({'code': 'invalid_chart', 'chartId': cid, 'detail': f'Chart {cid} sliceCount must be a non-negative integer'})
                elif raw_slices > max_pie:
                    chart_ok = False
                    waivable.append({'code': 'pie_too_many_slices', 'scope': f'chart:{cid}:slices', 'chartId': cid,
                                     'detail': f'Pie/donut chart {cid} has {raw_slices} slices (max {max_pie})'})
        missing_meta = [f for f in ('title', 'xLabel', 'yLabel', 'unit', 'dateRange') if not isinstance(ch.get(f), str) or not ch[f].strip()]
        if missing_meta:
            chart_ok = False
            waivable.append({'code': 'incomplete_chart_metadata', 'scope': f'chart:{cid}:meta', 'chartId': cid, 'missing': missing_meta,
                             'detail': f'Chart {cid} missing metadata fields: {missing_meta}'})
        audited.append({'id': cid, 'title': ch['title'].strip() if isinstance(ch.get('title'), str) and ch['title'].strip() else cid,
                        'chartType': ctype, 'yAxisStartsAtZero': starts_zero, 'passed': chart_ok})
    return hard, waivable, audited


def _summarize_stats_blockers(st: dict[str, Any]) -> str:
    raw = st.get('blockers')
    if not isinstance(raw, list) or not raw:
        return 'failed without blocker details'
    parts = [f"{b.get('code', 'blocked')}: {b.get('detail', '')}".strip(': ') for b in raw if isinstance(b, dict)]
    return '; '.join(parts) or 'failed'


def evaluate_brief(
    data_dir: Path,
    brief_path: Path,
    profile_audit_path: Path | None = None,
    sql_audit_path: Path | None = None,
    stats_report_path: Path | None = None,
) -> dict[str, Any]:
    cfg = COMMON.ensure_data_dir(data_dir)
    brief = COMMON.load_json(brief_path)
    if not isinstance(brief, dict):
        raise ValueError(f'{brief_path}: expected JSON object')
    brief_id = COMMON.validate_slug(brief.get('briefId'), 'briefId')
    study_type = str(brief.get('studyType') or 'descriptive').strip().lower()
    if study_type not in VALID_STUDY_TYPES:
        raise ValueError(f'Invalid studyType {study_type!r}; expected one of {sorted(VALID_STUDY_TYPES)}')
    as_of_date = COMMON.parse_iso_date(brief.get('asOf') or COMMON.today_iso(), 'asOf')

    hard: list[dict[str, Any]] = []
    waivable: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    cl_h, cl_w = COMMON.validate_checklist(brief.get('analysisChecklist'), REQUIRED_CHECKLIST, NON_WAIVABLE_CHECKLIST)
    hard.extend(cl_h)
    waivable.extend(cl_w)

    summary_txt = brief.get('executiveSummary').strip() if isinstance(brief.get('executiveSummary'), str) else ''
    if len(summary_txt) < 20:
        hard.append({'code': 'weak_executive_summary', 'detail': 'executiveSummary must clearly state answer, magnitude, and confidence (>=20 chars)'})
    raw_sources = brief.get('dataSources')
    sources = [s.strip() for s in raw_sources if isinstance(s, str) and s.strip()] if isinstance(raw_sources, list) else []
    if not sources:
        hard.append({'code': 'missing_data_sources', 'detail': 'dataSources must be a non-empty list citing verified source(s) and as-of timestamp'})

    texts: list[tuple[str, str]] = [
        ('title', brief['title'].strip() if isinstance(brief.get('title'), str) else ''),
        ('executiveSummary', summary_txt),
    ]
    for i, f in enumerate(brief.get('findings') if isinstance(brief.get('findings'), list) else [], start=1):
        if isinstance(f, str):
            texts.append((f'findings[{i}]', f))
    for i, cv in enumerate(brief.get('caveats') if isinstance(brief.get('caveats'), list) else [], start=1):
        if isinstance(cv, str):
            texts.append((f'caveats[{i}]', cv))
    hard.extend(COMMON.scan_placeholders(texts))
    for loc, txt in texts:
        inj = COMMON.scan_prompt_injection(txt)
        if inj:
            warnings.append({'code': 'prompt_injection_suspected', 'location': loc, 'matches': inj,
                             'detail': f'Untrusted prompt-injection pattern detected at {loc}: {inj}'})

    if study_type == 'observational':
        for loc, txt in texts:
            if loc.startswith('caveats'):
                continue
            m = CAUSAL_RE.search(txt)
            if m:
                waivable.append({
                    'code': 'unproven_causal_claim', 'scope': f'causal:{loc}', 'location': loc, 'match': m.group(0),
                    'detail': f'Observational study uses causal phrasing {m.group(0)!r} at {loc}; rephrase as association/correlation',
                })

    sum_tol = COMMON.dec(cfg['reconciliationTolerance'], 'reconciliationTolerance')
    ratio_tol = COMMON.dec(cfg['ratioReconciliationTolerance'], 'ratioReconciliationTolerance')
    rec_h, rec_results = _check_reconciliations(brief, sum_tol, ratio_tol)
    hard.extend(rec_h)
    ch_h, ch_w, ch_results = _check_charts(brief, int(cfg['maxPieSlices']))
    hard.extend(ch_h)
    waivable.extend(ch_w)

    prof_hash = sql_hash = stats_hash = ''
    if profile_audit_path is not None:
        prof = COMMON.load_json(profile_audit_path)
        prof_hash = COMMON.sha256_file(profile_audit_path)
        if not isinstance(prof, dict) or prof.get('schemaVersion') != '1.0.0' or not isinstance(prof.get('passed'), bool) or not isinstance(prof.get('columns'), list):
            hard.append({'code': 'invalid_profile_audit', 'detail': 'profile-audit.json invalid or wrong artifact type'})
        elif not prof['passed']:
            hard.append({'code': 'profile_audit_failed', 'detail': f'Linked profile-audit has {len(prof.get("blockers", []))} blocker(s)'})

    if sql_audit_path is not None:
        sq = COMMON.load_json(sql_audit_path)
        sql_hash = COMMON.sha256_file(sql_audit_path)
        if not isinstance(sq, dict) or sq.get('schemaVersion') != '1.0.0' or not isinstance(sq.get('passed'), bool) or not isinstance(sq.get('dialect'), str):
            hard.append({'code': 'invalid_sql_audit', 'detail': 'sql-audit.json invalid or wrong artifact type'})
        elif not sq['passed']:
            hard.append({'code': 'sql_audit_failed', 'detail': f'Linked sql-audit has {len(sq.get("hardBlockers", []))} hard blocker(s)'})

    if stats_report_path is not None:
        st = COMMON.load_json(stats_report_path)
        stats_hash = COMMON.sha256_file(stats_report_path)
        if not isinstance(st, dict) or st.get('schemaVersion') != '1.0.0' or not isinstance(st.get('passed'), bool) or not isinstance(st.get('analysisType'), str):
            hard.append({'code': 'invalid_stats_report', 'detail': 'stats-report.json invalid or wrong artifact type'})
        elif not st['passed']:
            hard.append({'code': 'stats_report_blocked', 'detail': f'Linked stats-report ({st["analysisType"]}) failed: {_summarize_stats_blockers(st)}'})

    hashes = {
        'briefHash': COMMON.sha256_file(brief_path),
        'profileAuditHash': prof_hash, 'sqlAuditHash': sql_hash,
        'statsReportHash': stats_hash,
        'semanticContextHash': COMMON.sha256_file(data_dir / 'semantic-context.json'),
        'configHash': COMMON.sha256_file(data_dir / 'da-config.json'),
    }
    eval_hash = COMMON.canonical_json_hash({'briefId': brief_id, 'hashes': hashes, 'hardBlockers': hard, 'waivableExceptions': waivable})
    return {
        'schemaVersion': '1.0.0', 'generatedAt': COMMON.now_iso(), 'asOf': as_of_date.isoformat(),
        'briefId': brief_id, 'title': str(brief.get('title') or brief_id), 'owner': str(brief.get('owner') or ''),
        'studyType': study_type,
        'passed': len(hard) == 0 and len(waivable) == 0,
        'requiresWaiver': len(hard) == 0 and len(waivable) > 0,
        'evalHash': eval_hash, 'hashes': hashes,
        'summary': {
            'reconciliationCount': len(rec_results), 'chartCount': len(ch_results),
            'hardBlockerCount': len(hard), 'waivableExceptionCount': len(waivable), 'warningCount': len(warnings),
        },
        'reconciliations': rec_results, 'charts': ch_results,
        'hardBlockers': hard, 'waivableExceptions': waivable, 'warnings': warnings,
    }


def approve_brief(
    data_dir: Path, brief_path: Path, eval_path: Path, approved_by: str,
    profile_audit_path: Path | None = None, sql_audit_path: Path | None = None,
    stats_report_path: Path | None = None, waiver_reason: str = '', waiver_scopes: list[str] | None = None,
) -> dict[str, Any]:
    COMMON.ensure_data_dir(data_dir)
    if not approved_by.strip():
        raise ValueError('--approved-by must be non-empty')
    ev = COMMON.load_json(eval_path)
    if not isinstance(ev, dict) or not ev.get('briefId') or not isinstance(ev.get('hashes'), dict):
        raise ValueError(f'{eval_path}: invalid evaluation report')
    fresh = evaluate_brief(data_dir, brief_path, profile_audit_path, sql_audit_path, stats_report_path)
    if ev.get('hashes') != fresh['hashes'] or ev.get('briefId') != fresh['briefId']:
        return {'approved': False, 'code': 'eval_stale', 'detail': 'Brief, linked reports, config, or semantic-context changed after evaluation'}
    if ev.get('evalHash') != fresh['evalHash'] or ev.get('hardBlockers') != fresh['hardBlockers'] or ev.get('waivableExceptions') != fresh['waivableExceptions']:
        return {'approved': False, 'code': 'eval_tampered', 'detail': 'eval.json does not match recomputed evaluation'}
    if fresh['hardBlockers']:
        return {'approved': False, 'code': 'hard_blockers_present', 'hardBlockers': fresh['hardBlockers']}
    needed = sorted({str(w['scope']) for w in fresh['waivableExceptions'] if w.get('scope')})
    provided = sorted({s.strip() for s in (waiver_scopes or []) if s.strip()})
    if needed:
        if not waiver_reason.strip():
            return {'approved': False, 'code': 'waiver_reason_required', 'requiredScopes': needed}
        if needed != provided:
            return {'approved': False, 'code': 'waiver_scope_mismatch', 'requiredScopes': needed, 'providedScopes': provided}
    elif provided or waiver_reason.strip():
        return {'approved': False, 'code': 'unexpected_waiver', 'detail': 'Brief passed cleanly with zero waivable exceptions'}

    locks_path = data_dir / 'approvals/analysis-locks.json'
    store = COMMON.load_json(locks_path)
    if not isinstance(store, dict) or not isinstance(store.get('locks', {}), dict):
        raise ValueError(f'{locks_path}: invalid lock store')
    lock_rec = {
        'briefId': fresh['briefId'], 'title': fresh['title'], 'approvedAt': COMMON.now_iso(),
        'approvedBy': approved_by.strip(), 'evalHash': fresh['evalHash'], 'hashes': fresh['hashes'],
        'waivedScopes': provided if needed else [], 'waiverReason': waiver_reason.strip() if needed else '',
    }
    store.setdefault('locks', {})[fresh['briefId']] = lock_rec
    COMMON.atomic_write_json(locks_path, store)
    COMMON.append_jsonl(data_dir / 'approvals/analysis-lock-history.jsonl', lock_rec)
    return {'approved': True, 'lock': lock_rec}


def verify_delivery(
    data_dir: Path, brief_path: Path,
    profile_audit_path: Path | None = None, sql_audit_path: Path | None = None, stats_report_path: Path | None = None,
) -> dict[str, Any]:
    COMMON.ensure_data_dir(data_dir)
    brief = COMMON.load_json(brief_path)
    if not isinstance(brief, dict):
        raise ValueError(f'{brief_path}: expected JSON object')
    brief_id = COMMON.validate_slug(brief.get('briefId'), 'briefId')
    store = COMMON.load_json(data_dir / 'approvals/analysis-locks.json')
    if not isinstance(store, dict) or not isinstance(store.get('locks'), dict):
        raise ValueError('analysis-locks.json: invalid lock store')
    lock = store['locks'].get(brief_id)
    if not isinstance(lock, dict) or not isinstance(lock.get('approvedBy'), str) or not lock['approvedBy'].strip():
        return {'verified': False, 'code': 'no_approval_lock', 'briefId': brief_id}
    cur = {
        'briefHash': COMMON.sha256_file(brief_path),
        'profileAuditHash': COMMON.sha256_file(profile_audit_path) if profile_audit_path else '',
        'sqlAuditHash': COMMON.sha256_file(sql_audit_path) if sql_audit_path else '',
        'statsReportHash': COMMON.sha256_file(stats_report_path) if stats_report_path else '',
        'semanticContextHash': COMMON.sha256_file(data_dir / 'semantic-context.json'),
        'configHash': COMMON.sha256_file(data_dir / 'da-config.json'),
    }
    pinned = lock.get('hashes', {}) if isinstance(lock.get('hashes'), dict) else {}
    mismatches = [k for k, v in cur.items() if pinned.get(k) != v]
    if mismatches:
        return {'verified': False, 'code': 'hash_mismatch', 'briefId': brief_id, 'tamperedArtifacts': mismatches}
    fresh = evaluate_brief(data_dir, brief_path, profile_audit_path, sql_audit_path, stats_report_path)
    if lock.get('evalHash') != fresh['evalHash']:
        return {'verified': False, 'code': 'eval_hash_mismatch', 'briefId': brief_id}
    return {'verified': True, 'briefId': brief_id, 'approvedBy': lock['approvedBy'], 'approvedAt': lock.get('approvedAt', ''), 'evalHash': lock.get('evalHash', '')}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Executive analytics brief validation gate and sha256 delivery lock.')
    sub = parser.add_subparsers(dest='cmd', required=True)
    for cname in ('evaluate', 'approve', 'verify-delivery'):
        p = sub.add_parser(cname)
        p.add_argument('data_dir')
        p.add_argument('--brief', required=True)
        p.add_argument('--profile-audit')
        p.add_argument('--sql-audit')
        p.add_argument('--stats-report')
        if cname == 'evaluate':
            p.add_argument('--out')
        elif cname == 'approve':
            p.add_argument('--eval', required=True)
            p.add_argument('--approved-by', required=True)
            p.add_argument('--waiver-reason', default='')
            p.add_argument('--waiver-scope', action='append', default=[])
    args = parser.parse_args(argv)
    try:
        dd = Path(args.data_dir)
        pp = Path(args.profile_audit) if args.profile_audit else None
        sp = Path(args.sql_audit) if args.sql_audit else None
        stp = Path(args.stats_report) if args.stats_report else None
        if args.cmd == 'evaluate':
            rep = evaluate_brief(dd, Path(args.brief), pp, sp, stp)
            out_p = Path(args.out) if args.out else (dd / f'reports/analysis-{rep["briefId"]}.json')
            COMMON.atomic_write_json(out_p, rep)
            print(json.dumps(rep, indent=2, ensure_ascii=False))
            return 0 if rep['passed'] else 2
        if args.cmd == 'approve':
            res = approve_brief(dd, Path(args.brief), Path(args.eval), args.approved_by, pp, sp, stp, args.waiver_reason, args.waiver_scope)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0 if res['approved'] else 2
        res = verify_delivery(dd, Path(args.brief), pp, sp, stp)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res['verified'] else 2
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
