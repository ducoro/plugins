#!/usr/bin/env python3
"""Deterministic Decimal RICE/ICE prioritization, sprint capacity, DAG dependency, and snapshot diff engine."""
from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent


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

VALID_HORIZONS = {'now', 'next', 'later'}
VALID_STATUSES = {'not_started', 'in_progress', 'at_risk', 'blocked', 'completed', 'cut'}
ACTIVE_STATUSES = {'not_started', 'in_progress', 'at_risk', 'blocked'}
VALID_CATEGORIES = {'feature', 'tech_health', 'unplanned'}


def _compute_capacity(team: Any) -> tuple[bool, Decimal, list[dict[str, Any]]]:
    if team is None:
        return False, Decimal('0'), []
    if not isinstance(team, list):
        raise ValueError('teamCapacity must be a list')
    total = Decimal('0')
    breakdown: list[dict[str, Any]] = []
    for idx, row in enumerate(team, start=1):
        if not isinstance(row, dict):
            raise ValueError(f'teamCapacity[{idx - 1}]: expected JSON object')
        member = str(row.get('member', f'member-{idx}')).strip() or f'member-{idx}'
        if 'capacityPoints' in row and row['capacityPoints'] is not None:
            pts = COMMON.dec(row['capacityPoints'], f'{member}.capacityPoints')
            if pts < 0:
                raise ValueError(f'{member}.capacityPoints must be >= 0')
        else:
            days = COMMON.dec(row.get('availableDays', 0), f'{member}.availableDays')
            alloc = COMMON.dec(row.get('allocationFactor', 0.7), f'{member}.allocationFactor')
            ppd = COMMON.dec(row.get('pointsPerDay', 1), f'{member}.pointsPerDay')
            if days < 0 or alloc < 0 or alloc > 1 or ppd < 0:
                raise ValueError(f'{member}: invalid capacity parameters')
            pts = days * alloc * ppd
        total += pts
        breakdown.append({'member': member, 'netPoints': COMMON.fmt_dec(pts), 'notes': str(row.get('notes') or '').strip()})
    return True, total, breakdown


def _detect_dag_cycles(items_by_id: dict[str, dict[str, Any]]) -> list[list[str]]:
    state: dict[str, int] = {}
    stack: list[str] = []
    cycles: list[list[str]] = []
    seen_sets: set[tuple[str, ...]] = set()

    def dfs(node: str) -> None:
        state[node] = 1
        stack.append(node)
        for dep in items_by_id[node].get('dependencies', []):
            if dep not in items_by_id:
                continue
            st = state.get(dep, 0)
            if st == 1:
                cyc = stack[stack.index(dep):] + [dep]
                key = tuple(sorted(set(cyc)))
                if key not in seen_sets:
                    seen_sets.add(key)
                    cycles.append(cyc)
            elif st == 0:
                dfs(dep)
        stack.pop()
        state[node] = 2

    for nid in sorted(items_by_id):
        if state.get(nid, 0) == 0:
            dfs(nid)
    return cycles


def _diff_roadmaps(prev: dict[str, Any], cur_items: dict[str, dict[str, Any]], cur_net_cap: str) -> dict[str, Any]:
    prev_list = prev.get('items', []) if isinstance(prev, dict) else []
    prev_map = {str(x['id']): x for x in prev_list if isinstance(x, dict) and x.get('id')}
    added = sorted(set(cur_items.keys()) - set(prev_map.keys()))
    removed = sorted(set(prev_map.keys()) - set(cur_items.keys()))
    changed: list[dict[str, Any]] = []
    for iid in sorted(set(prev_map.keys()) & set(cur_items.keys())):
        p, c = prev_map[iid], cur_items[iid]
        diffs = {}
        for field in ('horizon', 'status', 'effort', 'owner', 'targetDate', 'needByDate', 'riceScore', 'iceScore', 'dependencies'):
            if p.get(field) != c.get(field):
                diffs[field] = {'before': p.get(field), 'after': c.get(field)}
        if diffs:
            changed.append({'id': iid, 'changes': diffs})
    prev_cap = str((prev.get('summary') or {}).get('netCapacity', '')) if isinstance(prev, dict) else ''
    cap_changed = bool(prev_cap and prev_cap != cur_net_cap)
    return {
        'addedItems': added, 'removedItems': removed, 'changedItems': changed,
        'capacityChanged': {'before': prev_cap, 'after': cur_net_cap} if cap_changed else None,
    }


