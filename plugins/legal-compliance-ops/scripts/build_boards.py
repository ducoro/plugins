#!/usr/bin/env python3
"""Project legal-compliance-ops state one-way into isolated multi-document shadcn/ui Board assets/data.json."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_sibling(name: str, filename: str):
    key = f'_legal_compliance_ops_{name}'
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, SCRIPT_DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    return mod


_ledger = _load_sibling('obligation_ledger', 'obligation_ledger.py')
_rules = _load_sibling('review_rules', 'review_rules.py')
evaluate_ledger_snapshot = _ledger.evaluate_ledger_snapshot
parse_iso_date = _ledger.parse_iso_date
OUTBOUND_ACTIONS = _rules.OUTBOUND_ACTIONS
canonical_json_hash = _rules.canonical_json_hash
is_independent_review_cleared = _rules.is_independent_review_cleared

BOARDS_SRC = SCRIPT_DIR.parent / 'assets/boards'
BOARDS = ('contract-review-board', 'obligations-calendar-board')


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def read_json(path: Path, default: object) -> object:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except json.JSONDecodeError:
        return default


def read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                rows.append(obj)
        except json.JSONDecodeError:
            continue
    return rows


def _sanitize_finding(f: dict) -> dict:
    # Strip internal confidential fallbackPosition before exporting into board JSON
    return {k: v for k, v in f.items() if k != 'fallbackPosition'}


def _map_checklist(source_obj: object, group_label: str) -> list[dict]:
    rows = []
    if isinstance(source_obj, dict):
        for k, v in sorted(source_obj.items()):
            if isinstance(v, dict):
                rows.append({'group': group_label, 'key': k, 'status': v.get('status', 'unknown'), 'note': v.get('note', '')})
    return rows


def _build_single_document_view(data_dir: Path, stem: str, review: dict, diff: dict, extracted: dict, gate: dict) -> dict:
    findings_raw = review.get('findings', []) if isinstance(review, dict) else []
    findings = [_sanitize_finding(f) for f in findings_raw if isinstance(f, dict)]
    stealth_changes = [
        c for c in (diff.get('highRiskChanges', []) if isinstance(diff, dict) else [])
        if isinstance(c, dict)
    ]

    cur_doc_id = str(review.get('docId') or stem) if isinstance(review, dict) else ''
    review_state = (gate.get('reviews') or {}).get(cur_doc_id, {}) if cur_doc_id else {}
    live_review_hash = canonical_json_hash(review) if isinstance(review, dict) and review else ''
    live_doc_sha = extracted.get('sha256', '') if isinstance(extracted, dict) else ''

    approvals = []
    for key, rec in sorted((gate.get('approvals') or {}).items()):
        if not isinstance(rec, dict):
            continue
        if cur_doc_id and rec.get('docId') != cur_doc_id:
            continue
        action_name = rec.get('action', '')
        pinned_ob_sha = rec.get('outboundSha256') or ''
        outbound_ok = True
        if action_name in OUTBOUND_ACTIONS:
            ob_name = rec.get('outboundFile') or f'{rec.get("docId", "")}.outbound.md'
            ob_file = data_dir / 'reviews' / ob_name
            if not pinned_ob_sha or not ob_file.is_file():
                outbound_ok = False
            else:
                live_ob_sha = hashlib.sha256(ob_file.read_bytes()).hexdigest()
                outbound_ok = live_ob_sha == pinned_ob_sha
        elif pinned_ob_sha:
            ob_name = rec.get('outboundFile') or f'{rec.get("docId", "")}.outbound.md'
            ob_file = data_dir / 'reviews' / ob_name
            outbound_ok = ob_file.is_file() and hashlib.sha256(ob_file.read_bytes()).hexdigest() == pinned_ob_sha

        doc_sha_ok = bool(review_state and rec.get('docSha256') == review_state.get('docSha256'))
        if live_doc_sha:
            doc_sha_ok = doc_sha_ok and (rec.get('docSha256') == live_doc_sha)
        review_hash_ok = bool(review_state and rec.get('reviewHash') == review_state.get('reviewHash'))
        if live_review_hash:
            review_hash_ok = review_hash_ok and (rec.get('reviewHash') == live_review_hash)

        still_valid = bool(doc_sha_ok and review_hash_ok and outbound_ok)
        approvals.append({
            'key': key,
            'docId': rec.get('docId', ''),
            'action': action_name,
            'approvedBy': rec.get('approvedBy', ''),
            'approvedAt': rec.get('approvedAt', ''),
            'outboundSha': pinned_ob_sha[:12] or '—',
            'waiverReason': rec.get('waiverReason', ''),
            'waivedScopes': rec.get('waivedScopes', []),
            'status': 'valid' if still_valid else 'stale_tampered',
        })

    gap_rows = _map_checklist(review.get('silentGapChecks') if isinstance(review, dict) else None, 'Silent Gap')
    extra_checklists = (
        _map_checklist(review.get('ndaChecklist') if isinstance(review, dict) else None, 'NDA Triage')
        + _map_checklist(review.get('dpaChecklist') if isinstance(review, dict) else None, 'DPA / Privacy')
        + _map_checklist(review.get('preSignChecklist') if isinstance(review, dict) else None, 'Pre-Sign Clearance')
    )
    all_checks = gap_rows + extra_checklists
    checklist_issue_count = sum(1 for g in all_checks if str(g.get('status', '')).lower() in ('gap', 'flag', 'fail'))

    risk_matrix = review.get('riskMatrix') if isinstance(review, dict) and isinstance(review.get('riskMatrix'), dict) else None
    untrusted_signals = extracted.get('untrustedSignals', []) if isinstance(extracted, dict) else []
    open_tc = len(extracted.get('trackedChanges', [])) if isinstance(extracted, dict) and extracted else int(review_state.get('openTrackedChangeCount', 0) if isinstance(review_state, dict) else 0)
    open_cm = len(extracted.get('comments', [])) if isinstance(extracted, dict) and extracted else int(review_state.get('openCommentCount', 0) if isinstance(review_state, dict) else 0)

    red_count = sum(1 for f in findings if str(f.get('severity', '')).upper() == 'RED')
    yellow_count = sum(1 for f in findings if str(f.get('severity', '')).upper() == 'YELLOW')

    return {
        'docId': cur_doc_id or '—',
        'title': review.get('title', 'No Contract Loaded') if isinstance(review, dict) else 'No Contract Loaded',
        'counterparty': review.get('counterparty', '—') if isinstance(review, dict) else '—',
        'documentType': str(review.get('documentType', '—')).upper() if isinstance(review, dict) else '—',
        'partySide': review.get('partySide', '—') if isinstance(review, dict) else '—',
        'overallTier': review.get('overallTier', '—') if isinstance(review, dict) else '—',
        'disclaimerText': review.get('disclaimerText', 'Operational contract screening only; not formal legal advice.') if isinstance(review, dict) else '',
        'independentReviewCleared': is_independent_review_cleared(review.get('independentReview') if isinstance(review, dict) else None),
        'riskMatrix': risk_matrix,
        'openTrackedChangeCount': open_tc,
        'openCommentCount': open_cm,
        'untrustedSignals': untrusted_signals,
        'summary': {
            'redCount': red_count,
            'yellowCount': yellow_count,
            'silentGapCount': checklist_issue_count,
            'checklistIssueCount': checklist_issue_count,
            'stealthEditCount': int(diff.get('stealthEditCount', 0)) if isinstance(diff, dict) else 0,
            'findingCount': len(findings),
            'validApprovalCount': sum(1 for a in approvals if a['status'] == 'valid'),
            'untrustedSignalCount': len(untrusted_signals),
        },
        'findings': findings,
        'silentGaps': gap_rows,
        'explicitChecklists': extra_checklists,
        'diffChanges': stealth_changes,
        'approvals': approvals,
    }


def build_contract_review_payload(data_dir: Path, doc_id: str | None = None) -> dict:
    reviews_dir = data_dir / 'reviews'
    gate = read_json(data_dir / 'gate-state.json', {'reviews': {}, 'approvals': {}})
    if not isinstance(gate, dict):
        gate = {'reviews': {}, 'approvals': {}}

    candidates = sorted(reviews_dir.glob('*.review.json'), key=lambda p: (p.stat().st_mtime, p.name), reverse=True) if reviews_dir.is_dir() else []
    documents: list[dict] = []
    for rev_path in candidates:
        stem = rev_path.name[:-len('.review.json')]
        rev = read_json(rev_path, {})
        if not isinstance(rev, dict) or not rev:
            continue
        diff = read_json(reviews_dir / f'{stem}.diff.json', {})
        ext = read_json(reviews_dir / f'{stem}.extracted.json', {})
        documents.append(_build_single_document_view(data_dir, stem, rev, diff if isinstance(diff, dict) else {}, ext if isinstance(ext, dict) else {}, gate))

    if not documents:
        empty = _build_single_document_view(data_dir, '', {}, {}, {}, gate)
        return {'generatedAt': utc_now(), 'activeDocId': '', 'documents': [], **empty}

    active = documents[0]
    if doc_id:
        for d in documents:
            if d['docId'] == doc_id:
                active = d
                break

    return {
        'generatedAt': utc_now(),
        'activeDocId': active['docId'],
        'documents': documents,
        **active,
    }


def build_obligations_payload(data_dir: Path) -> dict:
    ledger = read_json(data_dir / 'obligations.json', {'contracts': {}, 'lastSweep': None})
    history = read_jsonl(data_dir / 'pulse-history.jsonl')
    if not isinstance(ledger, dict) or not isinstance(ledger.get('contracts', {}), dict):
        ledger = {'contracts': {}, 'lastSweep': None}
    sweep = ledger.get('lastSweep') if isinstance(ledger.get('lastSweep'), dict) else {}
    as_of_str = str(sweep.get('asOf') or '').strip()
    try:
        as_of_dt = parse_iso_date(as_of_str, 'asOf') if as_of_str else datetime.now(timezone.utc).date()
    except ValueError:
        as_of_dt = datetime.now(timezone.utc).date()

    items, _, coverage, counts = evaluate_ledger_snapshot(ledger, as_of_dt)

    return {
        'generatedAt': utc_now(),
        'asOf': as_of_dt.isoformat(),
        'sweepOutcome': sweep.get('outcome', 'not_run') if sweep else 'not_run',
        'summary': {
            'totalContracts': len(ledger.get('contracts') or {}),
            'overdue': counts.get('overdue', 0),
            'critical14d': counts.get('critical_14d', 0),
            'warning30d': counts.get('warning_30d', 0),
            'upcoming60d': counts.get('upcoming_60d', 0),
            'coverageGaps': counts.get('coverageGaps', 0),
        },
        'items': items,
        'coverage': coverage,
        'history': history[-15:][::-1],
    }


def project_board(
    data_dir: Path,
    board_name: str,
    board_dir: Path,
    *,
    doc_id: str | None = None,
    overwrite_templates: bool = False,
) -> Path:
    if board_name not in BOARDS:
        raise ValueError(f'Unknown board: {board_name}')
    data_dir = data_dir.expanduser().resolve()
    board_dir = board_dir.expanduser().resolve()
    assets_dir = board_dir / 'assets'
    assets_dir.mkdir(parents=True, exist_ok=True)

    src_dir = BOARDS_SRC / board_name
    copies = (
        (src_dir / 'index.html', board_dir / 'index.html'),
        (src_dir / 'README.md', board_dir / 'README.md'),
        (BOARDS_SRC / 'shared/board-ui.css', assets_dir / 'board-ui.css'),
        (BOARDS_SRC / 'shared/board-sdk-bridge.js', assets_dir / 'board-sdk-bridge.js'),
    )
    for src, dst in copies:
        if overwrite_templates or not dst.is_file():
            shutil.copy2(src, dst)

    payload = (
        build_contract_review_payload(data_dir, doc_id=doc_id)
        if board_name == 'contract-review-board'
        else build_obligations_payload(data_dir)
    )
    data_path = assets_dir / 'data.json'
    rendered = json.dumps(payload, indent=2, ensure_ascii=False) + '\n'
    fd, tmp_name = tempfile.mkstemp(prefix='.data.json.', suffix='.tmp', dir=str(assets_dir))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            fh.write(rendered)
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, data_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return data_path


def main() -> int:
    parser = argparse.ArgumentParser(description='Project legal-compliance-ops state into shadcn/ui boards.')
    parser.add_argument('--data-dir', required=True, help='Path to legal data directory')
    parser.add_argument('--board', choices=BOARDS, default=None)
    parser.add_argument('--board-dir', default=None, help='Target Space board directory')
    parser.add_argument('--doc-id', default=None, help='Default active docId on contract-review-board')
    parser.add_argument('--all', action='store_true', help='Project both boards under <data-dir>/boards/')
    parser.add_argument('--overwrite-templates', action='store_true')
    args = parser.parse_args()

    ddir = Path(args.data_dir).expanduser().resolve()
    outputs = []
    if args.all:
        for b in BOARDS:
            outputs.append(str(project_board(ddir, b, ddir / 'boards' / b, doc_id=args.doc_id, overwrite_templates=args.overwrite_templates)))
    elif args.board:
        target = Path(args.board_dir) if args.board_dir else (ddir / 'boards' / args.board)
        outputs.append(str(project_board(ddir, args.board, target, doc_id=args.doc_id, overwrite_templates=args.overwrite_templates)))
    else:
        parser.error('Specify --all or --board <name>')

    print(json.dumps({'projected': outputs}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
