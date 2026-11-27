#!/usr/bin/env python3
"""Zero-dependency CRM hygiene auditor, 12-signal probability adjuster, Decimal slip-scenario engine, and quiet sweep."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_common():
    import importlib.util
    key = '_sales_pipeline_ops_sales_common'
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, SCRIPT_DIR / 'sales_common.py')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    return mod


C = _load_common()
triage_leads = C.load_sibling(SCRIPT_DIR, 'lead_triage', 'lead_triage.py').triage_leads

STAGES = (
    'Prospecting', 'Discovery', 'Qualification', 'Proposal',
    'Negotiation', 'Verbal Commit', 'Closed Won', 'Closed Lost',
)
STAGE_INDEX = {s.lower(): i for i, s in enumerate(STAGES)}
STAGE_DEFAULT_PROB = {
    'Prospecting': 10, 'Discovery': 20, 'Qualification': 35, 'Proposal': 55,
    'Negotiation': 75, 'Verbal Commit': 90, 'Closed Won': 100, 'Closed Lost': 0,
}
LATE_STAGES = frozenset({'Proposal', 'Negotiation', 'Verbal Commit'})
CLOSED_STAGES = frozenset({'Closed Won', 'Closed Lost'})
FORECAST_CATEGORIES = frozenset({'Booked', 'Commit', 'Best Case', 'Pipeline', 'Omitted'})

REQUIRED_QUAL_CHECKS = (
    'pain_and_impact', 'budget_and_pricing_fit', 'decision_maker_access',
    'decision_process_and_timeline', 'mutual_next_step', 'do_nothing_alternative',
)
VALID_QUAL_STATUSES = frozenset({'confirmed', 'assumed', 'unknown'})

SIGNAL_WEIGHTS = {
    'champion_active': 10, 'multi_threaded_3plus': 5, 'exec_sponsor_met': 10, 'mutual_close_plan': 10,
    'no_activity_14d': -10, 'champion_silent_14d': -15, 'late_new_stakeholder': -5, 'active_competitor': -10,
    'close_date_slipped_2plus': -10, 'single_threaded': -10, 'open_pricing_gap': -10, 'open_dispute_or_sla_breach': -10,
}


def read_pipeline(data_dir: Path) -> dict:
    data = C.read_json(data_dir / 'pipeline.json', {'deals': {}, 'lastSweep': None})
    if not isinstance(data.get('deals'), dict):
        raise ValueError('Corrupted pipeline.json: deals must be an object.')
    return data


def _normalize_stage(raw: str) -> str:
    low = (raw or 'Discovery').strip().lower()
    for s in STAGES:
        if s.lower() == low:
            return s
    raise ValueError(f'Unsupported stage {raw!r}; expected one of {list(STAGES)}')


def _normalize_contacts(raw_contacts: object) -> list[dict]:
    if not raw_contacts:
        return []
    if isinstance(raw_contacts, str):
        raw_contacts = [{'name': '', 'email': e.strip(), 'role': ''} for e in raw_contacts.split(',') if e.strip()]
    if not isinstance(raw_contacts, list):
        raise ValueError('contacts must be a list')
    deduped: dict[str, dict] = {}
    for c in raw_contacts:
        if not isinstance(c, dict):
            continue
        email = str(c.get('email') or '').strip().lower()
        name = str(c.get('name') or '').strip()
        key = email or name.lower()
        if key and key not in deduped:
            deduped[key] = {'name': name, 'email': email, 'role': str(c.get('role') or '').strip()}
    return list(deduped.values())


def _parse_prob(raw: object, stage: str, did: str) -> int:
    if raw is None or str(raw).strip() == '':
        return STAGE_DEFAULT_PROB[stage]
    if isinstance(raw, bool):
        raise ValueError(f'Deal {did} crmProbability must be 0..100')
    dec = C.parse_decimal(raw, f'{did}.crmProbability')
    if dec != int(dec) or not (0 <= int(dec) <= 100):
        raise ValueError(f'Deal {did} crmProbability must be an integer 0..100')
    return int(dec)


def _build_deal_entry(rec: dict, default_currency: str, existing: dict | None = None) -> dict:
    base = dict(existing) if isinstance(existing, dict) else {}
    for k, v in rec.items():
        if v is not None and (not isinstance(v, str) or v != '' or k not in base):
            base[k] = v

    did = str(base.get('id') or '').strip()
    if not did:
        raise ValueError('Deal id is required')
    account = str(base.get('account') or '').strip()
    if not account:
        raise ValueError(f'Deal {did} requires account')
    stage = _normalize_stage(str(base.get('stage') or 'Discovery'))
    fc = str(base.get('forecastCategory') or '').strip()
    if not fc:
        fc = 'Booked' if stage == 'Closed Won' else ('Omitted' if stage == 'Closed Lost' else ('Commit' if stage == 'Verbal Commit' else ('Best Case' if stage == 'Negotiation' else 'Pipeline')))
    if fc not in FORECAST_CATEGORIES:
        raise ValueError(f'Invalid forecastCategory {fc!r} for {did}')

    raw_amt = base.get('amount')
    amt = Decimal('0') if (raw_amt is None or str(raw_amt).strip() == '') else C.parse_decimal(raw_amt, f'{did}.amount')
    if amt < 0:
        raise ValueError(f'Deal {did} amount cannot be negative')
    crm_prob = _parse_prob(base.get('crmProbability'), stage, did)

    dates = {}
    for df in ('closeDate', 'closeDateUpdatedAt', 'createdDate', 'lastActivityDate', 'nextStepUpdatedAt', 'stageEnteredDate', 'renewalNoticeDeadline'):
        val = str(base.get(df) or '').strip()
        if val:
            C.parse_iso_date(val, f'{did}.{df}')
        dates[df] = val

    raw_sigs = base.get('signals') or []
    if isinstance(raw_sigs, str):
        raw_sigs = [s.strip() for s in raw_sigs.split(',') if s.strip()]
    sigs = sorted({str(s).strip() for s in raw_sigs if str(s).strip()})

    qual = base.get('qualificationChecklist') if isinstance(base.get('qualificationChecklist'), dict) else {}
    return {
        'id': did, 'name': str(base.get('name') or f'{account} Opportunity').strip(),
        'account': account, 'accountDomain': str(base.get('accountDomain') or '').strip().lower(),
        'stage': stage, 'forecastCategory': fc, 'amount': C.fmt_dec(amt),
        'currency': str(base.get('currency') or default_currency).strip().upper(),
        'crmProbability': crm_prob, **dates,
        'nextStep': str(base.get('nextStep') or '').strip(),
        'contacts': _normalize_contacts(base.get('contacts')),
        'signals': sigs, 'qualificationChecklist': qual,
        'hasVerifiedQuote': C.parse_bool(base.get('hasVerifiedQuote', False)),
        'owner': str(base.get('owner') or 'Principal').strip(),
        'notes': str(base.get('notes') or '').strip(), 'updatedAt': C.utc_now(),
    }


def upsert_deal(data_dir: Path, record: dict, config_path: Path | None = None) -> dict:
    cfg = C.load_config(data_dir, config_path)
    pl = read_pipeline(data_dir)
    did = str(record.get('id') or '').strip()
    entry = _build_deal_entry(record, cfg['currency'], existing=pl['deals'].get(did))
    pl['deals'][entry['id']] = entry
    C.atomic_write_json(data_dir / 'pipeline.json', pl)
    return entry


def import_deals(data_dir: Path, file_path: Path, config_path: Path | None = None) -> list[dict]:
    cfg = C.load_config(data_dir, config_path)
    src = file_path.expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f'Pipeline import file not found: {src}')
    if src.suffix.lower() == '.csv':
        with src.open('r', encoding='utf-8-sig', newline='') as fh:
            records = [dict(row) for row in csv.DictReader(fh)]
    else:
        raw = json.loads(src.read_text(encoding='utf-8'))
        records = raw.get('deals') if isinstance(raw, dict) else raw
        if isinstance(records, dict):
            records = list(records.values())
    if not isinstance(records, list):
        raise ValueError('Import file must be a CSV or JSON array of deal objects.')
    pl = read_pipeline(data_dir)
    imported = []
    for rec in records:
        if not isinstance(rec, dict):
            raise ValueError('Each deal entry must be an object.')
        entry = _build_deal_entry(rec, cfg['currency'], existing=pl['deals'].get(str(rec.get('id') or '').strip()))
        pl['deals'][entry['id']] = entry
        imported.append(entry)
    C.atomic_write_json(data_dir / 'pipeline.json', pl)
    return imported


def compute_adjusted_probability(deal: dict, active_signals: list[str]) -> tuple[int, list[dict], list[str]]:
    if deal['stage'] == 'Closed Won':
        return 100, [], []
    if deal['stage'] == 'Closed Lost':
        return 0, [], []
    sig_set = set(active_signals)
    # Resolve mutually exclusive pairs conservatively (risk signal takes precedence)
    if 'champion_silent_14d' in sig_set:
        sig_set.discard('champion_active')
    if 'single_threaded' in sig_set:
        sig_set.discard('multi_threaded_3plus')
    prob = int(deal.get('crmProbability', STAGE_DEFAULT_PROB[deal['stage']]))
    applied, unknown = [], []
    for sig in sorted(sig_set):
        if sig in SIGNAL_WEIGHTS:
            delta = SIGNAL_WEIGHTS[sig]
            prob += delta
            applied.append({'signal': sig, 'delta': delta})
        else:
            unknown.append(sig)
    return max(5, min(95, prob)), applied, unknown


def audit_single_deal(deal: dict, cfg: dict, as_of: date) -> dict:
    flags: list[str] = []
    derived_signals = list(deal.get('signals') or [])
    is_open = deal['stage'] not in CLOSED_STAGES
    amt = Decimal(deal['amount'])
    multi_min = C.parse_decimal(cfg.get('multiThreadMinAmount', '15000'), 'multiThreadMinAmount')

    if is_open:
        if amt <= 0:
            flags.append('missing_or_zero_amount')
        if deal.get('closeDate'):
            close_dt = C.parse_iso_date(deal['closeDate'], 'closeDate')
            if close_dt < as_of:
                flags.append('past_close_date')
            elif deal.get('createdDate'):
                age = (as_of - C.parse_iso_date(deal['createdDate'], 'createdDate')).days
                cd_upd = deal.get('closeDateUpdatedAt') or deal.get('createdDate')
                cd_age = (as_of - C.parse_iso_date(cd_upd, 'closeDateUpdatedAt')).days
                if age > int(cfg.get('staleCloseDateAgeDays', 30)) and cd_age > int(cfg.get('staleCloseDateAgeDays', 30)) and deal.get('closeDateUpdatedAt') in ('', deal.get('createdDate')):
                    if not deal.get('lastActivityDate') or (as_of - C.parse_iso_date(deal['lastActivityDate'], 'lastActivityDate')).days >= int(cfg.get('inactiveDays', 14)):
                        flags.append('stale_close_date')
        else:
            flags.append('missing_close_date')

        if not deal.get('nextStep'):
            flags.append('missing_next_step')
        elif deal.get('nextStepUpdatedAt') and (as_of - C.parse_iso_date(deal['nextStepUpdatedAt'], 'nextStepUpdatedAt')).days >= int(cfg.get('staleNextStepDays', 14)):
            flags.append('stale_next_step')

        if deal.get('lastActivityDate'):
            if (as_of - C.parse_iso_date(deal['lastActivityDate'], 'lastActivityDate')).days >= int(cfg.get('inactiveDays', 14)):
                flags.append('inactive_14d')
                derived_signals.append('no_activity_14d')
        else:
            flags.append('no_activity_logged')
            derived_signals.append('no_activity_14d')

        if deal.get('stageEnteredDate') and (as_of - C.parse_iso_date(deal['stageEnteredDate'], 'stageEnteredDate')).days > 2 * int(cfg.get('medianStageDays', 21)):
            flags.append('stage_aged_stuck')

        contacts = deal.get('contacts') or []
        if len(contacts) == 0 or (len(contacts) == 1 and amt >= multi_min):
            flags.append('single_threaded')
            derived_signals.append('single_threaded')
        elif len(contacts) >= 3:
            derived_signals.append('multi_threaded_3plus')

        qual = deal.get('qualificationChecklist') or {}
        if qual and C.validate_checklist(qual, REQUIRED_QUAL_CHECKS, VALID_QUAL_STATUSES, 'invalid_qualification_checklist', 'qualificationChecklist'):
            flags.append('invalid_qualification_checklist')
        confirmed_cnt = sum(
            1 for k in REQUIRED_QUAL_CHECKS
            if isinstance(qual.get(k), dict) and qual[k].get('status') == 'confirmed' and str(qual[k].get('note') or '').strip()
        )
        if deal['stage'] in LATE_STAGES:
            if not deal.get('hasVerifiedQuote'):
                flags.append('stage_ahead_of_evidence')
            elif confirmed_cnt < 2:
                flags.append('incomplete_qualification')

    renewal_days = None
    if deal.get('renewalNoticeDeadline') and deal['stage'] != 'Closed Lost':
        renewal_days = (C.parse_iso_date(deal['renewalNoticeDeadline'], 'renewalNoticeDeadline') - as_of).days
        if renewal_days <= int(cfg.get('renewalRadarDays', 45)):
            flags.append('renewal_window_45d')

    adj_prob, adjustments, unknown_sigs = compute_adjusted_probability(deal, derived_signals)
    if not is_open:
        health = 'RED' if 'renewal_window_45d' in flags else 'CLOSED'
    else:
        critical_flags = {'missing_or_zero_amount', 'past_close_date', 'stage_ahead_of_evidence', 'renewal_window_45d'}
        if any(f in critical_flags for f in flags) or (adj_prob <= 25 and deal['forecastCategory'] == 'Commit'):
            health = 'RED'
        elif flags:
            health = 'YELLOW'
        else:
            health = 'GREEN'

    return {
        **deal, 'hygieneFlags': flags, 'health': health,
        'stageReality': 'ahead_of_evidence' if 'stage_ahead_of_evidence' in flags else 'matches_reality',
        'adjustedProbability': adj_prob, 'probabilityAdjustments': adjustments,
        'unknownSignals': unknown_sigs, 'renewalDaysLeft': renewal_days,
    }


def evaluate_pipeline_snapshot(pipeline: dict, cfg: dict, as_of: date) -> dict:
    audited = [audit_single_deal(rec, cfg, as_of) for _, rec in sorted((pipeline.get('deals') or {}).items()) if isinstance(rec, dict)]
    tier_order = {'RED': 0, 'YELLOW': 1, 'GREEN': 2, 'CLOSED': 3}
    audited.sort(key=lambda d: (1 if d['stage'] in CLOSED_STAGES else 0, tier_order.get(d['health'], 9), -Decimal(d['amount']), d['id']))

    open_deals = [d for d in audited if d['stage'] not in CLOSED_STAGES]
    currencies = sorted({d['currency'] for d in audited if d.get('currency')})
    booked = sum((Decimal(d['amount']) for d in audited if d['stage'] == 'Closed Won'), Decimal('0'))
    commit_open = sum((Decimal(d['amount']) for d in open_deals if d['forecastCategory'] == 'Commit'), Decimal('0'))
    best_open = sum((Decimal(d['amount']) for d in open_deals if d['forecastCategory'] == 'Best Case'), Decimal('0'))
    open_total = sum((Decimal(d['amount']) for d in open_deals), Decimal('0'))
    weighted_open = sum((Decimal(d['amount']) * Decimal(d['adjustedProbability']) / Decimal('100') for d in open_deals), Decimal('0'))

    quota = C.parse_decimal(cfg.get('quarterlyQuota', '0'), 'quarterlyQuota')
    commit_total = booked + commit_open
    gap_to_quota = max(Decimal('0'), quota - booked)
    coverage_ratio = C.fmt_dec(open_total / gap_to_quota) if gap_to_quota > 0 else 'N/A'

    hygiene_counts = Counter(f for d in audited for f in d['hygieneFlags'])
    stalled_unique = sum(1 for d in open_deals if {'inactive_14d', 'stage_aged_stuck'} & set(d['hygieneFlags']))
    renewal_alerts = [
        {'id': d['id'], 'account': d['account'], 'name': d['name'], 'renewalNoticeDeadline': d['renewalNoticeDeadline'], 'daysLeft': d['renewalDaysLeft'], 'amount': d['amount']}
        for d in audited if 'renewal_window_45d' in d['hygieneFlags']
    ]
    return {
        'asOf': as_of.isoformat(), 'currency': cfg['currency'], 'mixedCurrencies': len(currencies) > 1,
        'currenciesPresent': currencies,
        'summary': {
            'totalDeals': len(audited), 'openDeals': len(open_deals),
            'redDeals': sum(1 for d in open_deals if d['health'] == 'RED'),
            'yellowDeals': sum(1 for d in open_deals if d['health'] == 'YELLOW'),
            'stalledCount': stalled_unique, 'hygieneIssueCount': sum(hygiene_counts.values()),
            'renewalAlertCount': len(renewal_alerts), 'quota': C.fmt_dec(quota), 'booked': C.fmt_dec(booked),
            'commitTotal': C.fmt_dec(commit_total), 'bestCaseTotal': C.fmt_dec(commit_total + best_open),
            'openPipelineTotal': C.fmt_dec(open_total), 'weightedOpenPipeline': C.fmt_dec(weighted_open),
            'gapToQuota': C.fmt_dec(gap_to_quota), 'coverageRatio': coverage_ratio,
        },
        'hygieneCounts': dict(sorted(hygiene_counts.items())), 'renewalAlerts': renewal_alerts, 'deals': audited,
    }


def run_sweep(data_dir: Path, as_of: date, config_path: Path | None = None) -> dict:
    cfg = C.load_config(data_dir, config_path)
    pl = read_pipeline(data_dir)
    snap = evaluate_pipeline_snapshot(pl, cfg, as_of)
    fp_payload = {
        'deals': [(d['id'], d['stage'], d['amount'], d['closeDate'], d['health'], d['hygieneFlags'], d['adjustedProbability'], d['renewalDaysLeft']) for d in snap['deals']],
        'commitTotal': snap['summary']['commitTotal'], 'bestCaseTotal': snap['summary']['bestCaseTotal'],
    }
    fp = hashlib.sha256(json.dumps(fp_payload, sort_keys=True).encode('utf-8')).hexdigest()[:16]
    outcome = 'no_material_change' if (pl.get('lastSweep') or {}).get('fingerprint') == fp else 'material_change'
    result = {**snap, 'sweptAt': C.utc_now(), 'fingerprint': fp, 'outcome': outcome}
    pl['lastSweep'] = result
    C.atomic_write_json(data_dir / 'pipeline.json', pl)
    C.append_jsonl(data_dir / 'pulse-history.jsonl', {
        'timestamp': result['sweptAt'], 'asOf': result['asOf'], 'outcome': outcome,
        'openDealCount': snap['summary']['openDeals'], 'hygieneIssueCount': snap['summary']['hygieneIssueCount'],
        'stalledCount': snap['summary']['stalledCount'], 'renewalAlertCount': snap['summary']['renewalAlertCount'],
        'commitTotal': snap['summary']['commitTotal'],
    })
    return result


def run_slip_scenario(
    data_dir: Path, deal_id: str, scenario: str, as_of: date,
    revised_amount: str | None = None, quota_override: str | None = None, config_path: Path | None = None,
) -> dict:
    if scenario not in ('slip', 'shrink', 'lost'):
        raise ValueError('scenario must be slip, shrink, or lost')
    cfg = C.load_config(data_dir, config_path)
    if quota_override is not None:
        cfg['quarterlyQuota'] = str(C.parse_decimal(quota_override, 'quota'))
    pl = read_pipeline(data_dir)
    if deal_id not in pl['deals']:
        raise ValueError(f'Deal not found: {deal_id}')
    if pl['deals'][deal_id]['stage'] in CLOSED_STAGES:
        raise ValueError(f'Cannot run slip-scenario on already closed deal {deal_id} ({pl["deals"][deal_id]["stage"]}).')
    before_snap = evaluate_pipeline_snapshot(pl, cfg, as_of)

    sim_pl = json.loads(json.dumps(pl))
    target = sim_pl['deals'][deal_id]
    orig_amt = Decimal(target['amount'])
    if scenario == 'shrink':
        if revised_amount is None:
            raise ValueError('--revised-amount is required when --scenario shrink')
        rev_dec = C.parse_decimal(revised_amount, 'revised-amount')
        if rev_dec < 0 or rev_dec > orig_amt:
            raise ValueError('revised-amount must be between 0 and current deal amount')
        target['amount'] = C.fmt_dec(rev_dec)
    elif scenario == 'lost':
        target['stage'], target['forecastCategory'] = 'Closed Lost', 'Omitted'
    else:
        del sim_pl['deals'][deal_id]

    after_snap = evaluate_pipeline_snapshot(sim_pl, cfg, as_of)
    commit_delta = Decimal(after_snap['summary']['commitTotal']) - Decimal(before_snap['summary']['commitTotal'])
    shortfall = max(Decimal('0'), Decimal(before_snap['summary']['quota']) - Decimal(after_snap['summary']['commitTotal']))

    substitutes = []
    for d in after_snap['deals']:
        if d['id'] == deal_id or d['stage'] in CLOSED_STAGES or d['forecastCategory'] == 'Commit':
            continue
        if {'inactive_14d', 'no_activity_logged', 'stage_ahead_of_evidence', 'past_close_date'} & set(d['hygieneFlags']):
            continue
        if not d.get('closeDate') or d['stage'] not in LATE_STAGES:
            continue
        days_to_close = (C.parse_iso_date(d['closeDate'], 'closeDate') - as_of).days
        stages_needed = STAGE_INDEX['closed won'] - STAGE_INDEX[d['stage'].lower()]
        if days_to_close < 0 or (days_to_close < 14 and stages_needed > 1):
            continue
        substitutes.append({'id': d['id'], 'account': d['account'], 'name': d['name'], 'stage': d['stage'], 'amount': d['amount'], 'adjustedProbability': d['adjustedProbability']})

    backfill_total = sum((Decimal(s['amount']) for s in substitutes), Decimal('0'))
    verdict = 'on_plan' if shortfall == 0 else ('recoverable_with_substitutes' if backfill_total >= shortfall else 'unrecoverable_without_new_pipeline')
    return {
        'dealId': deal_id, 'scenario': scenario, 'asOf': as_of.isoformat(), 'currency': cfg['currency'],
        'before': before_snap['summary'], 'after': after_snap['summary'],
        'commitDelta': C.fmt_dec(commit_delta), 'commitShortfallToQuota': C.fmt_dec(shortfall),
        'verdict': verdict, 'substituteCandidates': substitutes, 'realisticBackfillTotal': C.fmt_dec(backfill_total),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description='Sales pipeline hygiene audit, slip scenarios, and lead 3D triage.')
    sub = parser.add_subparsers(dest='cmd', required=True)
    for name, opts in (
        ('import', (('--data-dir', True), ('--file', True), ('--config', False))),
        ('list', (('--data-dir', True),)),
        ('sweep', (('--data-dir', True), ('--as-of', False), ('--config', False))),
        ('triage-leads', (('--data-dir', True), ('--file', True), ('--as-of', False), ('--config', False), ('--out', False))),
    ):
        sp = sub.add_parser(name)
        for flag, req in opts:
            sp.add_argument(flag, required=req, default=None)
        if name == 'triage-leads':
            sp.add_argument('--dry-run', action='store_true')

    p_up = sub.add_parser('upsert')
    p_up.add_argument('--data-dir', required=True)
    p_up.add_argument('--id', required=True)
    for flag in ('--account', '--name', '--account-domain', '--stage', '--forecast-category', '--amount', '--currency', '--crm-probability', '--close-date', '--last-activity-date', '--next-step', '--next-step-updated-at', '--stage-entered-date', '--renewal-notice-deadline', '--contacts', '--signals', '--has-verified-quote', '--owner', '--notes', '--config'):
        p_up.add_argument(flag, default=None)

    p_sl = sub.add_parser('slip-scenario')
    p_sl.add_argument('--data-dir', required=True)
    p_sl.add_argument('--deal-id', required=True)
    p_sl.add_argument('--scenario', required=True, choices=('slip', 'shrink', 'lost'))
    for flag in ('--revised-amount', '--quota', '--as-of', '--config'):
        p_sl.add_argument(flag, default=None)

    args = parser.parse_args()
    ddir = Path(args.data_dir).expanduser().resolve()
    try:
        cfg_p = Path(args.config) if getattr(args, 'config', None) else None
        if args.cmd == 'import':
            rows = import_deals(ddir, Path(args.file), cfg_p)
            print(json.dumps({'importedCount': len(rows), 'ids': [r['id'] for r in rows]}, indent=2, ensure_ascii=False))
            return 0
        if args.cmd == 'upsert':
            rec = {
                'id': args.id, 'account': args.account, 'name': args.name, 'accountDomain': args.account_domain,
                'stage': args.stage, 'forecastCategory': args.forecast_category, 'amount': args.amount,
                'currency': args.currency, 'crmProbability': args.crm_probability, 'closeDate': args.close_date,
                'lastActivityDate': args.last_activity_date, 'nextStep': args.next_step, 'nextStepUpdatedAt': args.next_step_updated_at,
                'stageEnteredDate': args.stage_entered_date, 'renewalNoticeDeadline': args.renewal_notice_deadline,
                'contacts': args.contacts, 'signals': args.signals, 'hasVerifiedQuote': args.has_verified_quote,
                'owner': args.owner, 'notes': args.notes,
            }
            print(json.dumps(upsert_deal(ddir, rec, cfg_p), indent=2, ensure_ascii=False))
            return 0
        if args.cmd == 'list':
            rows = sorted(read_pipeline(ddir)['deals'].values(), key=lambda x: x['id'])
            print(json.dumps({'count': len(rows), 'deals': rows}, indent=2, ensure_ascii=False))
            return 0
        as_of = C.parse_iso_date(args.as_of, 'as-of') if args.as_of else datetime.now(timezone.utc).date()
        if args.cmd == 'sweep':
            print(json.dumps(run_sweep(ddir, as_of, cfg_p), indent=2, ensure_ascii=False))
            return 0
        if args.cmd == 'slip-scenario':
            print(json.dumps(run_slip_scenario(ddir, args.deal_id, args.scenario, as_of, args.revised_amount, args.quota, cfg_p), indent=2, ensure_ascii=False))
            return 0
        res = triage_leads(ddir, Path(args.file), as_of, cfg_p, out_path=Path(args.out) if args.out else None, dry_run=args.dry_run)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res['passed'] else 1
    except (OSError, ValueError) as err:
        print(json.dumps({'error': str(err)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
