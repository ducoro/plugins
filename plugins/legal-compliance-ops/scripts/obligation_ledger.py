#!/usr/bin/env python3
"""Zero-dependency post-signature obligation ledger, cancel-notice calculator, coverage auditor, and quiet sweep."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

VALID_STATUSES = frozenset({'active', 'in_negotiation', 'expired', 'terminated'})
URGENCY_ORDER = {'overdue': 0, 'critical_14d': 1, 'warning_30d': 2, 'upcoming_60d': 3, 'healthy': 4, 'inactive': 5}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def parse_iso_date(value: str, field_name: str) -> date:
    try:
        return date.fromisoformat(value.strip())
    except ValueError as err:
        raise ValueError(f'Invalid ISO date for {field_name}: {value!r} (expected YYYY-MM-DD)') from err


def parse_bool(value: str) -> bool:
    low = str(value).strip().lower()
    if low in ('true', '1', 'yes', 'y'):
        return True
    if low in ('false', '0', 'no', 'n'):
        return False
    raise ValueError(f'Invalid boolean value: {value!r}')


def read_ledger(data_dir: Path) -> dict:
    path = data_dir / 'obligations.json'
    if not path.is_file():
        return {'contracts': {}, 'lastSweep': None}
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise ValueError(f'Corrupted obligations ledger: {path}')
    data.setdefault('contracts', {})
    return data


def atomic_write_json(path: Path, payload: dict) -> None:
    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(payload, indent=2, ensure_ascii=False) + '\n'
    fd, tmp = tempfile.mkstemp(prefix=f'.{path.name}.', suffix='.tmp', dir=str(path.parent))
    tmp_path = Path(tmp)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            fh.write(rendered)
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def compute_cancel_deadline(expiry_date_str: str, auto_renew: bool, notice_days: int) -> str | None:
    if not expiry_date_str:
        return None
    exp = parse_iso_date(expiry_date_str, 'expiryDate')
    if auto_renew and notice_days > 0:
        return (exp - timedelta(days=notice_days)).isoformat()
    return exp.isoformat()


def classify_urgency(contract: dict, as_of: date) -> tuple[str, int | None, str | None]:
    if contract.get('status') != 'active':
        return 'inactive', None, contract.get('cancelNoticeDeadline') or contract.get('expiryDate')
    target_str = contract.get('cancelNoticeDeadline') or contract.get('expiryDate')
    if not target_str:
        return 'healthy', None, None
    target_dt = parse_iso_date(target_str, 'targetDeadline')
    days_left = (target_dt - as_of).days
    if days_left < 0:
        return 'overdue', days_left, target_str
    if days_left <= 14:
        return 'critical_14d', days_left, target_str
    if days_left <= 30:
        return 'warning_30d', days_left, target_str
    if days_left <= 60:
        return 'upcoming_60d', days_left, target_str
    return 'healthy', days_left, target_str


def upsert_contract(data_dir: Path, record: dict) -> dict:
    cid = str(record.get('id') or '').strip()
    if not cid:
        raise ValueError('Contract id is required')
    counterparty = str(record.get('counterparty') or '').strip()
    if not counterparty:
        raise ValueError('counterparty is required')
    status = str(record.get('status') or 'active').strip().lower()
    if status not in VALID_STATUSES:
        raise ValueError(f'status must be one of {sorted(VALID_STATUSES)}')

    eff = record.get('effectiveDate') or ''
    if eff:
        parse_iso_date(eff, 'effectiveDate')
    exp = record.get('expiryDate') or ''
    if exp:
        parse_iso_date(exp, 'expiryDate')

    auto_renew = bool(record.get('autoRenew'))
    notice_days = int(record.get('noticeDays') or 0)
    if notice_days < 0:
        raise ValueError('noticeDays must be >= 0')

    cancel_deadline = compute_cancel_deadline(exp, auto_renew, notice_days) if exp else None

    entry = {
        'id': cid,
        'counterparty': counterparty,
        'agreementType': str(record.get('agreementType') or 'MSA').strip().upper(),
        'status': status,
        'effectiveDate': eff,
        'expiryDate': exp,
        'autoRenew': auto_renew,
        'noticeDays': notice_days,
        'cancelNoticeDeadline': cancel_deadline,
        'handlesPersonalData': bool(record.get('handlesPersonalData')),
        'survivingObligations': [s.strip() for s in (record.get('survivingObligations') or []) if str(s).strip()],
        'owner': str(record.get('owner') or 'Principal').strip(),
        'sourceFile': str(record.get('sourceFile') or '').strip(),
        'notes': str(record.get('notes') or '').strip(),
        'updatedAt': utc_now(),
    }

    ledger = read_ledger(data_dir)
    ledger['contracts'][cid] = entry
    atomic_write_json(data_dir / 'obligations.json', ledger)
    return entry


def analyze_vendor_coverage(ledger: dict, counterparty_filter: str | None = None) -> list[dict]:
    grouped: dict[str, list[dict]] = {}
    for rec in (ledger.get('contracts') or {}).values():
        cp = str(rec.get('counterparty') or '').strip()
        if counterparty_filter and cp.lower() != counterparty_filter.strip().lower():
            continue
        grouped.setdefault(cp, []).append(rec)

    reports = []
    for cp in sorted(grouped):
        recs = grouped[cp]
        active_types = {r['agreementType'] for r in recs if r.get('status') == 'active'}
        handles_pd = any(r.get('handlesPersonalData') and r.get('status') == 'active' for r in recs)
        gaps: list[str] = []
        if handles_pd and 'DPA' not in active_types:
            gaps.append('missing_active_dpa_for_personal_data')
        if (active_types & {'MSA', 'SAAS', 'VENDOR', 'SOW'}) and 'NDA' not in active_types:
            gaps.append('missing_active_nda')

        surviving_expired = [
            {
                'id': r['id'],
                'agreementType': r['agreementType'],
                'expiryDate': r.get('expiryDate', ''),
                'survivingObligations': r.get('survivingObligations', []),
            }
            for r in recs
            if r.get('status') in ('expired', 'terminated') and r.get('survivingObligations')
        ]
        reports.append({
            'counterparty': cp,
            'activeAgreementTypes': sorted(active_types),
            'handlesPersonalData': handles_pd,
            'totalAgreements': len(recs),
            'coverageGaps': gaps,
            'expiredWithSurvivingObligations': surviving_expired,
        })
    return reports


def run_sweep(data_dir: Path, as_of: date) -> dict:
    ledger = read_ledger(data_dir)
    alerts: list[dict] = []
    items: list[dict] = []

    for cid, rec in sorted((ledger.get('contracts') or {}).items()):
        urgency, days_left, action_date = classify_urgency(rec, as_of)
        enriched = {
            **rec,
            'urgency': urgency,
            'daysUntilAction': days_left,
            'actionDeadline': action_date,
            'deadlineKind': 'cancel_notice_cutoff' if (rec.get('autoRenew') and rec.get('noticeDays', 0) > 0) else 'expiry_date',
        }
        items.append(enriched)
        if urgency in ('overdue', 'critical_14d', 'warning_30d', 'upcoming_60d'):
            alerts.append({
                'id': cid,
                'counterparty': rec['counterparty'],
                'agreementType': rec['agreementType'],
                'urgency': urgency,
                'actionDeadline': action_date,
                'daysUntilAction': days_left,
                'deadlineKind': enriched['deadlineKind'],
                'autoRenew': rec['autoRenew'],
                'noticeDays': rec['noticeDays'],
            })

    items.sort(key=lambda x: (URGENCY_ORDER.get(x['urgency'], 9), x['daysUntilAction'] if x['daysUntilAction'] is not None else 99999, x['id']))
    alerts.sort(key=lambda x: (URGENCY_ORDER.get(x['urgency'], 9), x['daysUntilAction'] if x['daysUntilAction'] is not None else 99999, x['id']))

    coverage = analyze_vendor_coverage(ledger)
    coverage_gaps = [c for c in coverage if c['coverageGaps'] or c['expiredWithSurvivingObligations']]

    fingerprint_payload = {
        'alerts': [(a['id'], a['urgency'], a['actionDeadline']) for a in alerts],
        'gaps': [(c['counterparty'], c['coverageGaps'], len(c['expiredWithSurvivingObligations'])) for c in coverage_gaps],
    }
    fingerprint = hashlib.sha256(json.dumps(fingerprint_payload, sort_keys=True).encode('utf-8')).hexdigest()[:16]

    prev = ledger.get('lastSweep') or {}
    outcome = 'no_material_change' if prev.get('fingerprint') == fingerprint else 'material_change'

    counts = {
        'overdue': sum(1 for a in alerts if a['urgency'] == 'overdue'),
        'critical_14d': sum(1 for a in alerts if a['urgency'] == 'critical_14d'),
        'warning_30d': sum(1 for a in alerts if a['urgency'] == 'warning_30d'),
        'upcoming_60d': sum(1 for a in alerts if a['urgency'] == 'upcoming_60d'),
        'coverageGaps': sum(len(c['coverageGaps']) for c in coverage),
    }

    sweep_result = {
        'asOf': as_of.isoformat(),
        'sweptAt': utc_now(),
        'fingerprint': fingerprint,
        'outcome': outcome,
        'counts': counts,
        'alertCount': len(alerts),
        'alerts': alerts,
        'coverage': coverage,
        'items': items,
    }
    ledger['lastSweep'] = sweep_result
    atomic_write_json(data_dir / 'obligations.json', ledger)

    history_line = json.dumps({
        'timestamp': sweep_result['sweptAt'],
        'asOf': sweep_result['asOf'],
        'outcome': outcome,
        'alertCount': len(alerts),
        'overdueCount': counts['overdue'],
        'critical14dCount': counts['critical_14d'],
        'warning30dCount': counts['warning_30d'],
        'coverageGapCount': counts['coverageGaps'],
    }, ensure_ascii=False)
    history_path = data_dir / 'pulse-history.jsonl'
    history_path.parent.mkdir(parents=True, exist_ok=True)
    with history_path.open('a', encoding='utf-8') as fh:
        fh.write(history_line + '\n')

    return sweep_result


def main() -> int:
    parser = argparse.ArgumentParser(description='Post-signature contract obligations ledger and quiet sweep.')
    sub = parser.add_subparsers(dest='cmd', required=True)

    p_up = sub.add_parser('upsert', help='Add or update a signed agreement in obligations.json')
    p_up.add_argument('--data-dir', required=True)
    p_up.add_argument('--id', required=True)
    p_up.add_argument('--counterparty', required=True)
    p_up.add_argument('--agreement-type', default='MSA')
    p_up.add_argument('--status', default='active', choices=sorted(VALID_STATUSES))
    p_up.add_argument('--effective-date', default='')
    p_up.add_argument('--expiry-date', default='')
    p_up.add_argument('--auto-renew', default='false')
    p_up.add_argument('--notice-days', type=int, default=0)
    p_up.add_argument('--handles-personal-data', default='false')
    p_up.add_argument('--surviving', default='', help='Comma-separated surviving obligations')
    p_up.add_argument('--owner', default='Principal')
    p_up.add_argument('--source-file', default='')
    p_up.add_argument('--notes', default='')

    p_ls = sub.add_parser('list', help='List registered contracts')
    p_ls.add_argument('--data-dir', required=True)
    p_ls.add_argument('--counterparty', default=None)

    p_sw = sub.add_parser('sweep', help='Evaluate cancel-notice deadlines and coverage gaps quietly')
    p_sw.add_argument('--data-dir', required=True)
    p_sw.add_argument('--as-of', default=None, help='ISO date YYYY-MM-DD (defaults to UTC today)')

    p_vc = sub.add_parser('vendor-coverage', help='Check NDA/MSA/DPA agreement coverage per counterparty')
    p_vc.add_argument('--data-dir', required=True)
    p_vc.add_argument('--counterparty', default=None)

    args = parser.parse_args()
    data_dir = Path(args.data_dir).expanduser().resolve()
    try:
        if args.cmd == 'upsert':
            surv = [s.strip() for s in args.surviving.split(',') if s.strip()]
            entry = upsert_contract(data_dir, {
                'id': args.id,
                'counterparty': args.counterparty,
                'agreementType': args.agreement_type,
                'status': args.status,
                'effectiveDate': args.effective_date,
                'expiryDate': args.expiry_date,
                'autoRenew': parse_bool(args.auto_renew),
                'noticeDays': args.notice_days,
                'handlesPersonalData': parse_bool(args.handles_personal_data),
                'survivingObligations': surv,
                'owner': args.owner,
                'sourceFile': args.source_file,
                'notes': args.notes,
            })
            print(json.dumps(entry, indent=2, ensure_ascii=False))
            return 0

        if args.cmd == 'list':
            ledger = read_ledger(data_dir)
            rows = list((ledger.get('contracts') or {}).values())
            if args.counterparty:
                rows = [r for r in rows if r.get('counterparty', '').lower() == args.counterparty.lower()]
            print(json.dumps({'count': len(rows), 'contracts': sorted(rows, key=lambda x: x['id'])}, indent=2, ensure_ascii=False))
            return 0

        if args.cmd == 'sweep':
            as_of = parse_iso_date(args.as_of, 'as-of') if args.as_of else datetime.now(timezone.utc).date()
            res = run_sweep(data_dir, as_of)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0

        ledger = read_ledger(data_dir)
        cov = analyze_vendor_coverage(ledger, args.counterparty)
        print(json.dumps({'count': len(cov), 'coverage': cov}, indent=2, ensure_ascii=False))
        return 0
    except (OSError, ValueError) as err:
        print(json.dumps({'error': str(err)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
