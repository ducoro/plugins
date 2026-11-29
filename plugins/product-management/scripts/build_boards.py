#!/usr/bin/env python3
"""Project product-management state one-way into isolated shadcn/ui boards."""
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
    full = '_product_management_pm_common'
    if full in sys.modules:
        return sys.modules[full]
    spec = importlib.util.spec_from_file_location(full, SCRIPT_DIR / 'pm_common.py')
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


def _build_roadmap_payload(data_dir: Path) -> dict[str, Any]:
    rm = _safe_load(data_dir / 'reports/roadmap-audit.json') or {}
    adrs = COMMON.load_jsonl(data_dir / 'decisions/adr-log.jsonl')
    s = rm.get('summary', {})
    return {
        'generatedAt': COMMON.now_iso(), 'asOf': rm.get('asOf') or COMMON.today_iso(),
        'roadmapId': rm.get('roadmapId', '—'), 'sprintName': rm.get('sprintName', '—'),
        'passed': rm.get('passed', True) if rm else None, 'noMaterialChange': bool(rm.get('noMaterialChange', False)),
        'summary': {
            'totalItems': int(s.get('totalItems', 0)), 'nowActiveCount': int(s.get('nowActiveCount', 0)),
            'blockedItemCount': int(s.get('blockedItemCount', 0)), 'netCapacity': s.get('netCapacity', '0.00'),
            'committedLoad': s.get('committedLoad', '0.00'), 'loadPct': s.get('loadPct'),
            'maxSprintLoadPct': s.get('maxSprintLoadPct', '85'), 'warnSprintLoadPct': s.get('warnSprintLoadPct', '80'),
            'allocationPct': s.get('allocationPct', {}), 'blockerCount': int(s.get('blockerCount', 0)),
            'warningCount': int(s.get('warningCount', 0)), 'adrCount': len(adrs),
        },
        'capacityBreakdown': rm.get('capacityBreakdown', []), 'blockers': rm.get('blockers', []),
        'warnings': rm.get('warnings', []), 'items': rm.get('items', []), 'adrs': adrs[-20:],
    }


def _build_specs_metrics_payload(data_dir: Path) -> dict[str, Any]:
    reports_dir = data_dir / 'reports'
    sc = _safe_load(reports_dir / 'metrics-scorecard.json') or {}
    spec_locks = (_safe_load(data_dir / 'approvals/spec-locks.json') or {}).get('locks', {})
    upd_locks = (_safe_load(data_dir / 'approvals/update-locks.json') or {}).get('locks', {})

    specs: list[dict[str, Any]] = []
    for p in sorted(reports_dir.glob('spec-*.json')):
        rep = _safe_load(p)
        if not rep:
            continue
        sid = str(rep.get('specId', ''))
        lock = spec_locks.get(sid)
        lock_state, stale, approved_by, waiver_reason, waived_scopes = 'unlocked', False, '', '', []
        if isinstance(lock, dict):
            approved_by = str(lock.get('approvedBy', ''))
            waiver_reason = str(lock.get('waiverReason', ''))
            waived_scopes = list(lock.get('waivedScopes', []))
            if lock.get('evalHash') == rep.get('evalHash') and lock.get('hashes') == rep.get('hashes'):
                lock_state = 'locked_waived' if waiver_reason else 'locked'
            else:
                lock_state, stale = 'eval_stale', True
        specs.append({
            'specId': sid, 'title': rep.get('title', sid), 'owner': rep.get('owner', ''),
            'roadmapItemId': rep.get('roadmapItemId', ''), 'passed': bool(rep.get('passed', False)),
            'lockState': lock_state, 'evalStale': stale, 'approvedBy': approved_by,
            'waiverReason': waiver_reason, 'waivedScopes': waived_scopes,
            'evalHash': str(rep.get('evalHash', ''))[:12], 'summary': rep.get('summary', {}),
            'prdChecklist': rep.get('prdChecklist', {}), 'hardBlockers': rep.get('hardBlockers', []),
            'waivableExceptions': rep.get('waivableExceptions', []),
        })

    updates: list[dict[str, Any]] = []
    for p in sorted(reports_dir.glob('update-*.json')):
        rep = _safe_load(p)
        if not rep:
            continue
        uid = str(rep.get('updateId', ''))
        lock = upd_locks.get(uid)
        lock_state = 'unlocked'
        if isinstance(lock, dict):
            if lock.get('evalHash') == rep.get('evalHash') and lock.get('hashes') == rep.get('hashes'):
                lock_state = 'locked_waived' if lock.get('waiverReason') else 'locked'
            else:
                lock_state = 'eval_stale'
        updates.append({
            'updateId': uid, 'audience': rep.get('audience', ''), 'statusColor': rep.get('statusColor', ''),
            'wordCount': rep.get('wordCount', 0), 'passed': bool(rep.get('passed', False)),
            'lockState': lock_state, 'hardBlockers': rep.get('hardBlockers', []),
            'waivableExceptions': rep.get('waivableExceptions', []), 'warnings': rep.get('warnings', []),
        })

    sc_sum = sc.get('summary', {})
    return {
        'generatedAt': COMMON.now_iso(), 'asOf': sc.get('asOf') or COMMON.today_iso(),
        'period': sc.get('period', '—'),
        'summary': {
            'specCount': len(specs), 'lockedSpecs': sum(1 for x in specs if x['lockState'] in {'locked', 'locked_waived'}),
            'staleSpecLocks': sum(1 for x in specs if x['evalStale']),
            'metricCount': int(sc_sum.get('metricCount', 0)), 'metricMissCount': int(sc_sum.get('missCount', 0)),
            'northStarMissCount': int(sc_sum.get('northStarMissCount', 0)),
            'okrCount': int(sc_sum.get('okrCount', 0)), 'updateCount': len(updates),
        },
        'specs': specs, 'metrics': sc.get('metrics', []), 'okrs': sc.get('okrs', []), 'updates': updates,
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
    rm_payload = _build_roadmap_payload(data_dir)
    sm_payload = _build_specs_metrics_payload(data_dir)
    b1 = _project_board('roadmap-and-capacity-board', rm_payload, boards_dir / 'roadmap-and-capacity-board')
    b2 = _project_board('specs-and-metrics-board', sm_payload, boards_dir / 'specs-and-metrics-board')
    return {
        'projected': True,
        'boards': {'roadmap-and-capacity-board': str(b1), 'specs-and-metrics-board': str(b2)},
        'roadmapSummary': rm_payload['summary'], 'specsMetricsSummary': sm_payload['summary'],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Project product-management state into shadcn/ui boards.')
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
