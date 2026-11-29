#!/usr/bin/env python3
"""Decimal metric scorecards, OKR grading, append-only ADR log, and anti-watermelon stakeholder update lock."""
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

VALID_AUDIENCES = {'executive', 'engineering', 'cross_functional', 'customer', 'board'}
VALID_STATUS_COLORS = {'GREEN', 'YELLOW', 'RED'}
VALID_ROAM = {'resolved', 'owned', 'accepted', 'mitigated'}
VALID_ADR_STATUSES = {'proposed', 'accepted', 'deprecated', 'superseded'}
INTERNAL_LEAK_RE = re.compile(
    r'(?:\b(?:ENG|JIRA|LIN|LINEAR|PROD|OPS|BUG|PR|TICKET)-\d+\b'
    r'|PR\s*#\d+'
    r'|github\.com/[^/\s]+/[^/\s]+/pull/\d+'
    r'|gitlab\.com/\S+/merge_requests/\d+'
    r'|linear\.app/\S+'
    r'|atlassian\.net/browse/\S+'
    r'|slack\.com/archives/'
    r'|internal\s+only'
    r'|do\s+not\s+share\s+externally)',
    re.I,
)


def _metric_attainment(polarity: str, cur: Decimal, tgt: Decimal) -> Decimal:
    if polarity == 'higher_is_better':
        if tgt > 0:
            return cur / tgt
        if cur >= tgt:
            return Decimal('1')
        denom = abs(tgt) if tgt != 0 else Decimal('1')
        return max(Decimal('0'), Decimal('1') - (tgt - cur) / denom)
    # lower_is_better
    if cur <= tgt:
        return (tgt / cur) if (tgt > 0 and cur > 0) else Decimal('1')
    if tgt > 0 and cur > 0:
        return tgt / cur
    denom = abs(tgt) if tgt != 0 else Decimal('1')
    return max(Decimal('0'), Decimal('1') - (cur - tgt) / denom)


