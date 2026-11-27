#!/usr/bin/env python3
"""Project legal-compliance-ops state one-way into isolated shadcn/ui Board assets/data.json."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

SCRIPT_DIR = Path(__file__).resolve().parent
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


def select_latest_review(data_dir: Path, doc_id: str | None = None) -> tuple[dict, dict]:
    reviews_dir = data_dir / 'reviews'
    if not reviews_dir.is_dir():
        return {}, {}
    if doc_id:
        rev_path = reviews_dir / f'{doc_id}.review.json'
        diff_path = reviews_dir / f'{doc_id}.diff.json'
        return read_json(rev_path, {}), read_json(diff_path, {})

    candidates = sorted(reviews_dir.glob('*.review.json'), key=lambda p: p.stat().st_mtime, reverse=True)
    if not candidates:
        return {}, {}
    rev_path = candidates[0]
    stem = rev_path.name[:-len('.review.json')]
    diff_path = reviews_dir / f'{stem}.diff.json'
    return read_json(rev_path, {}), read_json(diff_path, {})


def build_contract_review_payload(data_dir: Path, doc_id: str | None = None) -> dict:
    review, diff = select_latest_review(data_dir, doc_id)
    gate = read_json(data_dir / 'gate-state.json', {'reviews': {}, 'approvals': {}})
    if not isinstance(gate, dict):
        gate = {'reviews': {}, 'approvals': {}}

    findings = review.get('findings', []) if isinstance(review, dict) else []
    silent_gaps = review.get('silentGapChecks', {}) if isinstance(review, dict) else {}
    stealth_changes = [
        c for c in (diff.get('highRiskChanges', []) if isinstance(diff, dict) else [])
        if isinstance(c, dict)
    ]

    cur_doc_id = review.get('docId', '') if isinstance(review, dict) else ''
    review_state = (gate.get('reviews') or {}).get(cur_doc_id, {}) if cur_doc_id else {}
    approvals = []
    for key, rec in sorted((gate.get('approvals') or {}).items()):
        if not isinstance(rec, dict):
            continue
        if cur_doc_id and rec.get('docId') != cur_doc_id:
            continue
        outbound_ok = True
        pinned_ob_sha = rec.get('outboundSha256') or ''
        ob_file = data_dir / 'reviews' / f'{rec.get("docId", "")}.outbound.md'
        if pinned_ob_sha and ob_file.is_file():
            live_ob_sha = hashlib.sha256(ob_file.read_bytes()).hexdigest()
            outbound_ok = live_ob_sha == pinned_ob_sha
        still_valid = bool(
            review_state
            and rec.get('docSha256') == review_state.get('docSha256')
            and rec.get('reviewHash') == review_state.get('reviewHash')
            and outbound_ok
        )
        approvals.append({
            'key': key,
            'docId': rec.get('docId', ''),
            'action': rec.get('action', ''),
            'approvedBy': rec.get('approvedBy', ''),
            'approvedAt': rec.get('approvedAt', ''),
            'outboundSha': (rec.get('outboundSha256') or '')[:12] or '—',
            'waiverReason': rec.get('waiverReason', ''),
            'status': 'valid' if still_valid else 'stale_tampered',
        })

    def map_checklist(source_obj: object, group_label: str) -> list[dict]:
        rows = []
        if isinstance(source_obj, dict):
            for k, v in sorted(source_obj.items()):
                if isinstance(v, dict):
                    rows.append({'group': group_label, 'key': k, 'status': v.get('status', 'unknown'), 'note': v.get('note', '')})
        return rows

    gap_rows = map_checklist(silent_gaps, 'silent_gap')
    extra_checklists = (
        map_checklist(review.get('ndaChecklist') if isinstance(review, dict) else None, 'NDA Triage')
        + map_checklist(review.get('dpaChecklist') if isinstance(review, dict) else None, 'DPA / Privacy')
        + map_checklist(review.get('preSignChecklist') if isinstance(review, dict) else None, 'Pre-Sign Clearance')
    )
    risk_matrix = review.get('riskMatrix') if isinstance(review, dict) and isinstance(review.get('riskMatrix'), dict) else None

    red_count = sum(1 for f in findings if isinstance(f, dict) and str(f.get('severity', '')).upper() == 'RED')
    yellow_count = sum(1 for f in findings if isinstance(f, dict) and str(f.get('severity', '')).upper() == 'YELLOW')
    gap_count = sum(1 for g in gap_rows if g['status'] == 'gap')
    indep = review.get('independentReview', {}) if isinstance(review, dict) else {}

    return {
        'generatedAt': utc_now(),
        'docId': cur_doc_id or '—',
        'title': review.get('title', 'No Contract Loaded') if isinstance(review, dict) else 'No Contract Loaded',
        'counterparty': review.get('counterparty', '—') if isinstance(review, dict) else '—',
        'documentType': str(review.get('documentType', '—')).upper() if isinstance(review, dict) else '—',
        'partySide': review.get('partySide', '—') if isinstance(review, dict) else '—',
        'overallTier': review.get('overallTier', '—') if isinstance(review, dict) else '—',
        'disclaimerText': review.get('disclaimerText', 'Operational contract screening only; not formal legal advice.') if isinstance(review, dict) else '',
        'independentReviewCleared': bool(isinstance(indep, dict) and indep.get('completed') and int(indep.get('unresolvedCriticalCount', 0)) == 0),
        'riskMatrix': risk_matrix,
        'openTrackedChangeCount': int(review_state.get('openTrackedChangeCount', 0)) if isinstance(review_state, dict) else 0,
        'openCommentCount': int(review_state.get('openCommentCount', 0)) if isinstance(review_state, dict) else 0,
        'summary': {
            'redCount': red_count,
            'yellowCount': yellow_count,
            'silentGapCount': gap_count,
            'stealthEditCount': int(diff.get('stealthEditCount', 0)) if isinstance(diff, dict) else 0,
            'findingCount': len(findings),
            'validApprovalCount': sum(1 for a in approvals if a['status'] == 'valid'),
        },
        'findings': findings,
        'silentGaps': gap_rows,
        'explicitChecklists': extra_checklists,
        'diffChanges': stealth_changes,
        'approvals': approvals,
    }


def build_obligations_payload(data_dir: Path) -> dict:
    ledger = read_json(data_dir / 'obligations.json', {'contracts': {}, 'lastSweep': None})
    history = read_jsonl(data_dir / 'pulse-history.jsonl')
    if not isinstance(ledger, dict):
        ledger = {'contracts': {}, 'lastSweep': None}
    sweep = ledger.get('lastSweep') or {}
    items = sweep.get('items', []) if isinstance(sweep, dict) else []
    coverage = sweep.get('coverage', []) if isinstance(sweep, dict) else []
    counts = sweep.get('counts', {}) if isinstance(sweep, dict) else {}

    if not items and isinstance(ledger.get('contracts'), dict):
        items = [
            {
                **rec,
                'urgency': 'healthy' if rec.get('status') == 'active' else 'inactive',
                'daysUntilAction': None,
                'actionDeadline': rec.get('cancelNoticeDeadline') or rec.get('expiryDate') or '—',
                'deadlineKind': 'cancel_notice_cutoff' if (rec.get('autoRenew') and rec.get('noticeDays', 0) > 0) else 'expiry_date',
            }
            for rec in sorted(ledger['contracts'].values(), key=lambda x: x.get('id', ''))
        ]

    return {
        'generatedAt': utc_now(),
        'asOf': sweep.get('asOf', '—') if isinstance(sweep, dict) else '—',
        'sweepOutcome': sweep.get('outcome', 'not_run') if isinstance(sweep, dict) else 'not_run',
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
    if overwrite_templates or not (board_dir / 'index.html').is_file():
        shutil.copy2(src_dir / 'index.html', board_dir / 'index.html')
        shutil.copy2(src_dir / 'README.md', board_dir / 'README.md')
        shutil.copy2(BOARDS_SRC / 'shared/board-ui.css', assets_dir / 'board-ui.css')
        shutil.copy2(BOARDS_SRC / 'shared/board-sdk-bridge.js', assets_dir / 'board-sdk-bridge.js')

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
    parser.add_argument('--doc-id', default=None, help='Specific docId to project onto contract-review-board')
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
