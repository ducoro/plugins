#!/usr/bin/env python3
"""Zero-dependency Decimal quote/RFP pricing engine, MISSING_RATE & Go/No-Go gate, client-safe exporter, and win/loss comparable ledger."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
from decimal import Decimal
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

REQUIRED_QUOTE_CHECKS = (
    'no_invented_rates', 'not_included_present', 'assumptions_customer_visible',
    'deposit_meets_baseline', 'validity_date_set', 'internal_risk_separated', 'comparable_anchored',
)
REQUIRED_GONOGO_CHECKS = (
    'eligibility_met', 'mandatory_qualifications_met', 'compliance_mechanics_feasible',
    'delivery_capacity_confirmed', 'fit_and_win_odds_justified',
)
HARD_DISQUALIFIER_CHECKS = ('eligibility_met', 'mandatory_qualifications_met')
VALID_CHECK_STATUSES = frozenset({'pass', 'flag', 'fail'})
VALID_OUTCOMES = frozenset({'won', 'lost', 'no_response'})
COMMERCIAL_EXCEPTION_CODES = frozenset({'deposit_below_baseline', 'discount_exceeds_limit'})


def _md_cell(text: str) -> str:
    return str(text or '').replace('|', '\\|').replace('\r', ' ').replace('\n', ' ').strip()


def get_comparable_stats(data_dir: Path, category: str | None = None, currency: str | None = None) -> dict:
    rows = C.read_jsonl(data_dir / 'win-loss.jsonl')
    if category:
        cat_low = category.strip().lower()
        rows = [r for r in rows if str(r.get('category') or '').strip().lower() == cat_low]
    if currency:
        cur_up = currency.strip().upper()
        rows = [r for r in rows if str(r.get('currency') or 'USD').strip().upper() == cur_up]
    won = [r for r in rows if r.get('outcome') == 'won']
    lost = [r for r in rows if r.get('outcome') == 'lost']
    won_prices = [C.parse_decimal(r['finalPrice'], 'finalPrice') for r in won if r.get('finalPrice')]
    comp_prices = [C.parse_decimal(r['competitorPrice'], 'competitorPrice') for r in lost if r.get('competitorPrice')]
    win_rate = C.fmt_dec(Decimal(len(won)) * Decimal('100') / Decimal(len(won) + len(lost))) if (won or lost) else None
    return {
        'category': category or 'all', 'currency': (currency or 'all').upper() if currency else 'all',
        'totalRecords': len(rows), 'wonCount': len(won), 'lostCount': len(lost),
        'noResponseCount': sum(1 for r in rows if r.get('outcome') == 'no_response'),
        'winRatePct': win_rate,
        'avgWonPrice': C.fmt_dec(sum(won_prices) / Decimal(len(won_prices))) if won_prices else None,
        'avgLostCompetitorPrice': C.fmt_dec(sum(comp_prices) / Decimal(len(comp_prices))) if comp_prices else None,
        'recent': rows[-10:][::-1],
    }


def render_client_markdown(draft: dict, eval_res: dict) -> str:
    """Render sanitized client-facing quote Markdown — strictly excluding internalRiskNotes, costUnit, and margin."""
    cur = eval_res['currency']
    p = eval_res['pricing']
    lines = [
        f"# Commercial Proposal — {draft.get('title', '')}", '',
        f"- **Quote ID**: {eval_res['quoteId']}",
        f"- **Prepared For**: {draft.get('account', '')}",
        f"- **Valid Until**: {draft.get('validUntil', '')}",
        f"- **Payment Terms**: {draft.get('paymentTerms', 'Net 30')} ({p['depositPct']}% deposit: {cur} {p['depositAmount']})",
        '', '## Scope & Pricing Breakdown', '',
        '| Item | Qty | Unit Price | Line Total |',
        '| --- | ---: | ---: | ---: |',
    ]
    for ln in eval_res['lineBreakdown']:
        lines.append(f"| {_md_cell(ln['description'])} | {_md_cell(ln['qty'])} | {cur} {_md_cell(ln['unitPrice'])} | {cur} {_md_cell(ln['lineTotal'])} |")
    lines.extend([
        '',
        f"- **Subtotal**: {cur} {p['subtotal']}",
        f"- **Discount ({p['discountPct']}%)**: -{cur} {p['discountAmount']}",
        f"- **Net Before Tax**: {cur} {p['netBeforeTax']}",
        f"- **Tax ({p['taxRatePct']}%{' inclusive' if p['taxInclusive'] else ' exclusive'})**: {cur} {p['taxAmount']}",
        f"- **Grand Total**: **{cur} {p['grandTotal']}**",
        f"- **Deposit Due ({p['depositPct']}%)**: {cur} {p['depositAmount']} · **Balance**: {cur} {p['balanceDue']}",
        '', '## Explicitly Not Included (Out of Scope)', '',
    ])
    for item in draft.get('notIncluded') or []:
        lines.append(f'- {item}')
    lines.extend(['', '## Commercial Assumptions & Change-Order Terms', ''])
    for item in draft.get('customerVisibleAssumptions') or []:
        lines.append(f'- {item}')
    lines.append('')
    return '\n'.join(lines)


def evaluate_quote(
    data_dir: Path, draft: dict, *,
    config_path: Path | None = None, client_out: Path | None = None, as_of: date | None = None,
) -> dict:
    cfg = C.load_config(data_dir, config_path)
    blockers: list[dict] = []
    warnings: list[dict] = []
    ref_date = as_of or datetime.now(timezone.utc).date()

    quote_id = str(draft.get('quoteId') or '').strip()
    title = str(draft.get('title') or '').strip()
    account = str(draft.get('account') or '').strip()
    valid_until = str(draft.get('validUntil') or '').strip()
    currency = str(draft.get('currency') or cfg['currency']).strip().upper()
    category = str(draft.get('category') or 'general').strip()

    for fname, val in (('quoteId', quote_id), ('title', title), ('account', account)):
        if not val:
            blockers.append({'code': 'missing_required_field', 'message': f'Quote draft requires non-empty {fname}.'})

    # Evaluate RFP 5-item Go/No-Go first so disqualified NO-BID drafts short-circuit cleanly without requiring dummy pricing lines
    is_rfp = C.parse_bool(draft.get('isRfp', False))
    gonogo_verdict = 'N/A'
    if is_rfp or draft.get('goNoGoChecklist') is not None:
        g_errs = C.validate_checklist(draft.get('goNoGoChecklist'), REQUIRED_GONOGO_CHECKS, VALID_CHECK_STATUSES, 'incomplete_gonogo_checklist', 'goNoGoChecklist')
        blockers.extend(g_errs)
        if not g_errs:
            g_tbl = draft['goNoGoChecklist']
            hard_fails = [k for k in HARD_DISQUALIFIER_CHECKS if g_tbl[k]['status'] == 'fail']
            any_fails = [k for k in REQUIRED_GONOGO_CHECKS if g_tbl[k]['status'] == 'fail']
            any_flags = [k for k in REQUIRED_GONOGO_CHECKS if g_tbl[k]['status'] == 'flag']
            if hard_fails:
                gonogo_verdict = 'NO-BID'
                blockers.append({'code': 'rfp_no_bid_disqualified', 'message': f'Hard RFP disqualifier failed: {", ".join(hard_fails)}. Stop drafting (NO-BID).'})
            elif any_fails or any_flags:
                gonogo_verdict = 'CONDITIONAL_GO'
            else:
                gonogo_verdict = 'GO'

    rfp_no_bid = gonogo_verdict == 'NO-BID'
    if not rfp_no_bid:
        if not valid_until:
            blockers.append({'code': 'invalid_valid_until', 'message': 'Quote draft requires validUntil (YYYY-MM-DD).'})
        else:
            try:
                vu_dt = C.parse_iso_date(valid_until, 'validUntil')
                if vu_dt < ref_date:
                    blockers.append({'code': 'invalid_valid_until', 'message': f'validUntil ({valid_until}) is already expired as of {ref_date.isoformat()}.'})
            except ValueError as err:
                blockers.append({'code': 'invalid_valid_until', 'message': str(err)})

        not_inc = [str(x).strip() for x in (draft.get('notIncluded') or []) if str(x).strip()]
        if not not_inc:
            blockers.append({'code': 'missing_not_included', 'message': 'Quote must include at least one explicit notIncluded scope exclusion.'})
        assumptions = [str(x).strip() for x in (draft.get('customerVisibleAssumptions') or []) if str(x).strip()]
        if not assumptions:
            blockers.append({'code': 'missing_customer_assumptions', 'message': 'Quote must state customerVisibleAssumptions explicitly.'})

    raw_lines = draft.get('lines')
    if not isinstance(raw_lines, list) or (not raw_lines and not rfp_no_bid):
        if not rfp_no_bid:
            blockers.append({'code': 'empty_line_items', 'message': 'Quote must contain at least one pricing line item.'})
        raw_lines = []

    rate_card = cfg.get('rateCard') if isinstance(cfg.get('rateCard'), dict) else {}
    subtotal = Decimal('0')
    total_cost = Decimal('0')
    has_cost = False
    line_breakdown: list[dict] = []
    missing_rates: list[str] = []

    for idx, ln in enumerate(raw_lines, start=1):
        if not isinstance(ln, dict):
            blockers.append({'code': 'empty_line_items', 'message': f'lines[{idx - 1}] must be an object.'})
            continue
        desc = str(ln.get('description') or f'Line {idx}').strip()
        sku = str(ln.get('sku') or '').strip()
        qty_ok = True
        qty = Decimal('0')
        try:
            qty = C.parse_decimal(ln.get('qty'), f'lines[{idx}].qty')
            if qty <= 0:
                raise ValueError('qty must be > 0')
        except ValueError:
            qty_ok = False
            blockers.append({'code': 'invalid_quantity', 'line': idx, 'message': f'Line {idx} ({desc}) has missing or non-positive qty.'})

        raw_price = ln.get('unitPrice')
        rate_missing = raw_price is None or str(raw_price).strip().upper() in ('', 'MISSING_RATE', 'TBD')
        unit_price: Decimal | None = None
        if not rate_missing:
            try:
                up = C.parse_decimal(raw_price, f'lines[{idx}].unitPrice')
                if up <= 0:
                    raise ValueError('unitPrice must be > 0')
                unit_price = up
            except ValueError:
                rate_missing = True

        if rate_missing:
            missing_rates.append(desc)
            if not rfp_no_bid:
                blockers.append({'code': 'missing_unit_rate', 'line': idx, 'message': f'Line {idx} ({desc}) has MISSING_RATE; principal must supply unitPrice (never fabricate).'})
            line_breakdown.append({'sku': sku, 'description': desc, 'qty': str(qty) if qty_ok else str(ln.get('qty') or '—'), 'unitPrice': 'MISSING_RATE', 'lineTotal': 'TBD', 'missingRate': True})
            continue

        if not qty_ok or unit_price is None:
            continue
        line_total = C.q2(qty * unit_price)
        subtotal += line_total
        line_breakdown.append({'sku': sku, 'description': desc, 'qty': str(qty), 'unitPrice': C.fmt_dec(unit_price), 'lineTotal': C.fmt_dec(line_total), 'missingRate': False})

        if sku and sku in rate_card:
            rc_price = C.parse_decimal(rate_card[sku], f'rateCard.{sku}')
            if rc_price > 0 and abs(unit_price - rc_price) / rc_price > Decimal('0.15'):
                var_pct = C.fmt_dec(abs(unit_price - rc_price) * Decimal('100') / rc_price)
                warnings.append({'code': 'rate_variance_exceeded', 'message': f'{desc} ({C.fmt_dec(unit_price)}) deviates {var_pct}% from rateCard.{sku} ({C.fmt_dec(rc_price)}).'})

        if ln.get('costUnit') is not None and str(ln.get('costUnit')).strip() != '':
            cu = C.parse_decimal(ln['costUnit'], f'lines[{idx}].costUnit')
            if cu < 0:
                raise ValueError(f'lines[{idx}].costUnit cannot be negative')
            has_cost = True
            total_cost += C.q2(qty * cu)

    discount_pct = C.parse_decimal(draft.get('discountPct', '0'), 'discountPct')
    tax_rate_pct = C.parse_decimal(draft.get('taxRatePct', cfg.get('defaultTaxRatePct', '0')), 'taxRatePct')
    tax_inclusive = C.parse_bool(draft.get('taxInclusive', cfg.get('taxInclusive', False)))
    deposit_pct = C.parse_decimal(draft.get('depositPct', cfg.get('standardDepositPct', '30')), 'depositPct')
    for nm, v in (('discountPct', discount_pct), ('taxRatePct', tax_rate_pct), ('depositPct', deposit_pct)):
        if not (Decimal('0') <= v <= Decimal('100')):
            raise ValueError(f'{nm} must be 0..100')

    discount_amt = C.q2(subtotal * discount_pct / Decimal('100'))
    after_discount = subtotal - discount_amt
    if tax_inclusive and tax_rate_pct > 0:
        grand_total = after_discount
        net_before_tax = C.q2(grand_total / (Decimal('1') + tax_rate_pct / Decimal('100')))
        tax_amt = grand_total - net_before_tax
    else:
        net_before_tax = after_discount
        tax_amt = C.q2(net_before_tax * tax_rate_pct / Decimal('100'))
        grand_total = net_before_tax + tax_amt

    deposit_amt = C.q2(grand_total * deposit_pct / Decimal('100'))
    balance_due = grand_total - deposit_amt
    est_margin_pct = C.fmt_dec((net_before_tax - total_cost) * Decimal('100') / net_before_tax) if (has_cost and net_before_tax > 0) else None

    std_deposit = C.parse_decimal(cfg.get('standardDepositPct', '30'), 'standardDepositPct')
    max_discount = C.parse_decimal(cfg.get('maxAutoDiscountPct', '10'), 'maxAutoDiscountPct')
    if not rfp_no_bid:
        if deposit_pct < std_deposit:
            blockers.append({'code': 'deposit_below_baseline', 'message': f'Deposit {C.fmt_dec(deposit_pct)}% is below standard baseline {C.fmt_dec(std_deposit)}%.'})
        if discount_pct > max_discount:
            blockers.append({'code': 'discount_exceeds_limit', 'message': f'Discount {C.fmt_dec(discount_pct)}% exceeds maxAutoDiscountPct {C.fmt_dec(max_discount)}%.'})

    qc_statuses: set[str] = set()
    if not rfp_no_bid or draft.get('quoteChecklist') is not None:
        qc_errs = C.validate_checklist(draft.get('quoteChecklist'), REQUIRED_QUOTE_CHECKS, VALID_CHECK_STATUSES, 'incomplete_quote_checklist', 'quoteChecklist')
        blockers.extend(qc_errs)
        if not qc_errs:
            qc_tbl = draft['quoteChecklist']
            qc_statuses = {qc_tbl[k]['status'] for k in REQUIRED_QUOTE_CHECKS}
            failed_qc = [k for k in REQUIRED_QUOTE_CHECKS if qc_tbl[k]['status'] == 'fail']
            if failed_qc and not rfp_no_bid:
                blockers.append({'code': 'quote_checklist_failed', 'message': f'quoteChecklist has fail item(s): {", ".join(failed_qc)}.'})

    # Run comparable variance check BEFORE computing monotonic quoteTier
    comp_stats = get_comparable_stats(data_dir, category, currency=currency)
    if comp_stats['avgWonPrice'] and grand_total > 0 and not missing_rates:
        avg_won = Decimal(comp_stats['avgWonPrice'])
        var_pct = abs(grand_total - avg_won) / avg_won
        if var_pct > Decimal('0.25'):
            warnings.append({
                'code': 'comparable_price_variance',
                'message': f'Grand total {currency} {C.fmt_dec(grand_total)} differs {C.fmt_dec(var_pct * Decimal("100"))}% from historical {currency} won average ({comp_stats["avgWonPrice"]}).',
            })

    blocker_codes = {b['code'] for b in blockers}
    hard_structural = blocker_codes - COMMERCIAL_EXCEPTION_CODES
    if 'fail' in qc_statuses or rfp_no_bid or (hard_structural & {'missing_unit_rate', 'rfp_no_bid_disqualified', 'missing_not_included', 'quote_checklist_failed'}):
        quote_tier = 'RED'
    elif 'flag' in qc_statuses or blockers or warnings or gonogo_verdict == 'CONDITIONAL_GO':
        quote_tier = 'YELLOW'
    else:
        quote_tier = 'GREEN'

    declared_tier = str(draft.get('quoteTier') or '').strip().upper()
    tier_rank = {'GREEN': 0, 'YELLOW': 1, 'RED': 2}
    if declared_tier:
        if declared_tier not in tier_rank:
            blockers.append({'code': 'quote_tier_violation', 'message': f'Invalid declared quoteTier {declared_tier!r}.'})
        elif tier_rank[declared_tier] < tier_rank[quote_tier]:
            blockers.append({'code': 'quote_tier_violation', 'message': f'Declared quoteTier={declared_tier} understates required tier {quote_tier}.'})
        hard_structural = {b['code'] for b in blockers} - COMMERCIAL_EXCEPTION_CODES

    blind_threshold = C.parse_decimal(cfg.get('blindReviewThreshold', '10000'), 'blindReviewThreshold')
    blind_required = bool(quote_tier in ('RED', 'YELLOW') or is_rfp or grand_total >= blind_threshold)
    indep_cleared = C.is_independent_review_cleared(draft.get('independentReview'))

    result = {
        'passed': not blockers, 'exportableForApproval': not hard_structural,
        'quoteId': quote_id, 'dealId': str(draft.get('dealId') or '').strip(),
        'title': title, 'account': account, 'accountDomain': str(draft.get('accountDomain') or '').strip().lower(),
        'currency': currency, 'category': category, 'validUntil': valid_until, 'isRfp': is_rfp,
        'quoteTier': quote_tier, 'goNoGoVerdict': gonogo_verdict, 'missingRates': missing_rates,
        'pricing': {
            'subtotal': C.fmt_dec(subtotal), 'discountPct': C.fmt_dec(discount_pct), 'discountAmount': C.fmt_dec(discount_amt),
            'netBeforeTax': C.fmt_dec(net_before_tax), 'taxRatePct': C.fmt_dec(tax_rate_pct), 'taxInclusive': tax_inclusive,
            'taxAmount': C.fmt_dec(tax_amt), 'grandTotal': C.fmt_dec(grand_total), 'depositPct': C.fmt_dec(deposit_pct),
            'depositAmount': C.fmt_dec(deposit_amt), 'balanceDue': C.fmt_dec(balance_due), 'isPartialTotal': bool(missing_rates),
        },
        'internalEstimatedMarginPct': est_margin_pct, 'lineBreakdown': line_breakdown,
        'comparableStats': {k: v for k, v in comp_stats.items() if k != 'recent'},
        'blindReviewRequired': blind_required, 'independentReviewCleared': indep_cleared,
        'draftHash': C.canonical_json_hash(draft), 'clientExportHash': '',
        'warnings': warnings, 'blockers': blockers, 'evaluatedAt': C.utc_now(),
    }

    # Export sanitized client proposal when zero hard structural blockers exist (commercial exceptions still require explicit principal waiver in outreach_guard.py)
    if client_out is not None and not hard_structural:
        md = render_client_markdown(draft, result)
        out_p = client_out.expanduser().resolve()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(md, encoding='utf-8')
        result['clientExportHash'] = C.sha256_bytes(md.encode('utf-8'))

    if quote_id:
        C.atomic_write_json(data_dir / 'quotes' / f'{quote_id}.eval.json', result)
    return result


def record_outcome(
    data_dir: Path, quote_id: str, outcome: str, final_price: str, *,
    competitor_price: str | None = None, reason: str = '', category: str = '', account: str = '',
    currency: str = '', deal_id: str = '', deposit_pct: str = '', quoted_price: str = '',
) -> dict:
    if outcome not in VALID_OUTCOMES:
        raise ValueError(f'outcome must be one of {sorted(VALID_OUTCOMES)}')
    eval_path = data_dir / 'quotes' / f'{quote_id}.eval.json'
    ev = C.read_json(eval_path, {}) if eval_path.is_file() else {}
    fp = C.parse_decimal(final_price, 'final-price')
    if fp < 0:
        raise ValueError('final-price cannot be negative')
    cp = ''
    if competitor_price is not None and str(competitor_price).strip() != '':
        cp_dec = C.parse_decimal(competitor_price, 'competitor-price')
        if cp_dec < 0:
            raise ValueError('competitor-price cannot be negative')
        cp = C.fmt_dec(cp_dec)

    entry = {
        'quoteId': quote_id, 'dealId': deal_id.strip() or ev.get('dealId', ''),
        'account': account.strip() or ev.get('account', ''),
        'category': category.strip() or ev.get('category', 'general'),
        'outcome': outcome, 'currency': (currency.strip() or ev.get('currency', 'USD')).upper(),
        'quotedPrice': C.fmt_dec(C.parse_decimal(quoted_price, 'quoted-price')) if quoted_price else (ev.get('pricing') or {}).get('grandTotal', C.fmt_dec(fp)),
        'finalPrice': C.fmt_dec(fp), 'competitorPrice': cp,
        'depositPct': deposit_pct.strip() or (ev.get('pricing') or {}).get('depositPct', ''),
        'reason': reason.strip(), 'recordedAt': C.utc_now(),
    }
    C.append_jsonl(data_dir / 'win-loss.jsonl', entry)
    return entry


def main() -> int:
    parser = argparse.ArgumentParser(description='Exact Decimal quote/RFP evaluator and win/loss comparable ledger.')
    sub = parser.add_subparsers(dest='cmd', required=True)

    p_ev = sub.add_parser('evaluate')
    p_ev.add_argument('--data-dir', required=True)
    p_ev.add_argument('--quote', required=True)
    p_ev.add_argument('--config', default=None)
    p_ev.add_argument('--client-out', default=None)
    p_ev.add_argument('--as-of', default=None)

    p_ro = sub.add_parser('record-outcome')
    p_ro.add_argument('--data-dir', required=True)
    p_ro.add_argument('--quote-id', default=None)
    p_ro.add_argument('--outcome', default=None, choices=sorted(VALID_OUTCOMES))
    p_ro.add_argument('--final-price', default=None)
    p_ro.add_argument('--file', default=None, help='Batch import a JSON array of outcome records')
    for flag in ('--competitor-price', '--category', '--account', '--currency', '--deal-id', '--deposit-pct', '--quoted-price', '--reason'):
        p_ro.add_argument(flag, default='')

    p_cm = sub.add_parser('comparables')
    p_cm.add_argument('--data-dir', required=True)
    p_cm.add_argument('--category', default=None)
    p_cm.add_argument('--currency', default=None)

    args = parser.parse_args()
    ddir = Path(args.data_dir).expanduser().resolve()
    try:
        if args.cmd == 'evaluate':
            draft = C.read_json(Path(args.quote))
            as_of = C.parse_iso_date(args.as_of, 'as-of') if args.as_of else None
            res = evaluate_quote(ddir, draft, config_path=Path(args.config) if args.config else None, client_out=Path(args.client_out) if args.client_out else None, as_of=as_of)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0 if res['passed'] else 1
        if args.cmd == 'record-outcome':
            if args.file:
                raw = json.loads(Path(args.file).expanduser().resolve().read_text(encoding='utf-8'))
                if not isinstance(raw, list):
                    raise ValueError('--file must contain a JSON array of outcome records')
                recs = [record_outcome(ddir, str(r['quoteId']), str(r['outcome']), str(r['finalPrice']), competitor_price=r.get('competitorPrice'), reason=str(r.get('reason') or ''), category=str(r.get('category') or ''), account=str(r.get('account') or ''), currency=str(r.get('currency') or ''), deal_id=str(r.get('dealId') or ''), deposit_pct=str(r.get('depositPct') or ''), quoted_price=str(r.get('quotedPrice') or '')) for r in raw]
                print(json.dumps({'recordedCount': len(recs), 'records': recs}, indent=2, ensure_ascii=False))
                return 0
            if not (args.quote_id and args.outcome and args.final_price):
                raise ValueError('Specify --file or --quote-id, --outcome, and --final-price')
            rec = record_outcome(ddir, args.quote_id, args.outcome, args.final_price, competitor_price=args.competitor_price or None, reason=args.reason, category=args.category, account=args.account, currency=args.currency, deal_id=args.deal_id, deposit_pct=args.deposit_pct, quoted_price=args.quoted_price)
            print(json.dumps(rec, indent=2, ensure_ascii=False))
            return 0
        print(json.dumps(get_comparable_stats(ddir, args.category, args.currency), indent=2, ensure_ascii=False))
        return 0
    except (OSError, ValueError, KeyError) as err:
        print(json.dumps({'error': str(err)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