def compute_scorecard(data_dir: Path, metrics_path: Path) -> dict[str, Any]:
    cfg = COMMON.ensure_data_dir(data_dir)
    raw = COMMON.load_json(metrics_path)
    if not isinstance(raw, dict):
        raise ValueError(f'{metrics_path}: expected JSON object')
    metrics_in = raw.get('metrics')
    if not isinstance(metrics_in, list) or not metrics_in:
        raise ValueError(f'{metrics_path}: metrics must be a non-empty list')

    at_risk_ratio = COMMON.dec(cfg['metricAtRiskRatio'], 'metricAtRiskRatio')
    miss_ratio = COMMON.dec(cfg['metricMissRatio'], 'metricMissRatio')
    scored_metrics: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    for idx, m in enumerate(metrics_in, start=1):
        if not isinstance(m, dict):
            raise ValueError(f'metrics[{idx - 1}]: expected JSON object')
        mid = COMMON.validate_slug(m.get('id', f'M-{idx}'), f'metrics[{idx - 1}].id')
        tier = str(m.get('tier') or 'l1').strip().lower()
        polarity = str(m.get('polarity') or 'higher_is_better').strip().lower()
        if polarity not in {'higher_is_better', 'lower_is_better'}:
            raise ValueError(f'{mid}: invalid polarity {polarity!r}')
        cur = COMMON.dec(m.get('current'), f'{mid}.current')
        prev = COMMON.dec(m.get('previous'), f'{mid}.previous') if m.get('previous') is not None else None
        tgt = COMMON.dec(m.get('target'), f'{mid}.target')

        delta = (cur - prev) if prev is not None else None
        pct_change = (delta / abs(prev) * Decimal('100')) if (delta is not None and prev != 0) else None
        attainment = _metric_attainment(polarity, cur, tgt)
        status = 'ON_TRACK' if attainment >= at_risk_ratio else ('AT_RISK' if attainment >= miss_ratio else 'MISS')

        scored_metrics.append({
            'id': mid, 'name': str(m.get('name') or mid).strip(), 'tier': tier, 'polarity': polarity,
            'unit': str(m.get('unit') or '').strip(),
            'current': COMMON.fmt_dec(cur), 'previous': COMMON.fmt_dec(prev) if prev is not None else None,
            'target': COMMON.fmt_dec(tgt), 'delta': COMMON.fmt_dec(delta) if delta is not None else None,
            'pctChange': COMMON.fmt_dec(pct_change) if pct_change is not None else None,
            'attainmentPct': COMMON.fmt_dec(attainment * Decimal('100')), 'status': status,
        })

    graded_okrs: list[dict[str, Any]] = []
    for o_idx, obj in enumerate(raw.get('okrs', []) if isinstance(raw.get('okrs'), list) else [], start=1):
        if not isinstance(obj, dict):
            continue
        oid = str(obj.get('objectiveId') or f'OBJ-{o_idx}').strip()
        krs_out: list[dict[str, Any]] = []
        kr_scores: list[Decimal] = []
        for k_idx, kr in enumerate(obj.get('keyResults', []) if isinstance(obj.get('keyResults'), list) else [], start=1):
            if not isinstance(kr, dict):
                continue
            kid = str(kr.get('id') or f'KR-{k_idx}').strip()
            has_base = kr.get('baseline') is not None
            cur = COMMON.dec(kr.get('current'), f'{kid}.current')
            tgt = COMMON.dec(kr.get('target'), f'{kid}.target')
            kr_pol = str(kr.get('polarity') or '').strip().lower()
            if not has_base:
                warnings.append({'code': 'missing_kr_baseline', 'krId': kid,
                                 'detail': f'KR {kid} missing baseline; cannot verify progress direction reliably'})
                base = Decimal('0')
                if kr_pol == 'lower_is_better':
                    score = Decimal('1') if cur <= tgt else (tgt / cur if cur > 0 and tgt > 0 else Decimal('0'))
                else:
                    score = max(Decimal('0'), min(Decimal('1'), cur / tgt)) if tgt > 0 else (Decimal('1') if cur >= tgt else Decimal('0'))
            else:
                base = COMMON.dec(kr['baseline'], f'{kid}.baseline')
                span = tgt - base
                if span == 0:
                    if kr_pol == 'lower_is_better':
                        score = Decimal('1') if cur <= tgt else Decimal('0')
                    else:
                        score = Decimal('1') if cur >= tgt else Decimal('0')
                else:
                    score = max(Decimal('0'), min(Decimal('1'), (cur - base) / span))
            grade = 'achieved' if score >= Decimal('0.70') else ('progress' if score >= Decimal('0.40') else 'missed')
            if kr.get('outcomeBased') is False:
                warnings.append({'code': 'output_based_kr', 'krId': kid, 'detail': f'KR {kid} measures output instead of user/business outcome'})
            kr_scores.append(score)
            krs_out.append({
                'id': kid, 'title': str(kr.get('title') or kid).strip(),
                'baseline': COMMON.fmt_dec(base) if has_base else None,
                'current': COMMON.fmt_dec(cur), 'target': COMMON.fmt_dec(tgt),
                'unit': str(kr.get('unit') or '').strip(), 'score': COMMON.fmt_dec(score), 'grade': grade,
            })
        avg_score = (sum(kr_scores, Decimal('0')) / Decimal(len(kr_scores))) if kr_scores else Decimal('0')
        graded_okrs.append({
            'objectiveId': oid, 'objective': str(obj.get('objective') or oid).strip(),
            'score': COMMON.fmt_dec(avg_score),
            'grade': 'achieved' if avg_score >= Decimal('0.70') else ('progress' if avg_score >= Decimal('0.40') else 'missed'),
            'keyResults': krs_out,
        })

    ns_misses = [m for m in scored_metrics if m['tier'] == 'north_star' and m['status'] == 'MISS']
    all_misses = [m for m in scored_metrics if m['status'] == 'MISS']
    return {
        'schemaVersion': '1.0.0', 'generatedAt': COMMON.now_iso(),
        'asOf': COMMON.parse_iso_date(raw.get('asOf') or COMMON.today_iso(), 'asOf').isoformat(),
        'period': str(raw.get('period') or '').strip(),
        'sourceHash': COMMON.sha256_file(metrics_path),
        'passed': len(ns_misses) == 0,
        'summary': {
            'metricCount': len(scored_metrics), 'onTrackCount': sum(1 for m in scored_metrics if m['status'] == 'ON_TRACK'),
            'atRiskCount': sum(1 for m in scored_metrics if m['status'] == 'AT_RISK'),
            'missCount': len(all_misses), 'northStarMissCount': len(ns_misses), 'okrCount': len(graded_okrs),
        },
        'metrics': scored_metrics, 'okrs': graded_okrs, 'warnings': warnings,
    }


