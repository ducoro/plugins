#!/usr/bin/env python3
"""Zero-dependency 3D lead priority scorer (Fit 40% + Signal 40% + Reachability 20%) and form-loop anomaly brake."""
from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import re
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


def _extract_domain(item: dict) -> str:
    dom = str(item.get('domain') or '').strip().lower()
    if dom:
        return dom
    email = str(item.get('email') or '').strip().lower()
    return email.split('@', 1)[1] if '@' in email else ''


def _fuzzy_msg_key(text: str) -> str:
    cleaned = re.sub(r'[0-9#]+', '', C.normalize_text(text))
    cleaned = re.sub(r'[^a-z\u4e00-\u9fff ]+', ' ', cleaned)
    return re.sub(r'\s+', ' ', cleaned).strip()


def _detect_form_loop(items: list[dict]) -> tuple[bool, str]:
    n = len(items)
    if n < 10:
        return False, ''
    emails = [str(x.get('email') or '').strip().lower() for x in items if str(x.get('email') or '').strip()]
    domains = [_extract_domain(x) for x in items if _extract_domain(x)]
    msgs = [_fuzzy_msg_key(str(x.get('message') or x.get('signalSummary') or '')) for x in items]
    msgs = [m for m in msgs if len(m) >= 8]

    for label, bucket in (('email', emails), ('domain', domains), ('near-identical message', msgs)):
        if not bucket:
            continue
        top_val, top_cnt = Counter(bucket).most_common(1)[0]
        if top_cnt >= 5 and (top_cnt / n) >= 0.5:
            return True, f'{top_cnt}/{n} submissions share {label} ({top_val[:60]})'
    return False, ''


def triage_leads(
    data_dir: Path, leads_file: Path, as_of: date,
    config_path: Path | None = None, *, out_path: Path | None = None, dry_run: bool = False,
) -> dict:
    cfg = C.load_config(data_dir, config_path)
    src = leads_file.expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f'Leads file not found: {src}')
    raw = json.loads(src.read_text(encoding='utf-8'))
    items = raw.get('leads') if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ValueError('Leads file must be a JSON array (or {"leads": [...]}).')
    for idx, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise ValueError(f'Lead entry #{idx} must be a JSON object.')

    form_loop, loop_reason = _detect_form_loop(items)
    blockers: list[dict] = []
    if form_loop:
        blockers.append({
            'code': 'form_loop_anomaly_detected',
            'message': f'Inbound volume spike detected ({loop_reason}). Halting automated drafting to protect sender reputation.',
        })

    prioritized, blocked_leads, dropped = [], [], []
    counter_patterns = [C.normalize_text(str(p)) for p in (cfg.get('counterPatterns') or []) if str(p).strip()]
    for idx, item in enumerate(items, start=1):
        lid = str(item.get('id') or f'lead-{idx:03d}').strip()
        fit = C.parse_decimal(item.get('fit', 0), f'{lid}.fit')
        sig = C.parse_decimal(item.get('signal', 2), f'{lid}.signal')
        reach = C.parse_decimal(item.get('reachability', 1), f'{lid}.reachability')
        for nm, val in (('fit', fit), ('signal', sig), ('reachability', reach)):
            if val < 0 or val > 10:
                raise ValueError(f'{lid}.{nm} must be in 0..10')

        sig_date = str(item.get('signalDate') or '').strip()
        sig_source = str(item.get('signalSource') or '').strip()
        ungrounded = sig > Decimal('2') and (not sig_date or not sig_source)
        if ungrounded:
            blockers.append({'code': 'ungrounded_lead_signal', 'leadId': lid, 'message': f'{lid}: signal score {sig} > 2 requires signalDate and signalSource.'})
        if sig_date:
            C.parse_iso_date(sig_date, f'{lid}.signalDate')

        notes_norm = C.normalize_text(f"{item.get('notes', '')} {item.get('company', '')} {item.get('segment', '')} {item.get('message', '')} {item.get('signalSummary', '')}")
        matched_cp = bool(item.get('matchesCounterPattern')) or any(cp in notes_norm for cp in counter_patterns)
        eff_fit = min(fit, Decimal('4')) if matched_cp else fit
        score = C.q2(eff_fit * Decimal('0.4') + sig * Decimal('0.4') + reach * Decimal('0.2'))
        tier = 'HOT' if score >= Decimal('7.5') else ('WARM' if score >= Decimal('5.5') else ('COLD_QUALIFIED' if score >= Decimal('4.0') else 'DROPPED'))

        rec = {
            'id': lid, 'company': str(item.get('company') or '').strip(), 'contact': str(item.get('contact') or '').strip(),
            'email': str(item.get('email') or '').strip().lower(), 'domain': _extract_domain(item),
            'fit': str(eff_fit), 'signal': str(sig), 'reachability': str(reach), 'score': C.fmt_dec(score),
            'tier': 'BLOCKED' if ungrounded else tier, 'ungrounded': ungrounded,
            'counterPatternCapped': matched_cp, 'signalDate': sig_date, 'signalSource': sig_source,
            'signalSummary': str(item.get('signalSummary') or item.get('message') or '').strip(),
        }
        if ungrounded:
            blocked_leads.append(rec)
        elif score >= Decimal('4.0'):
            prioritized.append(rec)
        else:
            dropped.append(rec)

    prioritized.sort(key=lambda r: (Decimal(r['score']), r['signalDate'] or '0000-00-00'), reverse=True)
    quarantined: list[dict] = []
    if form_loop:
        quarantined = prioritized + blocked_leads
        prioritized = []

    result = {
        'passed': not blockers, 'asOf': as_of.isoformat(), 'formLoopAnomaly': form_loop,
        'anomalyReason': loop_reason, 'totalCount': len(items),
        'prioritizedCount': len(prioritized), 'blockedCount': len(blocked_leads),
        'droppedCount': len(dropped), 'quarantinedCount': len(quarantined),
        'prioritizedLeads': prioritized, 'blockedLeads': blocked_leads,
        'droppedLeads': dropped, 'quarantinedLeads': quarantined, 'blockers': blockers,
    }
    if not dry_run:
        target = out_path.expanduser().resolve() if out_path is not None else (data_dir / 'leads.json')
        C.atomic_write_json(target, result)
    return result
