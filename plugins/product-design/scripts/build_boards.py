#!/usr/bin/env python3
"""Project product-design state one-way into isolated shadcn/ui boards."""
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

REQUIRED_PARITY_SURFACES = {'typography', 'spacing_layout', 'colors_tokens', 'imagery_assets', 'copy_states'}
INLINE_DATA_RE = re.compile(
    r'(<script\s+id="board-initial-data"\s+type="application/json">)(.*?)(</script>)',
    re.S,
)


def _load_common():
    import importlib.util
    full_name = '_product_design_design_common'
    if full_name in sys.modules:
        return sys.modules[full_name]
    spec = importlib.util.spec_from_file_location(full_name, SCRIPT_DIR / 'design_common.py')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full_name] = mod
    spec.loader.exec_module(mod)
    return mod


COMMON = _load_common()


def _safe_load_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    obj = COMMON.load_json(path)
    return obj if isinstance(obj, dict) else None


def _normalize_contrast_rows(token_rep: dict[str, Any], a11y_rep: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for c in token_rep.get('contrastChecks', []):
        if isinstance(c, dict):
            rows.append({
                'source': 'token',
                'label': f"[{c.get('mode', 'light')}] {c.get('pair', 'pair')}",
                'fg': c.get('fgValue', '—'),
                'bg': c.get('bgValue', '—'),
                'ratio': c.get('ratio'),
                'required': c.get('required', 4.5),
                'passed': bool(c.get('passed', False)),
            })
    for c in a11y_rep.get('contrastResults', []):
        if isinstance(c, dict):
            rows.append({
                'source': 'a11y',
                'label': f"[{c.get('level', 'normal')}] {c.get('name', 'pair')}",
                'fg': c.get('fg', '—'),
                'bg': c.get('bg', '—'),
                'ratio': c.get('ratio'),
                'required': c.get('required', 4.5),
                'passed': bool(c.get('passed', False)),
            })
    return rows


def _build_quality_payload(data_dir: Path) -> dict[str, Any]:
    token_rep = _safe_load_json(data_dir / 'reports/token-audit.json') or {}
    a11y_rep = _safe_load_json(data_dir / 'reports/a11y-audit.json') or {}
    t_sum = token_rep.get('summary', {})
    a_sum = a11y_rep.get('summary', {})
    breaking = token_rep.get('diff', {}).get('breakingTokenChanges', []) if isinstance(token_rep.get('diff'), dict) else []
    token_blockers = list(token_rep.get('hardBlockers', [])) + [
        {'code': 'breaking_token_change', **b} for b in breaking if isinstance(b, dict)
    ]

    parity_items: list[dict[str, Any]] = []
    for p in sorted((data_dir / 'reports').glob('handoff-*.json')):
        rep = _safe_load_json(p)
        if not rep:
            continue
        pqa = rep.get('parityQa')
        if isinstance(pqa, dict):
            checked = {str(s).strip() for s in (pqa.get('surfacesChecked') if isinstance(pqa.get('surfacesChecked'), list) else [])}
            missing_surfaces = sorted(REQUIRED_PARITY_SURFACES - checked)
            open_defects = [
                f for f in (pqa.get('findings') if isinstance(pqa.get('findings'), list) else [])
                if isinstance(f, dict) and str(f.get('severity', '')).upper() in {'P0', 'P1', 'P2'} and str(f.get('status', 'open')).lower() != 'fixed'
            ]
            is_blocked = bool(open_defects) or bool(missing_surfaces) or str(pqa.get('status', '')).lower() != 'passed'
            parity_items.append({
                'specId': rep.get('specId', p.stem), 'title': rep.get('title', rep.get('specId', p.stem)),
                'status': 'blocked' if is_blocked else 'passed', 'viewport': pqa.get('viewport', '—'),
                'surfacesChecked': sorted(checked), 'missingSurfaces': missing_surfaces, 'openDefects': open_defects,
            })

    all_hardcoded = token_rep.get('hardcodedColors', [])
    return {
        'generatedAt': COMMON.now_iso(),
        'asOf': token_rep.get('asOf') or a11y_rep.get('asOf') or COMMON.today_iso(),
        'tokenPassed': token_rep.get('passed', True) if token_rep else None,
        'a11yPassed': a11y_rep.get('passed', True) if a11y_rep else None,
        'noMaterialChange': bool(token_rep.get('noMaterialChange', False)),
        'summary': {
            'totalTokens': int(t_sum.get('totalUniqueTokens', 0)),
            'tokenBlockers': len(token_blockers),
            'breakingTokenChanges': len(breaking),
            'nonSrgbTokens': len(token_rep.get('nonSrgbTokens', [])),
            'hardcodedColors': len(all_hardcoded),
            'missingThemePairs': int(t_sum.get('missingDarkPairCount', 0)) + int(t_sum.get('missingLightPairCount', 0)),
            'a11yP0': int(a_sum.get('p0Count', 0)), 'a11yP1': int(a_sum.get('p1Count', 0)), 'a11yP2': int(a_sum.get('p2Count', 0)),
            'manualChecksRemaining': int(a_sum.get('manualChecksRemaining', 0)),
            'parityBlockedCount': sum(1 for x in parity_items if x['status'] == 'blocked'),
        },
        'tokenBlockers': token_blockers,
        'breakingTokenChanges': breaking,
        'nonSrgbTokens': token_rep.get('nonSrgbTokens', []),
        'contrastChecks': _normalize_contrast_rows(token_rep, a11y_rep),
        'hardcodedColors': all_hardcoded[:50],
        'hardcodedColorsTotal': len(all_hardcoded),
        'missingDarkPairs': token_rep.get('missingDarkPairs', []),
        'missingLightPairs': token_rep.get('missingLightPairs', []),
        'a11yFindings': a11y_rep.get('findings', []),
        'manualChecksRequired': a11y_rep.get('manualChecksRequired', []),
        'automatedCoverageDisclaimer': a11y_rep.get('automatedCoverageDisclaimer', ''),
        'parityQaItems': parity_items,
    }


def _build_research_handoff_payload(data_dir: Path) -> dict[str, Any]:
    reports_dir = data_dir / 'reports'
    studies = [rep for p in sorted(reports_dir.glob('research-*.json')) if (rep := _safe_load_json(p))]
    decisions = COMMON.load_jsonl(data_dir / 'research/decisions.jsonl')
    locks_store = _safe_load_json(data_dir / 'approvals/handoff-locks.json') or {}
    locks = locks_store.get('locks', {}) if isinstance(locks_store.get('locks'), dict) else {}

    handoffs: list[dict[str, Any]] = []
    for p in sorted(reports_dir.glob('handoff-*.json')):
        rep = _safe_load_json(p)
        if not rep:
            continue
        sid = str(rep.get('specId', ''))
        lock = locks.get(sid)
        lock_state, eval_stale, waiver_reason, approved_by = 'unlocked', False, '', ''
        waived_scopes: list[str] = []
        if isinstance(lock, dict):
            approved_by = str(lock.get('approvedBy', ''))
            waiver_reason = str(lock.get('waiverReason', ''))
            waived_scopes = list(lock.get('waivedScopes', []))
            if lock.get('evalHash') == rep.get('evalHash') and lock.get('hashes') == rep.get('hashes'):
                lock_state = 'locked_waived' if waiver_reason else 'locked'
            else:
                lock_state, eval_stale = 'eval_stale', True
        handoffs.append({
            'specId': sid, 'title': rep.get('title', sid), 'phase': rep.get('phase', 'pre_handoff'),
            'asOf': rep.get('asOf', '—'), 'passed': bool(rep.get('passed', False)),
            'requiresWaiver': bool(rep.get('requiresWaiver', False)), 'lockState': lock_state,
            'evalStale': eval_stale, 'approvedBy': approved_by, 'waiverReason': waiver_reason,
            'waivedScopes': waived_scopes, 'evalHash': str(rep.get('evalHash', ''))[:12],
            'summary': rep.get('summary', {}), 'hardBlockers': rep.get('hardBlockers', []),
            'waivableExceptions': rep.get('waivableExceptions', []), 'warnings': rep.get('warnings', []),
            'researchThemeIds': rep.get('researchThemeIds', []), 'handoffChecklist': rep.get('handoffChecklist', {}),
        })

    untrusted_flags = [
        {'studyId': s.get('studyId', ''), **f}
        for s in studies
        for f in (s.get('untrustedDirectiveFlags') if isinstance(s.get('untrustedDirectiveFlags'), list) else [])
        if isinstance(f, dict)
    ]
    return {
        'generatedAt': COMMON.now_iso(), 'asOf': COMMON.today_iso(),
        'summary': {
            'studyCount': len(studies),
            'themeCount': sum(len(s.get('themes', [])) for s in studies),
            'lowSampleStudies': sum(1 for s in studies if s.get('lowSampleWarning')),
            'unverifiedQuotes': sum(int(s.get('summary', {}).get('unverifiedQuoteCount', 0)) for s in studies),
            'untrustedDirectiveFlagCount': len(untrusted_flags),
            'decisionCount': len(decisions), 'handoffCount': len(handoffs),
            'lockedHandoffs': sum(1 for h in handoffs if h['lockState'] in {'locked', 'locked_waived'}),
            'blockedHandoffs': sum(1 for h in handoffs if not h['passed'] and h['lockState'] not in {'locked', 'locked_waived'}),
            'staleLocks': sum(1 for h in handoffs if h['evalStale']),
        },
        'untrustedDirectiveFlags': untrusted_flags, 'studies': studies, 'decisions': decisions, 'handoffs': handoffs,
    }


def _escape_inline_json(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
    return raw.replace('</', '<\\/').replace('<!--', '<\\!--').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')


def _project_board(board_name: str, payload: dict[str, Any], dest_dir: Path) -> Path:
    src_board = BOARDS_SRC / board_name
    if not src_board.is_dir():
        raise ValueError(f'Missing board template: {src_board}')
    dest_assets = dest_dir / 'assets'
    dest_assets.mkdir(parents=True, exist_ok=True)
    for shared_file in ('board-ui.css', 'board-sdk-bridge.js'):
        shutil.copy2(SHARED_SRC / shared_file, dest_assets / shared_file)

    COMMON.atomic_write_text(dest_assets / 'data.json', json.dumps(payload, indent=2, ensure_ascii=False) + '\n')
    safe_inline = _escape_inline_json(payload)
    html_src = (src_board / 'index.html').read_text(encoding='utf-8')
    updated_html, count = INLINE_DATA_RE.subn(lambda m: m.group(1) + safe_inline + m.group(3), html_src, count=1)
    if count != 1:
        raise ValueError(f'{src_board / "index.html"}: missing #board-initial-data script tag')
    COMMON.atomic_write_text(dest_dir / 'index.html', updated_html)
    return dest_dir


def project_boards(data_dir: Path, boards_dir: Path) -> dict[str, Any]:
    COMMON.ensure_data_dir(data_dir)
    q_payload = _build_quality_payload(data_dir)
    rh_payload = _build_research_handoff_payload(data_dir)
    q_dir = _project_board('design-quality-board', q_payload, boards_dir / 'design-quality-board')
    rh_dir = _project_board('research-and-handoff-board', rh_payload, boards_dir / 'research-and-handoff-board')
    return {
        'projected': True,
        'boards': {'design-quality-board': str(q_dir), 'research-and-handoff-board': str(rh_dir)},
        'qualitySummary': q_payload['summary'], 'researchHandoffSummary': rh_payload['summary'],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Project product-design state into shadcn/ui boards.')
    parser.add_argument('data_dir', help='Path to product-design data directory')
    parser.add_argument('--boards-dir', required=True, help='Output root directory for projected Space boards')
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