def record_adr(
    data_dir: Path, adr_id: str, title: str, status: str, owner: str,
    context: str, decision: str, consequences: str, alternatives: list[str], superseded_by: str = '',
) -> dict[str, Any]:
    COMMON.ensure_data_dir(data_dir)
    aid = COMMON.validate_slug(adr_id, 'adrId')
    st = status.strip().lower()
    if st not in VALID_ADR_STATUSES:
        raise ValueError(f'Invalid ADR status {status!r}; expected one of {sorted(VALID_ADR_STATUSES)}')
    for label, val in (('title', title), ('owner', owner), ('context', context), ('decision', decision), ('consequences', consequences)):
        if not val.strip():
            raise ValueError(f'ADR {label} must not be empty')
    alts = [a.strip() for a in alternatives if a.strip()]
    if not alts:
        raise ValueError('ADR requires at least one --alternative considered')
    if st == 'superseded' and not superseded_by.strip():
        raise ValueError('Superseded ADR must provide --superseded-by')
    entry = {
        'recordedAt': COMMON.now_iso(), 'adrId': aid, 'title': title.strip(), 'status': st,
        'owner': owner.strip(), 'context': context.strip(), 'decision': decision.strip(),
        'consequences': consequences.strip(), 'alternativesConsidered': alts, 'supersededBy': superseded_by.strip(),
    }
    COMMON.append_jsonl(data_dir / 'decisions/adr-log.jsonl', entry)
    return entry


def _is_valid_roadmap_audit(rm: Any) -> bool:
    return (
        isinstance(rm, dict) and rm.get('schemaVersion') == '1.0.0'
        and isinstance(rm.get('passed'), bool) and isinstance(rm.get('roadmapId'), str)
        and isinstance(rm.get('items'), list) and isinstance(rm.get('blockers'), list)
        and isinstance(rm.get('summary'), dict)
    )


def _is_valid_scorecard(sc: Any) -> bool:
    return (
        isinstance(sc, dict) and sc.get('schemaVersion') == '1.0.0'
        and isinstance(sc.get('passed'), bool) and isinstance(sc.get('metrics'), list)
        and isinstance(sc.get('summary'), dict)
    )