def run_audit(data_dir: Path, roadmap_path: Path, prev_snapshot_path: Path | None = None) -> dict[str, Any]:
    cfg = COMMON.ensure_data_dir(data_dir)
    rm = COMMON.load_json(roadmap_path)
    if not isinstance(rm, dict):
        raise ValueError(f'{roadmap_path}: expected JSON object')
    roadmap_id = COMMON.validate_slug(rm.get('roadmapId', 'roadmap'), 'roadmapId')
    as_of_date = COMMON.parse_iso_date(rm.get('asOf') or COMMON.today_iso(), 'asOf')
    raw_items = rm.get('items')
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError(f'{roadmap_path}: items must be a non-empty list')

    has_team_cap, net_capacity, cap_breakdown = _compute_capacity(rm.get('teamCapacity'))
    blockers: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    items_by_id: dict[str, dict[str, Any]] = {}
    parsed_items: list[dict[str, Any]] = []

    for idx, item in enumerate(raw_items, start=1):
        if not isinstance(item, dict):
            raise ValueError(f'items[{idx - 1}]: expected JSON object')
        iid = COMMON.validate_slug(item.get('id'), f'items[{idx - 1}].id')
        if iid in items_by_id:
            raise ValueError(f'Duplicate roadmap item id: {iid!r}')
        horizon = str(item.get('horizon', 'next')).strip().lower()
        status = str(item.get('status', 'not_started')).strip().lower()
        category = str(item.get('category', 'feature')).strip().lower()
        if horizon not in VALID_HORIZONS:
            raise ValueError(f'{iid}: invalid horizon {horizon!r}')
        if status not in VALID_STATUSES:
            raise ValueError(f'{iid}: invalid status {status!r}')
        if category not in VALID_CATEGORIES:
            raise ValueError(f'{iid}: invalid category {category!r}')

        effort = COMMON.dec(item.get('effort'), f'{iid}.effort')
        if effort <= 0:
            raise ValueError(f'{iid}: effort must be > 0')

        has_rice = all(item.get(k) is not None for k in ('reach', 'impact', 'confidence'))
        rice_score = None
        if has_rice:
            reach = COMMON.dec(item['reach'], f'{iid}.reach')
            impact = COMMON.dec(item['impact'], f'{iid}.impact')
            conf = COMMON.dec(item['confidence'], f'{iid}.confidence')
            if reach < 0 or impact < 0 or conf <= 0 or conf > 1:
                raise ValueError(f'{iid}: reach/impact must be >= 0 and RICE confidence in (0, 1]')
            rice_score = COMMON.fmt_dec((reach * impact * conf) / effort)

        ice_score = None
        if all(item.get(k) is not None for k in ('impact', 'confidence', 'ease')):
            imp = COMMON.dec(item['impact'], f'{iid}.impact')
            ease = COMMON.dec(item['ease'], f'{iid}.ease')
            raw_ice_conf = item.get('iceConfidence') if item.get('iceConfidence') is not None else item['confidence']
            conf = COMMON.dec(raw_ice_conf, f'{iid}.confidence')
            if has_rice and item.get('iceConfidence') is None:
                ice_conf = conf * Decimal('10')
                if imp < 0 or ease < 1 or ease > 10:
                    raise ValueError(f'{iid}: ICE ease must be in 1..10')
            else:
                if imp < 1 or imp > 10 or conf < 1 or conf > 10 or ease < 1 or ease > 10:
                    raise ValueError(f'{iid}: pure ICE impact, confidence, and ease must each be in 1..10')
                ice_conf = conf
            ice_score = COMMON.fmt_dec(imp * ice_conf * ease)

        t_date = COMMON.parse_iso_date(item['targetDate'], f'{iid}.targetDate') if item.get('targetDate') else None
        n_date = COMMON.parse_iso_date(item['needByDate'], f'{iid}.needByDate') if item.get('needByDate') else None
        if t_date and n_date and n_date > t_date:
            warnings.append({'code': 'need_by_after_target', 'itemId': iid,
                             'detail': f'Item {iid} needByDate {n_date.isoformat()} is after targetDate {t_date.isoformat()}'})

        raw_deps = item.get('dependencies')
        if raw_deps is None:
            deps: list[str] = []
        elif isinstance(raw_deps, list) and all(isinstance(d, str) for d in raw_deps):
            deps = [d.strip() for d in raw_deps if d.strip()]
        else:
            raise ValueError(f'{iid}.dependencies must be a list of item ID strings')

        owner = str(item.get('owner') or '').strip()
        rec = {
            'id': iid, 'title': str(item.get('title') or iid).strip(),
            'horizon': horizon, 'status': status, 'category': category,
            'owner': owner, 'effort': COMMON.fmt_dec(effort),
            'riceScore': rice_score, 'iceScore': ice_score,
            'targetDate': t_date.isoformat() if t_date else '',
            'needByDate': n_date.isoformat() if n_date else '',
            'dependencies': deps,
            '_effortDec': effort, '_targetDateObj': t_date, '_needByDateObj': n_date,
        }
        items_by_id[iid] = rec
        parsed_items.append(rec)

        if horizon == 'now' and status in ACTIVE_STATUSES:
            if not owner:
                blockers.append({'code': 'missing_owner', 'itemId': iid, 'detail': f'Active "now" item {iid} has no owner'})
            if t_date and t_date < as_of_date:
                blockers.append({'code': 'overdue_active_item', 'itemId': iid, 'targetDate': t_date.isoformat(),
                                 'detail': f'Active item {iid} targetDate {t_date.isoformat()} is past asOf {as_of_date.isoformat()}'})
        if status == 'blocked':
            warnings.append({'code': 'item_blocked', 'itemId': iid, 'detail': f'Item {iid} ({rec["title"]}) is marked blocked'})

    for cyc in _detect_dag_cycles(items_by_id):
        blockers.append({'code': 'circular_dependency', 'cycle': cyc, 'detail': f'Dependency cycle detected: {" -> ".join(cyc)}'})

    for iid, rec in items_by_id.items():
        for dep in rec['dependencies']:
            if dep not in items_by_id:
                blockers.append({'code': 'dangling_dependency', 'itemId': iid, 'missingDep': dep,
                                 'detail': f'Item {iid} depends on unknown item {dep!r}'})
                continue
            up = items_by_id[dep]
            if rec['status'] in ACTIVE_STATUSES and up['status'] == 'cut':
                blockers.append({'code': 'depends_on_cut_item', 'itemId': iid, 'dependencyId': dep,
                                 'detail': f'Active item {iid} depends on cut item {dep}'})
            dates = [d for d in (rec['_needByDateObj'], rec['_targetDateObj']) if d is not None]
            cutoff = min(dates) if dates else None
            if up['_targetDateObj'] and cutoff and up['_targetDateObj'] > cutoff:
                blockers.append({
                    'code': 'deadline_inversion', 'itemId': iid, 'dependencyId': dep,
                    'upstreamTarget': up['targetDate'], 'downstreamCutoff': cutoff.isoformat(),
                    'detail': f'Upstream {dep} finishes {up["targetDate"]} AFTER downstream {iid} needs it ({cutoff.isoformat()})',
                })

    now_active = [r for r in parsed_items if r['horizon'] == 'now' and r['status'] in ACTIVE_STATUSES]
    committed_load = sum((r['_effortDec'] for r in now_active), Decimal('0'))
    max_load = COMMON.dec(cfg['maxSprintLoadPct'], 'maxSprintLoadPct')
    warn_load = COMMON.dec(cfg['warnSprintLoadPct'], 'warnSprintLoadPct')
    load_pct_str: str | None = None

    if not has_team_cap:
        warnings.append({'code': 'missing_team_capacity', 'detail': 'teamCapacity not provided; sprint load cannot be verified'})
    elif net_capacity == 0:
        if committed_load > 0:
            blockers.append({
                'code': 'capacity_overcommitted', 'committedLoad': COMMON.fmt_dec(committed_load),
                'netCapacity': '0.00', 'loadPct': None,
                'detail': f'Committed "now" load {COMMON.fmt_dec(committed_load)} pts exceeds 0.00 net team capacity',
            })
        else:
            load_pct_str = '0.00'
    else:
        load_pct = committed_load / net_capacity * Decimal('100')
        load_pct_str = COMMON.fmt_dec(load_pct)
        if load_pct > max_load:
            blockers.append({
                'code': 'capacity_overcommitted', 'committedLoad': COMMON.fmt_dec(committed_load),
                'netCapacity': COMMON.fmt_dec(net_capacity), 'loadPct': load_pct_str,
                'detail': f'Committed "now" load {COMMON.fmt_dec(committed_load)} pts is {load_pct_str}% of net capacity {COMMON.fmt_dec(net_capacity)} (cap {max_load}%)',
            })
        elif load_pct > warn_load:
            buf = COMMON.fmt_dec(Decimal('100') - warn_load, 0)
            warnings.append({
                'code': 'thin_capacity_buffer', 'loadPct': load_pct_str,
                'detail': f'Sprint load {load_pct_str}% leaves <{buf}% interrupt buffer (warn threshold {warn_load}%)',
            })

    mix_pts = {c: sum((r['_effortDec'] for r in now_active if r['category'] == c), Decimal('0')) for c in VALID_CATEGORIES}
    mix_pct = {c: COMMON.fmt_dec((mix_pts[c] / committed_load * Decimal('100')) if committed_load > 0 else Decimal('0')) for c in VALID_CATEGORIES}
    if committed_load > 0 and Decimal(mix_pct['tech_health']) < COMMON.dec(cfg['minTechHealthPct'], 'minTechHealthPct'):
        warnings.append({'code': 'tech_health_underallocated', 'techHealthPct': mix_pct['tech_health'],
                         'detail': f'Tech health allocation is {mix_pct["tech_health"]}% (below {cfg["minTechHealthPct"]}% floor)'})

    clean_items = [{k: v for k, v in r.items() if not k.startswith('_')} for r in parsed_items]
    clean_items.sort(key=lambda x: (Decimal(x['riceScore']) if x['riceScore'] is not None else Decimal('-1')), reverse=True)

    diff_summary: dict[str, Any] = {'addedItems': [], 'removedItems': [], 'changedItems': [], 'capacityChanged': None}
    no_material_change = False
    if prev_snapshot_path is not None:
        prev = COMMON.load_json(prev_snapshot_path)
        diff_summary = _diff_roadmaps(prev, {x['id']: x for x in clean_items}, COMMON.fmt_dec(net_capacity))
        no_material_change = (
            not diff_summary['addedItems'] and not diff_summary['removedItems']
            and not diff_summary['changedItems'] and not diff_summary['capacityChanged'] and not blockers
        )

    return {
        'schemaVersion': '1.0.0', 'generatedAt': COMMON.now_iso(), 'asOf': as_of_date.isoformat(),
        'roadmapId': roadmap_id, 'sprintName': str(rm.get('sprintName') or '').strip(),
        'sourceHash': COMMON.sha256_file(roadmap_path),
        'passed': len(blockers) == 0, 'noMaterialChange': no_material_change,
        'summary': {
            'totalItems': len(clean_items), 'nowActiveCount': len(now_active),
            'blockedItemCount': sum(1 for r in clean_items if r['status'] == 'blocked'),
            'nowBlockedItemCount': sum(1 for r in now_active if r['status'] == 'blocked'),
            'atRiskItemCount': sum(1 for r in clean_items if r['status'] == 'at_risk'),
            'netCapacity': COMMON.fmt_dec(net_capacity), 'committedLoad': COMMON.fmt_dec(committed_load),
            'loadPct': load_pct_str, 'maxSprintLoadPct': COMMON.fmt_dec(max_load, 0),
            'warnSprintLoadPct': COMMON.fmt_dec(warn_load, 0),
            'allocationPct': mix_pct, 'blockerCount': len(blockers), 'warningCount': len(warnings),
        },
        'capacityBreakdown': cap_breakdown, 'blockers': blockers, 'warnings': warnings,
        'items': clean_items, 'diff': diff_summary,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Audit roadmap RICE/ICE scores, sprint capacity, and DAG dependencies.')
    sub = parser.add_subparsers(dest='cmd', required=True)
    p_init = sub.add_parser('init', help='Initialize product-management data directory.')
    p_init.add_argument('data_dir')
    p_audit = sub.add_parser('audit', help='Audit roadmap.json for capacity, dependencies, and RICE/ICE.')
    p_audit.add_argument('data_dir')
    p_audit.add_argument('--roadmap', required=True)
    p_audit.add_argument('--prev-snapshot')
    p_audit.add_argument('--out')
    args = parser.parse_args(argv)
    try:
        data_dir = Path(args.data_dir)
        if args.cmd == 'init':
            cfg = COMMON.ensure_data_dir(data_dir)
            print(json.dumps({'initialized': True, 'dataDir': str(data_dir), 'schemaVersion': cfg['schemaVersion']}))
            return 0
        report = run_audit(data_dir, Path(args.roadmap), Path(args.prev_snapshot) if args.prev_snapshot else None)
        out_path = Path(args.out) if args.out else (data_dir / 'reports/roadmap-audit.json')
        COMMON.atomic_write_json(out_path, report)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report['passed'] else 2
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
