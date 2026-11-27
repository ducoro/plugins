#!/usr/bin/env python3
"""Zero-dependency post-signature obligation ledger, cancel-notice calculator, coverage auditor, batch importer, and quiet sweep."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

VALID_STATUSES = frozenset({'active', 'in_negotiation', 'expired', 'terminated'})
URGENCY_ORDER = {'overdue': 0, 'critical_14d': 1, 'warning_30d': 2, 'upcoming_60d': 3, 'healthy': 4, 'inactive': 5}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def normalize_cp_key(name: str) -> str:
    return re.sub(r'\s+', ' ', (name or '')).strip().lower()


def parse_iso_date(value: str, field_name: str) -> date:
    try:
        return date.fromisoformat(value.strip())
    except ValueError as err:
        raise ValueError(f'Invalid ISO date for {field_name}: {value!r} (expected YYYY-MM-DD)') from err


def parse_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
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
    contracts = data.get('contracts')
    if contracts is None:
        data['contracts'] = {}
    elif not isinstance(contracts, dict):
        raise ValueError(f'Corrupted obligations ledger (contracts must be an object): {path}')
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


def _build_contract_entry(record: dict) -> dict:
    cid = str(record.get('id') or '').strip()
    if not cid:
        raise ValueError('Contract id is required')
    counterparty = str(record.get('counterparty') or '').strip()
    if not counterparty:
        raise ValueError('counterparty is required')
    status = str(record.get('status') or 'active').strip().lower()
    if status not in VALID_STATUSES:
        raise ValueError(f'status must be one of {sorted(VALID_STATUSES)}')

    eff = str(record.get('effectiveDate') or '').strip()
    eff_dt = parse_iso_date(eff, 'effectiveDate') if eff else None
    exp = str(record.get('expiryDate') or '').strip()
    exp_dt = parse_iso_date(exp, 'expiryDate') if exp else None

    if eff_dt and exp_dt and exp_dt < eff_dt:
        raise ValueError(f'expiryDate ({exp}) cannot precede effectiveDate ({eff}) for {cid}')

    auto_renew = parse_bool(record.get('autoRenew', False))
    notice_days = int(record.get('noticeDays') or 0)
    if notice_days < 0:
        raise ValueError('noticeDays must be >= 0')
    if status == 'active' and auto_renew and not exp_dt:
        raise ValueError(f'Active auto-renewing contract {cid} must declare expiryDate.')

    cancel_deadline = compute_cancel_deadline(exp, auto_renew, notice_days) if exp else None
    if cancel_deadline and eff_dt and parse_iso_date(cancel_deadline, 'cancelNoticeDeadline') < eff_dt:
        raise ValueError(f'cancelNoticeDeadline ({cancel_deadline}) precedes effectiveDate ({eff}) for {cid}')

    raw_surv = record.get('survivingObligations') or []
    if isinstance(raw_surv, str):
        raw_surv = [s.strip() for s in raw_surv.split(',') if s.strip()]
    surv_list = [str(s).strip() for s in raw_surv if str(s).strip()]

    return {
        'id': cid,
        'counterparty': counterparty,
        'agreementType': str(record.get('agreementType') or 'MSA').strip().upper(),
        'status': status,
        'effectiveDate': eff,
        'expiryDate': exp,
        'autoRenew': auto_renew,
        'noticeDays': notice_days,
        'cancelNoticeDeadline': cancel_deadline,
        'handlesPersonalData': parse_bool(record.get('handlesPersonalData', False)),
        'includesConfidentiality': parse_bool(record.get('includesConfidentiality', False)),
        'survivingObligations': surv_list,
        'owner': str(record.get('owner') or 'Principal').strip(),
        'sourceFile': str(record.get('sourceFile') or '').strip(),
        'notes': str(record.get('notes') or '').strip(),
        'updatedAt': utc_now(),
    }


def upsert_contract(data_dir: Path, record: dict) -> dict:
    entry = _build_contract_entry(record)
    ledger = read_ledger(data_dir)
    ledger['contracts'][entry['id']] = entry
    atomic_write_json(data_dir / 'obligations.json', ledger)
    return entry


def import_contracts(data_dir: Path, source_path: Path) -> list[dict]:
    raw = json.loads(source_path.expanduser().resolve().read_text(encoding='utf-8'))
    records = raw.get('contracts') if isinstance(raw, dict) else raw
    if isinstance(records, dict):
        records = list(records.values())
    if not isinstance(records, list):
        raise ValueError('Import file must contain a JSON array of contract objects (or {"contracts": [...]}).')
    ledger = read_ledger(data_dir)
    imported = []
    for item in records:
        if not isinstance(item, dict):
            raise ValueError('Every imported contract entry must be a JSON object.')
        entry = _build_contract_entry(item)
        ledger['contracts'][entry['id']] = entry
        imported.append(entry)
    atomic_write_json(data_dir / 'obligations.json', ledger)
    return imported


def analyze_vendor_coverage(ledger: dict, counterparty_filter: str | None = None) -> list[dict]:
    filter_key = normalize_cp_key(counterparty_filter) if counterparty_filter else ''
    grouped: dict[str, list[dict]] = {}
    display_names: dict[str, str] = {}

    for rec in (ledger.get('contracts') or {}).values():
        if not isinstance(rec, dict):
            continue
        cp = str(rec.get('counterparty') or '').strip()
        key = normalize_cp_key(cp)
        if not key or (filter_key and key != filter_key):
            continue
        grouped.setdefault(key, []).append(rec)
        display_names.setdefault(key, cp)

    reports = []
    for key in sorted(grouped, key=lambda k: display_names[k].lower()):
        recs = grouped[key]
        active_recs = [r for r in recs if r.get('status') == 'active']
        active_types = {r['agreementType'] for r in active_recs}
        handles_pd = any(r.get('handlesPersonalData') for r in active_recs)
        has_embedded_conf = any(r.get('includesConfidentiality') for r in active_recs)
        gaps: list[str] = []
        if handles_pd and 'DPA' not in active_types:
            gaps.append('missing_active_dpa_for_personal_data')
        if (active_types & {'MSA', 'SAAS', 'VENDOR', 'SOW'}) and 'NDA' not in active_types and not has_embedded_conf:
            gaps.append('missing_active_nda')
        if 'SOW' in active_types and not (active_types & {'MSA', 'VENDOR', 'SAAS'}):
            gaps.append('missing_active_msa_for_sow')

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
            'counterparty': display_names[key],
            'activeAgreementTypes': sorted(active_types),
            'handlesPersonalData': handles_pd,
            'totalAgreements': len(recs),
            'coverageGaps': gaps,
            'expiredWithSurvivingObligations': surviving_expired,
        })
    return reports


def evaluate_ledger_snapshot(ledger: dict, as_of: date) -> tuple[list[dict], list[dict], list[dict], dict]:
    alerts: list[dict] = []
    items: list[dict] = []
    for cid, rec in sorted((ledger.get('contracts') or {}).items()):
        if not isinstance(rec, dict):
            continue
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
    counts = {
        'overdue': sum(1 for a in alerts if a['urgency'] == 'overdue'),
        'critical_14d': sum(1 for a in alerts if a['urgency'] == 'critical_14d'),
        'warning_30d': sum(1 for a in alerts if a['urgency'] == 'warning_30d'),
        'upcoming_60d': sum(1 for a in alerts if a['urgency'] == 'upcoming_60d'),
        'coverageGaps': sum(len(c['coverageGaps']) for c in coverage),
    }
    return items, alerts, coverage, counts


def run_sweep(data_dir: Path, as_of: date) -> dict:
    ledger = read_ledger(data_dir)
    items, alerts, coverage, counts = evaluate_ledger_snapshot(ledger, as_of)
    coverage_gaps = [c for c in coverage if c['coverageGaps'] or c['expiredWithSurvivingObligations']]

    fingerprint_payload = {
        'alerts': [(a['id'], a['urgency'], a['actionDeadline']) for a in alerts],
        'gaps': [
            (
                c['counterparty'],
                c['coverageGaps'],
                [(x['id'], x['survivingObligations']) for x in c['expiredWithSurvivingObligations']],
            )
            for c in coverage_gaps
        ],
    }
    fingerprint = hashlib.sha256(json.dumps(fingerprint_payload, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()[:16]

    prev = ledger.get('lastSweep') or {}
    outcome = 'no_material_change' if prev.get('fingerprint') == fingerprint else 'material_change'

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
    p_up.add_argument('--includes-confidentiality', default='false')
    p_up.add_argument('--surviving', default='', help='Comma-separated surviving obligations')
    p_up.add_argument('--owner', default='Principal')
    p_up.add_argument('--source-file', default='')
    p_up.add_argument('--notes', default='')

    p_imp = sub.add_parser('import', help='Batch import a JSON array of contracts into obligations.json')
    p_imp.add_argument('--data-dir', required=True)
    p_imp.add_argument('--file', required=True)

    p_ls = sub.add_parser('list', help='List registered contracts')
    p_ls.add_argument('--data-dir', required=True)
    p_ls.add_argument('--counterparty', default=None)

    p_sw = sub.add_parser('sweep', help='Evaluate cancel-notice deadlines and coverage gaps quietly')
    p_sw.add_argument('--data-dir', required=True)
    p_sw.add_argument('--as-of', default=None, help='ISO date YYYY-MM-DD (defaults to UTC today)')

    p_vc = sub.add_parser('vendor-coverage', help='Check NDA/MSA/DPA/SOW agreement coverage per counterparty')
    p_vc.add_argument('--data-dir', required=True)
    p_vc.add_argument('--counterparty', default=None)

    args = parser.parse_args()
    data_dir = Path(args.data_dir).expanduser().resolve()
    try:
        if args.cmd == 'upsert':
            surv = [s.strip() for s in args.surviving.split(',') if s.strip()]
            entry = upsert_contract(data_dir, {
                'id': args.id, 'counterparty': args.counterparty, 'agreementType': args.agreement_type,
                'status': args.status, 'effectiveDate': args.effective_date, 'expiryDate': args.expiry_date,
                'autoRenew': parse_bool(args.auto_renew), 'noticeDays': args.notice_days,
                'handlesPersonalData': parse_bool(args.handles_personal_data),
                'includesConfidentiality': parse_bool(args.includes_confidentiality),
                'survivingObligations': surv, 'owner': args.owner, 'sourceFile': args.source_file, 'notes': args.notes,
            })
            print(json.dumps(entry, indent=2, ensure_ascii=False))
            return 0

        if args.cmd == 'import':
            imported = import_contracts(data_dir, Path(args.file))
            print(json.dumps({'importedCount': len(imported), 'ids': [e['id'] for e in imported]}, indent=2, ensure_ascii=False))
            return 0

        if args.cmd == 'list':
            ledger = read_ledger(data_dir)
            rows = list((ledger.get('contracts') or {}).values())
            if args.counterparty:
                target = normalize_cp_key(args.counterparty)
                rows = [r for r in rows if normalize_cp_key(r.get('counterparty', '')) == target]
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