def gate_update(
    data_dir: Path, update_path: Path,
    roadmap_audit_path: Path | None = None, scorecard_path: Path | None = None,
) -> dict[str, Any]:
    cfg = COMMON.ensure_data_dir(data_dir)
    upd = COMMON.load_json(update_path)
    if not isinstance(upd, dict):
        raise ValueError(f'{update_path}: expected JSON object')
    uid = COMMON.validate_slug(upd.get('updateId'), 'updateId')
    audience = str(upd.get('audience') or '').strip().lower()
    if audience not in VALID_AUDIENCES:
        raise ValueError(f'Invalid audience {audience!r}; expected one of {sorted(VALID_AUDIENCES)}')
    color = str(upd.get('statusColor') or '').strip().upper()
    if color not in VALID_STATUS_COLORS:
        raise ValueError(f'Invalid statusColor {color!r}; expected GREEN|YELLOW|RED')
    as_of_date = COMMON.parse_iso_date(upd.get('asOf') or COMMON.today_iso(), 'asOf')

    hard: list[dict[str, Any]] = []
    waivable: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    tldr = upd.get('tldr').strip() if isinstance(upd.get('tldr'), str) else ''
    body = upd.get('body').strip() if isinstance(upd.get('body'), str) else ''
    if not tldr or not body:
        hard.append({'code': 'missing_update_body', 'detail': 'Update must include non-empty tldr and body'})

    texts: list[tuple[str, str]] = [('tldr', tldr), ('body', body)]
    for idx, r in enumerate(upd.get('risks', []) if isinstance(upd.get('risks'), list) else [], start=1):
        if not isinstance(r, dict):
            continue
        for fld in ('summary', 'mitigation', 'owner'):
            if isinstance(r.get(fld), str) and r[fld].strip():
                texts.append((f'risks[{idx}].{fld}', r[fld].strip()))
        roam = str(r.get('roam') or '').strip().lower()
        if roam not in VALID_ROAM:
            hard.append({'code': 'invalid_roam_status', 'riskIndex': idx, 'detail': f'Risk {idx} roam must be in {sorted(VALID_ROAM)}'})
        if roam == 'owned' and (not isinstance(r.get('owner'), str) or not r['owner'].strip()):
            waivable.append({'code': 'owned_risk_missing_owner', 'scope': f'risk:{idx}:owner', 'detail': f'ROAM "owned" risk {idx} requires an explicit owner'})
        if roam in {'owned', 'mitigated'} and (not isinstance(r.get('mitigation'), str) or not r['mitigation'].strip()):
            waivable.append({'code': 'risk_missing_mitigation', 'scope': f'risk:{idx}', 'detail': f'Risk {idx} lacks mitigation plan'})
    for idx, a in enumerate(upd.get('asks', []) if isinstance(upd.get('asks'), list) else [], start=1):
        if not isinstance(a, dict):
            continue
        for fld in ('ask', 'owner'):
            if isinstance(a.get(fld), str) and a[fld].strip():
                texts.append((f'asks[{idx}].{fld}', a[fld].strip()))
        nbd = a.get('needByDate')
        if isinstance(nbd, str) and nbd.strip():
            try:
                COMMON.parse_iso_date(nbd, f'asks[{idx}].needByDate')
            except ValueError:
                hard.append({'code': 'invalid_ask_deadline', 'askIndex': idx, 'detail': f'Ask {idx} needByDate {nbd!r} must be YYYY-MM-DD'})
        elif audience in {'executive', 'board'}:
            waivable.append({'code': 'ask_missing_deadline', 'scope': f'ask:{idx}', 'detail': f'Executive/board ask {idx} needs explicit needByDate (YYYY-MM-DD)'})

    hard.extend(COMMON.scan_placeholders(texts))
    for loc, txt in texts:
        inj = COMMON.scan_prompt_injection(txt)
        if inj:
            warnings.append({'code': 'prompt_injection_suspected', 'location': loc, 'matches': inj,
                             'detail': f'Untrusted prompt-injection pattern detected at {loc}: {inj}'})

    if audience == 'customer':
        for loc, txt in texts:
            matches = sorted({m.group(0) for m in INTERNAL_LEAK_RE.finditer(txt)})
            for match in matches:
                hard.append({'code': 'internal_leak_in_customer_update', 'location': loc, 'match': match,
                             'detail': f'Internal ticket/link/marker {match!r} leaked into customer update at {loc}'})

    word_count = len((tldr + ' ' + body).split())
    if audience == 'executive' and word_count > int(cfg['execUpdateMaxWords']):
        warnings.append({'code': 'exec_update_too_long', 'wordCount': word_count, 'limit': int(cfg['execUpdateMaxWords']),
                         'detail': f'Executive update is {word_count} words (recommended <= {cfg["execUpdateMaxWords"]})'})

    rm_hash = sc_hash = ''
    reality_red_reasons: list[str] = []
    if roadmap_audit_path is not None:
        rm = COMMON.load_json(roadmap_audit_path)
        rm_hash = COMMON.sha256_file(roadmap_audit_path)
        if not _is_valid_roadmap_audit(rm):
            hard.append({'code': 'invalid_roadmap_audit', 'detail': 'roadmap-audit.json invalid or wrong artifact type'})
        else:
            if rm['passed'] is False:
                reality_red_reasons.append(f'roadmap-audit has {len(rm["blockers"])} blocker(s)')
            now_blocked = int(rm['summary'].get('nowBlockedItemCount', rm['summary'].get('blockedItemCount', 0)))
            if now_blocked > 0:
                reality_red_reasons.append(f'{now_blocked} blocked "now" roadmap item(s)')
    if scorecard_path is not None:
        sc = COMMON.load_json(scorecard_path)
        sc_hash = COMMON.sha256_file(scorecard_path)
        if not _is_valid_scorecard(sc):
            hard.append({'code': 'invalid_scorecard', 'detail': 'metrics-scorecard.json invalid or wrong artifact type'})
        elif int(sc['summary'].get('northStarMissCount', 0)) > 0:
            reality_red_reasons.append(f'{sc["summary"]["northStarMissCount"]} North Star metric MISS')

    if color == 'GREEN' and reality_red_reasons:
        waivable.append({
            'code': 'watermelon_status', 'scope': 'status_color', 'reasons': reality_red_reasons,
            'detail': f'Update claims GREEN while grounded reports show issues: {"; ".join(reality_red_reasons)}',
        })

    hashes = {'updateHash': COMMON.sha256_file(update_path), 'roadmapAuditHash': rm_hash, 'scorecardHash': sc_hash}
    eval_hash = COMMON.canonical_json_hash({'updateId': uid, 'hashes': hashes, 'hardBlockers': hard, 'waivableExceptions': waivable})
    return {
        'schemaVersion': '1.0.0', 'generatedAt': COMMON.now_iso(), 'asOf': as_of_date.isoformat(),
        'updateId': uid, 'audience': audience, 'statusColor': color, 'wordCount': word_count,
        'passed': len(hard) == 0 and len(waivable) == 0,
        'requiresWaiver': len(hard) == 0 and len(waivable) > 0,
        'evalHash': eval_hash, 'hashes': hashes,
        'hardBlockers': hard, 'waivableExceptions': waivable, 'warnings': warnings,
    }


