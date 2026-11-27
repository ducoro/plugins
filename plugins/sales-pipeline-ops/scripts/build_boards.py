#!/usr/bin/env python3
"""Project sales-pipeline-ops state one-way into isolated shadcn/ui boards (zero internal cost/margin/risk leakage)."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_sibling(name: str, filename: str):
    key = f'_sales_pipeline_ops_{name}'
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, SCRIPT_DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    return mod


C = _load_sibling('sales_common', 'sales_common.py')
PA = _load_sibling('pipeline_audit', 'pipeline_audit.py')
QP = _load_sibling('quote_pricing_engine', 'quote_pricing_engine.py')

BOARDS_SRC = SCRIPT_DIR.parent / 'assets/boards'
BOARDS = ('pipeline-radar-board', 'quotes-and-winloss-board')


def _map_checklist(source_obj: object, group_label: str) -> list[dict]:
    rows = []
    if isinstance(source_obj, dict):
        for k, v in sorted(source_obj.items()):
            if isinstance(v, dict):
                rows.append({'group': group_label, 'key': k, 'status': v.get('status', 'unknown'), 'note': v.get('note', '')})
    return rows


def _resolve_outbound_path(data_dir: Path, rec: dict, fallback_name: str) -> Path:
    raw = str(rec.get('outboundPath') or '').strip()
    if raw:
        p = Path(raw)
        return p if p.is_absolute() else (data_dir / p)
    ob_name = str(rec.get('outboundFile') or fallback_name).strip()
    cand = data_dir / 'quotes' / ob_name
    return cand if cand.is_file() else (data_dir / ob_name)


def build_pipeline_radar_payload(data_dir: Path) -> dict:
    cfg = C.load_config(data_dir)
    pl = PA.read_pipeline(data_dir)
    sweep = pl.get('lastSweep') if isinstance(pl.get('lastSweep'), dict) else {}
    as_of_str = str(sweep.get('asOf') or '').strip()
    try:
        as_of_dt = C.parse_iso_date(as_of_str, 'asOf') if as_of_str else datetime.now(timezone.utc).date()
    except ValueError:
        as_of_dt = datetime.now(timezone.utc).date()

    snap = PA.evaluate_pipeline_snapshot(pl, cfg, as_of_dt)
    leads = C.read_json(data_dir / 'leads.json', {
        'prioritizedLeads': [], 'blockedLeads': [], 'droppedCount': 0,
        'formLoopAnomaly': False, 'anomalyReason': '', 'blockers': [],
    })
    history = C.read_jsonl(data_dir / 'pulse-history.jsonl')

    return {
        'generatedAt': C.utc_now(),
        'asOf': snap['asOf'],
        'currency': snap['currency'],
        'mixedCurrencies': snap.get('mixedCurrencies', False),
        'sweepOutcome': sweep.get('outcome', 'not_run') if sweep else 'not_run',
        'summary': snap['summary'],
        'hygieneCounts': snap['hygieneCounts'],
        'renewalAlerts': snap['renewalAlerts'],
        'deals': snap['deals'],
        'leads': {
            'formLoopAnomaly': bool(leads.get('formLoopAnomaly')),
            'anomalyReason': str(leads.get('anomalyReason') or ''),
            'prioritizedCount': len(leads.get('prioritizedLeads') or []),
            'blockedCount': len(leads.get('blockedLeads') or []),
            'droppedCount': int(leads.get('droppedCount', 0)),
            'blockers': leads.get('blockers') or [],
            'items': (leads.get('prioritizedLeads') or [])[:15],
            'blockedItems': (leads.get('blockedLeads') or [])[:10],
        },
        'history': history[-15:][::-1],
    }


def _build_single_quote_view(data_dir: Path, stem: str, draft: dict, ev: dict, gate: dict) -> dict:
    qid = str(ev.get('quoteId') or draft.get('quoteId') or stem)
    # Strip internalRiskNotes, costUnit, and internalEstimatedMarginPct completely
    clean_lines = ev.get('lineBreakdown') or [
        {
            'sku': str(ln.get('sku') or ''),
            'description': str(ln.get('description') or ''),
            'qty': str(ln.get('qty') or ''),
            'unitPrice': 'MISSING_RATE' if str(ln.get('unitPrice') or '').strip().upper() in ('', 'MISSING_RATE', 'TBD') else str(ln.get('unitPrice')),
            'lineTotal': 'TBD' if str(ln.get('unitPrice') or '').strip().upper() in ('', 'MISSING_RATE', 'TBD') else '—',
            'missingRate': str(ln.get('unitPrice') or '').strip().upper() in ('', 'MISSING_RATE', 'TBD'),
        }
        for ln in (draft.get('lines') or []) if isinstance(ln, dict)
    ]

    live_draft_hash = C.canonical_json_hash(draft) if draft else ''
    live_eval_hash = C.canonical_json_hash(ev) if ev else ''
    eval_stale = bool(ev and live_draft_hash and ev.get('draftHash') and ev['draftHash'] != live_draft_hash)

    blockers = list(ev.get('blockers') or [])
    if eval_stale:
        blockers.insert(0, {'code': 'eval_stale', 'message': 'Quote draft changed after last evaluation; re-run quote_pricing_engine.py evaluate.'})

    approvals = []
    for key, rec in sorted((gate.get('approvals') or {}).items()):
        if not isinstance(rec, dict) or rec.get('entityId') != qid:
            continue
        pinned_sha = rec.get('outboundSha256') or ''
        ob_path = _resolve_outbound_path(data_dir, rec, f'{qid}.client.md')
        outbound_ok = True
        if rec.get('action') in ('send_quote', 'send_outreach'):
            outbound_ok = bool(pinned_sha and ob_path.is_file() and hashlib.sha256(ob_path.read_bytes()).hexdigest() == pinned_sha)
        eval_ok = not eval_stale and (not rec.get('evalHash') or rec['evalHash'] == live_eval_hash)
        if rec.get('action') == 'send_quote' and not rec.get('evalHash'):
            eval_ok = False
        valid = bool(outbound_ok and eval_ok)
        approvals.append({
            'key': key, 'action': rec.get('action', ''), 'approvedBy': rec.get('approvedBy', ''),
            'recipientEmail': rec.get('recipientEmail', ''), 'outboundSha': pinned_sha[:12] or '—',
            'waiverReason': rec.get('waiverReason', ''), 'waivedScopes': rec.get('waivedScopes', []),
            'status': 'valid' if valid else 'stale_tampered',
        })

    checklists = (
        _map_checklist(draft.get('quoteChecklist'), 'Quote Pre-Send')
        + _map_checklist(draft.get('goNoGoChecklist'), 'RFP Go/No-Go')
    )
    issue_count = sum(1 for c in checklists if str(c.get('status', '')).lower() in ('fail', 'flag'))
    return {
        'quoteId': qid,
        'dealId': str(ev.get('dealId') or draft.get('dealId') or '—'),
        'title': str(ev.get('title') or draft.get('title') or 'No Quote Loaded'),
        'account': str(ev.get('account') or draft.get('account') or '—'),
        'currency': str(ev.get('currency') or draft.get('currency') or 'USD'),
        'validUntil': str(ev.get('validUntil') or draft.get('validUntil') or '—'),
        'quoteTier': str(ev.get('quoteTier') or '—'),
        'goNoGoVerdict': str(ev.get('goNoGoVerdict') or 'N/A'),
        'passed': bool(ev.get('passed')) and not eval_stale,
        'blindReviewRequired': bool(ev.get('blindReviewRequired')),
        'independentReviewCleared': bool(ev.get('independentReviewCleared')),
        'pricing': ev.get('pricing') or {},
        'lineBreakdown': clean_lines,
        'notIncluded': [str(x) for x in (draft.get('notIncluded') or [])],
        'customerVisibleAssumptions': [str(x) for x in (draft.get('customerVisibleAssumptions') or [])],
        'checklists': checklists,
        'blockers': blockers,
        'warnings': ev.get('warnings') or [],
        'approvals': approvals,
        'summary': {
            'grandTotal': (ev.get('pricing') or {}).get('grandTotal', '0.00'),
            'depositPct': (ev.get('pricing') or {}).get('depositPct', '0.00'),
            'isPartialTotal': bool((ev.get('pricing') or {}).get('isPartialTotal')),
            'blockerCount': len(blockers),
            'checklistIssueCount': issue_count,
            'validApprovalCount': sum(1 for a in approvals if a['status'] == 'valid'),
        },
    }


def build_quotes_winloss_payload(data_dir: Path, quote_id: str | None = None) -> dict:
    qdir = data_dir / 'quotes'
    gate = C.read_json(data_dir / 'gate-state.json', {'approvals': {}, 'sentHistory': []})
    candidates = sorted(qdir.glob('*.draft.json'), key=lambda p: (p.stat().st_mtime, p.name), reverse=True) if qdir.is_dir() else []

    quotes = []
    for dp in candidates:
        stem = dp.name[:-len('.draft.json')]
        draft = C.read_json(dp, {})
        if not draft:
            continue
        qid = str(draft.get('quoteId') or stem).strip()
        ev_by_id = qdir / f'{qid}.eval.json'
        ev_path = ev_by_id if ev_by_id.is_file() else (qdir / f'{stem}.eval.json')
        ev = C.read_json(ev_path, {})
        quotes.append(_build_single_quote_view(data_dir, stem, draft, ev, gate))

    winloss = QP.get_comparable_stats(data_dir)
    if not quotes:
        empty = _build_single_quote_view(data_dir, '', {}, {}, gate)
        return {'generatedAt': C.utc_now(), 'activeQuoteId': '', 'quotes': [], 'winLoss': winloss, **empty}

    active = quotes[0]
    if quote_id:
        for q in quotes:
            if q['quoteId'] == quote_id:
                active = q
                break
    return {
        'generatedAt': C.utc_now(), 'activeQuoteId': active['quoteId'],
        'quotes': quotes, 'winLoss': winloss, **active,
    }


def project_board(
    data_dir: Path, board_name: str, board_dir: Path, *,
    quote_id: str | None = None, overwrite_templates: bool = False,
) -> Path:
    if board_name not in BOARDS:
        raise ValueError(f'Unknown board: {board_name}')
    data_dir = data_dir.expanduser().resolve()
    board_dir = board_dir.expanduser().resolve()
    assets_dir = board_dir / 'assets'
    assets_dir.mkdir(parents=True, exist_ok=True)

    src_dir = BOARDS_SRC / board_name
    for src, dst in (
        (src_dir / 'index.html', board_dir / 'index.html'),
        (src_dir / 'README.md', board_dir / 'README.md'),
        (BOARDS_SRC / 'shared/board-ui.css', assets_dir / 'board-ui.css'),
        (BOARDS_SRC / 'shared/board-sdk-bridge.js', assets_dir / 'board-sdk-bridge.js'),
    ):
        if overwrite_templates or not dst.is_file():
            shutil.copy2(src, dst)

    payload = (
        build_pipeline_radar_payload(data_dir)
        if board_name == 'pipeline-radar-board'
        else build_quotes_winloss_payload(data_dir, quote_id=quote_id)
    )
    data_path = assets_dir / 'data.json'
    C.atomic_write_json(data_path, payload, mode=0o644)
    return data_path


def main() -> int:
    parser = argparse.ArgumentParser(description='Project sales-pipeline-ops state into shadcn/ui boards.')
    parser.add_argument('--data-dir', required=True)
    parser.add_argument('--board', choices=BOARDS, default=None)
    parser.add_argument('--board-dir', default=None)
    parser.add_argument('--quote-id', default=None)
    parser.add_argument('--all', action='store_true')
    parser.add_argument('--overwrite-templates', action='store_true')
    args = parser.parse_args()

    ddir = Path(args.data_dir).expanduser().resolve()
    outputs = []
    if args.all:
        for b in BOARDS:
            outputs.append(str(project_board(ddir, b, ddir / 'boards' / b, quote_id=args.quote_id, overwrite_templates=args.overwrite_templates)))
    elif args.board:
        target = Path(args.board_dir) if args.board_dir else (ddir / 'boards' / args.board)
        outputs.append(str(project_board(ddir, args.board, target, quote_id=args.quote_id, overwrite_templates=args.overwrite_templates)))
    else:
        parser.error('Specify --all or --board <name>')

    print(json.dumps({'projected': outputs}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
