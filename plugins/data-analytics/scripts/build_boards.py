#!/usr/bin/env python3
"""Project data-analytics state one-way into isolated shadcn/ui boards."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
PLUGIN_ROOT = SCRIPT_DIR.parent
BOARDS_SRC = PLUGIN_ROOT / 'assets/boards'
SHARED_SRC = BOARDS_SRC / 'shared'
INLINE_DATA_RE = re.compile(r'(<script\s+id="board-initial-data"\s+type="application/json">)(.*?)(</script>)', re.S)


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


def _safe_load(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    obj = COMMON.load_json(path)
    return obj if isinstance(obj, dict) else None


def _build_quality_sql_payload(data_dir: Path) -> dict[str, Any]:
    prof = _safe_load(data_dir / 'reports/profile-audit.json') or {}
    sq = _safe_load(data_dir / 'reports/sql-audit.json') or {}
    sem = _safe_load(data_dir / 'semantic-context.json') or {}
    ps = prof.get('summary', {})
    ss = sq.get('summary', {})
    tables = sem.get('tables', {}) if isinstance(sem.get('tables'), dict) else {}
    return {
        'generatedAt': COMMON.now_iso(), 'asOf': prof.get('asOf') or COMMON.today_iso(),
        'dataset': prof.get('dataset', '—'), 'primaryKey': prof.get('primaryKey', ''),
        'sqlFile': sq.get('sqlFile', '—'), 'dialect': sq.get('dialect', '—'),
        'summary': {
            'rowCount': int(ps.get('rowCount', 0)), 'columnCount': int(ps.get('columnCount', 0)),
            'incompleteColumnCount': int(ps.get('incompleteColumnCount', 0)),
            'profileBlockers': int(ps.get('blockerCount', 0)), 'profileWarnings': int(ps.get('warningCount', 0)),
            'sqlBlockers': int(ss.get('hardBlockerCount', 0)), 'sqlWarnings': int(ss.get('warningCount', 0)),
            'semanticTables': len(tables),
        },
        'profileBlockers': prof.get('blockers', []), 'profileWarnings': prof.get('warnings', []),
        'columns': prof.get('columns', []),
        'sqlBlockers': sq.get('hardBlockers', []), 'sqlWarnings': sq.get('warnings', []),
        'referencedTables': sq.get('referencedTables', []),
        'semanticTables': [{'table': k, **(v if isinstance(v, dict) else {})} for k, v in sorted(tables.items())],
    }


def _build_experiments_validation_payload(data_dir: Path) -> dict[str, Any]:
    reports_dir = data_dir / 'reports'
    st = _safe_load(reports_dir / 'stats-report.json') or {}
    locks = (_safe_load(data_dir / 'approvals/analysis-locks.json') or {}).get('locks', {})

    briefs: list[dict[str, Any]] = []
    for p in sorted(reports_dir.glob('analysis-*.json')):
        rep = _safe_load(p)
        if not rep:
            continue
        bid = str(rep.get('briefId', ''))
        lock = locks.get(bid)
        lock_state, stale, approved_by, waiver_reason = 'unlocked', False, '', ''
        if isinstance(lock, dict):
            approved_by = str(lock.get('approvedBy', ''))
            waiver_reason = str(lock.get('waiverReason', ''))
            if lock.get('evalHash') == rep.get('evalHash') and lock.get('hashes') == rep.get('hashes'):
                lock_state = 'locked_waived' if waiver_reason else 'locked'
            else:
                lock_state, stale = 'eval_stale', True
        briefs.append({
            'briefId': bid, 'title': rep.get('title', bid), 'owner': rep.get('owner', ''),
            'studyType': rep.get('studyType', ''), 'passed': bool(rep.get('passed', False)),
            'lockState': lock_state, 'evalStale': stale, 'approvedBy': approved_by,
            'waiverReason': waiver_reason, 'evalHash': str(rep.get('evalHash', ''))[:12],
            'summary': rep.get('summary', {}), 'reconciliations': rep.get('reconciliations', []),
            'charts': rep.get('charts', []), 'hardBlockers': rep.get('hardBlockers', []),
            'waivableExceptions': rep.get('waivableExceptions', []),
        })

    return {
        'generatedAt': COMMON.now_iso(), 'asOf': st.get('asOf') or COMMON.today_iso(),
        'summary': {
            'briefCount': len(briefs),
            'lockedBriefs': sum(1 for b in briefs if b['lockState'] in {'locked', 'locked_waived'}),
            'staleLocks': sum(1 for b in briefs if b['evalStale']),
            'statsType': st.get('analysisType', 'none'),
            'statsVerdict': st.get('verdict') or ('paradox' if st.get('simpsonsParadoxDetected') else ('ok' if st else 'none')),
            'statsBlockers': len(st.get('blockers', [])) if st else 0,
        },
        'statsReport': st, 'briefs': briefs,
    }


def _escape_inline(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
    return raw.replace('<', '\\u003c').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')


def _project_board(board_name: str, payload: dict[str, Any], dest_dir: Path) -> Path:
    src_board = BOARDS_SRC / board_name
    if not src_board.is_dir():
        raise ValueError(f'Missing board template: {src_board}')
    dest_assets = dest_dir / 'assets'
    dest_assets.mkdir(parents=True, exist_ok=True)
    for shared_file in ('board-ui.css', 'board-sdk-bridge.js'):
        shutil.copy2(SHARED_SRC / shared_file, dest_assets / shared_file)
    COMMON.atomic_write_text(dest_assets / 'data.json', json.dumps(payload, indent=2, ensure_ascii=False) + '\n')
    html_src = (src_board / 'index.html').read_text(encoding='utf-8')
    updated, count = INLINE_DATA_RE.subn(lambda m: m.group(1) + _escape_inline(payload) + m.group(3), html_src, count=1)
    if count != 1:
        raise ValueError(f'{src_board / "index.html"}: missing #board-initial-data script tag')
    COMMON.atomic_write_text(dest_dir / 'index.html', updated)
    return dest_dir


def project_boards(data_dir: Path, boards_dir: Path) -> dict[str, Any]:
    COMMON.ensure_data_dir(data_dir)
    q_payload = _build_quality_sql_payload(data_dir)
    e_payload = _build_experiments_validation_payload(data_dir)
    b1 = _project_board('data-quality-and-sql-board', q_payload, boards_dir / 'data-quality-and-sql-board')
    b2 = _project_board('experiments-and-validation-board', e_payload, boards_dir / 'experiments-and-validation-board')
    return {
        'projected': True,
        'boards': {'data-quality-and-sql-board': str(b1), 'experiments-and-validation-board': str(b2)},
        'qualitySqlSummary': q_payload['summary'], 'experimentsValidationSummary': e_payload['summary'],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Project data-analytics state into shadcn/ui boards.')
    parser.add_argument('data_dir')
    parser.add_argument('--boards-dir', required=True)
    args = parser.parse_args(argv)
    try:
        res = project_boards(Path(args.data_dir), Path(args.boards_dir))
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