def approve_update(
    data_dir: Path, update_path: Path, eval_path: Path, approved_by: str,
    roadmap_audit_path: Path | None = None, scorecard_path: Path | None = None,
    waiver_reason: str = '', waiver_scopes: list[str] | None = None,
) -> dict[str, Any]:
    COMMON.ensure_data_dir(data_dir)
    if not approved_by.strip():
        raise ValueError('--approved-by must be non-empty')
    ev = COMMON.load_json(eval_path)
    if not isinstance(ev, dict) or not ev.get('updateId') or not isinstance(ev.get('hashes'), dict):
        raise ValueError(f'{eval_path}: invalid update gate report')
    fresh = gate_update(data_dir, update_path, roadmap_audit_path, scorecard_path)
    if ev.get('hashes') != fresh['hashes'] or ev.get('updateId') != fresh['updateId']:
        return {'approved': False, 'code': 'eval_stale', 'detail': 'Update or linked reports changed after gating'}
    if ev.get('evalHash') != fresh['evalHash'] or ev.get('hardBlockers') != fresh['hardBlockers'] or ev.get('waivableExceptions') != fresh['waivableExceptions']:
        return {'approved': False, 'code': 'eval_tampered', 'detail': 'eval.json does not match recomputed gate result'}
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
        return {'approved': False, 'code': 'unexpected_waiver', 'detail': 'No waivable exceptions present'}
    locks_path = data_dir / 'approvals/update-locks.json'
    store = COMMON.load_json(locks_path)
    if not isinstance(store, dict) or not isinstance(store.get('locks', {}), dict):
        raise ValueError(f'{locks_path}: invalid lock store')
    lock_rec = {
        'updateId': fresh['updateId'], 'audience': fresh['audience'], 'statusColor': fresh['statusColor'],
        'approvedAt': COMMON.now_iso(), 'approvedBy': approved_by.strip(), 'evalHash': fresh['evalHash'],
        'hashes': fresh['hashes'], 'waivedScopes': provided if needed else [], 'waiverReason': waiver_reason.strip() if needed else '',
    }
    store.setdefault('locks', {})[fresh['updateId']] = lock_rec
    COMMON.atomic_write_json(locks_path, store)
    COMMON.append_jsonl(data_dir / 'approvals/update-lock-history.jsonl', lock_rec)
    return {'approved': True, 'lock': lock_rec}


def verify_update(data_dir: Path, update_path: Path, roadmap_audit_path: Path | None = None, scorecard_path: Path | None = None) -> dict[str, Any]:
    COMMON.ensure_data_dir(data_dir)
    upd = COMMON.load_json(update_path)
    if not isinstance(upd, dict):
        raise ValueError(f'{update_path}: expected JSON object')
    uid = COMMON.validate_slug(upd.get('updateId'), 'updateId')
    store = COMMON.load_json(data_dir / 'approvals/update-locks.json')
    if not isinstance(store, dict) or not isinstance(store.get('locks'), dict):
        raise ValueError('update-locks.json: invalid lock store')
    lock = store['locks'].get(uid)
    if not isinstance(lock, dict):
        return {'verified': False, 'code': 'no_approval_lock', 'updateId': uid}
    cur = {
        'updateHash': COMMON.sha256_file(update_path),
        'roadmapAuditHash': COMMON.sha256_file(roadmap_audit_path) if roadmap_audit_path else '',
        'scorecardHash': COMMON.sha256_file(scorecard_path) if scorecard_path else '',
    }
    pinned = lock.get('hashes', {}) if isinstance(lock.get('hashes'), dict) else {}
    mismatches = [k for k, v in cur.items() if pinned.get(k) != v]
    if mismatches:
        return {'verified': False, 'code': 'hash_mismatch', 'updateId': uid, 'tamperedArtifacts': mismatches}
    return {'verified': True, 'updateId': uid, 'approvedBy': lock.get('approvedBy', ''), 'approvedAt': lock.get('approvedAt', '')}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Product metric scorecards, OKR grading, ADRs, and stakeholder update gates.')
    sub = parser.add_subparsers(dest='cmd', required=True)
    p_sc = sub.add_parser('scorecard')
    p_sc.add_argument('data_dir')
    p_sc.add_argument('--metrics', required=True)
    p_sc.add_argument('--out')

    p_adr = sub.add_parser('record-adr')
    p_adr.add_argument('data_dir')
    p_adr.add_argument('--adr-id', required=True)
    p_adr.add_argument('--title', required=True)
    p_adr.add_argument('--status', required=True, choices=sorted(VALID_ADR_STATUSES))
    p_adr.add_argument('--owner', required=True)
    p_adr.add_argument('--context', required=True)
    p_adr.add_argument('--decision', required=True)
    p_adr.add_argument('--consequences', required=True)
    p_adr.add_argument('--alternative', action='append', required=True)
    p_adr.add_argument('--superseded-by', default='')

    for cname in ('gate-update', 'approve-update', 'verify-update'):
        p = sub.add_parser(cname)
        p.add_argument('data_dir')
        p.add_argument('--update', required=True)
        p.add_argument('--roadmap-audit')
        p.add_argument('--scorecard')
        if cname == 'gate-update':
            p.add_argument('--out')
        elif cname == 'approve-update':
            p.add_argument('--eval', required=True)
            p.add_argument('--approved-by', required=True)
            p.add_argument('--waiver-reason', default='')
            p.add_argument('--waiver-scope', action='append', default=[])

    args = parser.parse_args(argv)
    try:
        data_dir = Path(args.data_dir)
        if args.cmd == 'scorecard':
            rep = compute_scorecard(data_dir, Path(args.metrics))
            out_path = Path(args.out) if args.out else (data_dir / 'reports/metrics-scorecard.json')
            COMMON.atomic_write_json(out_path, rep)
            print(json.dumps(rep, indent=2, ensure_ascii=False))
            return 0 if rep['passed'] else 2
        if args.cmd == 'record-adr':
            rec = record_adr(data_dir, args.adr_id, args.title, args.status, args.owner, args.context, args.decision, args.consequences, args.alternative, args.superseded_by)
            print(json.dumps(rec, indent=2, ensure_ascii=False))
            return 0
        rm_p = Path(args.roadmap_audit) if args.roadmap_audit else None
        sc_p = Path(args.scorecard) if args.scorecard else None
        if args.cmd == 'gate-update':
            rep = gate_update(data_dir, Path(args.update), rm_p, sc_p)
            out_path = Path(args.out) if args.out else (data_dir / f'reports/update-{rep["updateId"]}.json')
            COMMON.atomic_write_json(out_path, rep)
            print(json.dumps(rep, indent=2, ensure_ascii=False))
            return 0 if rep['passed'] else 2
        if args.cmd == 'approve-update':
            res = approve_update(data_dir, Path(args.update), Path(args.eval), args.approved_by, rm_p, sc_p, args.waiver_reason, args.waiver_scope)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0 if res['approved'] else 2
        res = verify_update(data_dir, Path(args.update), rm_p, sc_p)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res['verified'] else 2
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
