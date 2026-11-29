#!/usr/bin/env python3
"""Zero-dependency tabular dataset profiler (CSV/TSV/JSONL) for completeness, PK uniqueness, skew, outliers, and period gaps."""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections import Counter
from datetime import timedelta
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent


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

SENTINEL_STRINGS = {'n/a', 'na', 'tbd', 'unknown', 'none', 'null', 'nan', 'missing', '999999', '-999', '1970-01-01', '9999-12-31'}


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[int(k)]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def _completeness_tier(raw_pct: float, warn_pct: float, sparse_pct: float) -> str:
    if raw_pct > 99.0:
        return 'complete'
    if raw_pct >= warn_pct:
        return 'mostly_complete'
    if raw_pct >= sparse_pct:
        return 'incomplete'
    return 'sparse'


def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, str) and not val.strip():
        return True
    return False


def _try_float(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(val) else None
    s = str(val).strip().replace(',', '')
    if not s:
        return None
    try:
        x = float(s)
        return x if math.isfinite(x) else None
    except ValueError:
        return None


def profile_dataset(
    data_dir: Path,
    input_path: Path,
    pk_col: str | None = None,
    date_col: str | None = None,
    as_of: str | None = None,
) -> dict[str, Any]:
    cfg = COMMON.ensure_data_dir(data_dir)
    cols, rows = COMMON.read_tabular(input_path)
    as_of_date = COMMON.parse_iso_date(as_of or COMMON.today_iso(), 'asOf')
    row_count = len(rows)

    blockers: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    if row_count == 0:
        blockers.append({'code': 'empty_dataset', 'detail': f'{input_path.name} contains 0 data rows'})

    if pk_col and pk_col not in cols:
        raise ValueError(f'Primary key column {pk_col!r} not found in {cols}')
    if date_col and date_col not in cols:
        raise ValueError(f'Date column {date_col!r} not found in {cols}')

    col_profiles: list[dict[str, Any]] = []
    skew_threshold = float(cfg['severeSkewRatio'])
    warn_pct = float(cfg['completenessWarnPct'])
    sparse_pct = float(cfg['completenessSparsePct'])

    for col in cols:
        raw_vals = [r.get(col) for r in rows]
        non_null = [v for v in raw_vals if not _is_missing(v)]
        null_count = row_count - len(non_null)
        raw_pct = (len(non_null) / row_count) * 100.0 if row_count > 0 else 0.0
        comp_pct = round(raw_pct, 2)
        tier = _completeness_tier(raw_pct, warn_pct, sparse_pct)

        if tier in {'incomplete', 'sparse'}:
            warnings.append({
                'code': f'column_{tier}', 'column': col, 'completenessPct': comp_pct,
                'detail': f'Column "{col}" is {tier} ({comp_pct}% non-null; {null_count} nulls)',
            })

        str_vals = [str(v) for v in non_null]
        sentinels = [s for s in str_vals if s.strip().lower() in SENTINEL_STRINGS]
        if sentinels:
            top_s = Counter(s.strip() for s in sentinels).most_common(3)
            warnings.append({
                'code': 'placeholder_sentinel_values', 'column': col, 'count': len(sentinels),
                'examples': [k for k, _ in top_s],
                'detail': f'Column "{col}" has {len(sentinels)} placeholder/sentinel value(s): {[k for k, _ in top_s]}',
            })

        # Primary key check
        distinct_count = len(set(str_vals))
        if col == pk_col:
            if null_count > 0:
                blockers.append({'code': 'null_primary_key', 'column': col, 'nullCount': null_count,
                                 'detail': f'Primary key "{col}" has {null_count} null value(s)'})
            dup_count = len(non_null) - distinct_count
            if dup_count > 0:
                dups = [k for k, c in Counter(str_vals).items() if c > 1][:5]
                blockers.append({'code': 'duplicate_primary_key', 'column': col, 'duplicateRows': dup_count,
                                 'sampleDuplicates': dups,
                                 'detail': f'Primary key "{col}" has {dup_count} duplicate row(s), e.g. {dups}'})

        # Numeric inference & distribution
        nums = [_try_float(v) for v in non_null]
        valid_nums = [x for x in nums if x is not None]
        is_numeric = len(non_null) > 0 and (len(valid_nums) / len(non_null)) >= 0.95
        num_stats: dict[str, Any] | None = None
        if is_numeric and valid_nums:
            sv = sorted(valid_nums)
            mean_v = statistics.fmean(sv)
            med_v = statistics.median(sv)
            stdev_v = statistics.stdev(sv) if len(sv) >= 2 else 0.0
            q1 = _percentile(sv, 25)
            q3 = _percentile(sv, 75)
            iqr = q3 - q1
            low_f, high_f = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            outliers = [x for x in sv if x < low_f or x > high_f] if iqr > 0 else []
            denom_scale = abs(med_v) if abs(med_v) >= 1e-9 else max(stdev_v, 1e-9)
            skew_ratio = abs(mean_v - med_v) / denom_scale if len(sv) >= 5 else 0.0
            num_stats = {
                'min': round(sv[0], 4), 'max': round(sv[-1], 4), 'mean': round(mean_v, 4),
                'median': round(med_v, 4), 'stdev': round(stdev_v, 4), 'iqr': round(iqr, 4),
                'p1': round(_percentile(sv, 1), 4), 'p5': round(_percentile(sv, 5), 4),
                'p25': round(q1, 4), 'p75': round(q3, 4), 'p95': round(_percentile(sv, 95), 4),
                'p99': round(_percentile(sv, 99), 4), 'outlierCount': len(outliers),
                'skewRatio': round(skew_ratio, 4),
            }
            if outliers:
                warnings.append({'code': 'iqr_outliers_detected', 'column': col, 'outlierCount': len(outliers),
                                 'detail': f'Column "{col}" has {len(outliers)} IQR outlier(s)'})
            if skew_ratio > skew_threshold:
                warnings.append({'code': 'severe_skew_detected', 'column': col, 'mean': round(mean_v, 4), 'median': round(med_v, 4),
                                 'skewRatio': round(skew_ratio, 4),
                                 'detail': f'Column "{col}" is severely skewed (mean={mean_v:.2f} vs median={med_v:.2f}); prefer median/percentiles'})
        else:
            # String casing / whitespace consistency check
            norm_groups: dict[str, set[str]] = {}
            for s in str_vals:
                key = s.strip().lower()
                if key:
                    norm_groups.setdefault(key, set()).add(s)
            inconsistent = [sorted(vs) for vs in norm_groups.values() if len(vs) > 1][:5]
            if inconsistent:
                warnings.append({
                    'code': 'string_casing_or_whitespace_inconsistency', 'column': col, 'examples': inconsistent,
                    'detail': f'Column "{col}" has inconsistent case/whitespace variants: {inconsistent}',
                })

        # Date profiling if explicitly designated or >=95% parseable ISO dates
        parsed_dates = [d for s in str_vals if (d := COMMON.try_parse_date(s)) is not None]
        is_date_col = col == date_col or (len(non_null) > 0 and (len(parsed_dates) / len(non_null)) >= 0.95 and not is_numeric)
        date_stats: dict[str, Any] | None = None
        if is_date_col and parsed_dates:
            uniq_dates = sorted(set(parsed_dates))
            min_d, max_d = uniq_dates[0], uniq_dates[-1]
            future = [d.isoformat() for d in uniq_dates if d > as_of_date]
            if future:
                warnings.append({'code': 'future_dates_detected', 'column': col, 'count': len(future), 'maxDate': max_d.isoformat(),
                                 'detail': f'Column "{col}" has {len(future)} date(s) after asOf {as_of_date.isoformat()}'})
            gaps = 0
            if len(uniq_dates) >= 3:
                span = (max_d - min_d).days + 1
                if span <= 3650:
                    gaps = max(0, span - len(uniq_dates))
                    if gaps > 0:
                        warnings.append({'code': 'date_series_gaps', 'column': col, 'missingDays': gaps,
                                         'detail': f'Date column "{col}" is missing {gaps} calendar day(s) between {min_d.isoformat()} and {max_d.isoformat()}'})
            # Trailing incomplete period heuristic: latest date is within same week/month as asOf and row count drops >40%
            day_counts = Counter(parsed_dates)
            trailing_incomplete = False
            if len(uniq_dates) >= 4:
                prev_counts = [day_counts[d] for d in uniq_dates[:-1]]
                med_cnt = statistics.median(prev_counts)
                last_cnt = day_counts[max_d]
                if max_d >= (as_of_date - timedelta(days=1)) and med_cnt > 0 and last_cnt < 0.6 * med_cnt:
                    trailing_incomplete = True
                    warnings.append({
                        'code': 'trailing_incomplete_period', 'column': col, 'lastDate': max_d.isoformat(),
                        'lastDateRows': last_cnt, 'medianDailyRows': round(med_cnt, 1),
                        'detail': f'Final date {max_d.isoformat()} has {last_cnt} rows vs median {med_cnt:.1f}; possible incomplete period',
                    })
            date_stats = {
                'minDate': min_d.isoformat(), 'maxDate': max_d.isoformat(), 'distinctDays': len(uniq_dates),
                'missingDays': gaps, 'futureDateCount': len(future), 'trailingIncomplete': trailing_incomplete,
            }

        col_type = 'date' if date_stats else ('numeric' if num_stats else 'string')
        col_profiles.append({
            'name': col, 'type': col_type, 'nullCount': null_count, 'completenessPct': comp_pct,
            'completenessTier': tier, 'distinctCount': distinct_count,
            'numeric': num_stats, 'temporal': date_stats,
        })

    return {
        'schemaVersion': '1.0.0', 'generatedAt': COMMON.now_iso(), 'asOf': as_of_date.isoformat(),
        'dataset': input_path.name, 'sourceHash': COMMON.sha256_file(input_path),
        'primaryKey': pk_col or '', 'dateColumn': date_col or '',
        'passed': len(blockers) == 0,
        'summary': {
            'rowCount': row_count, 'columnCount': len(cols),
            'blockerCount': len(blockers), 'warningCount': len(warnings),
            'incompleteColumnCount': sum(1 for c in col_profiles if c['completenessTier'] in {'incomplete', 'sparse'}),
        },
        'blockers': blockers, 'warnings': warnings, 'columns': col_profiles,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Zero-dependency CSV/TSV/JSONL dataset profiler.')
    sub = parser.add_subparsers(dest='cmd', required=True)
    p_init = sub.add_parser('init')
    p_init.add_argument('data_dir')

    p_aud = sub.add_parser('audit')
    p_aud.add_argument('data_dir')
    p_aud.add_argument('--input', required=True)
    p_aud.add_argument('--pk')
    p_aud.add_argument('--date-col')
    p_aud.add_argument('--as-of')
    p_aud.add_argument('--out')

    args = parser.parse_args(argv)
    try:
        dd = Path(args.data_dir)
        if args.cmd == 'init':
            cfg = COMMON.ensure_data_dir(dd)
            print(json.dumps({'initialized': True, 'dataDir': str(dd), 'schemaVersion': cfg['schemaVersion']}))
            return 0
        rep = profile_dataset(dd, Path(args.input), args.pk, args.date_col, args.as_of)
        out_p = Path(args.out) if args.out else (dd / 'reports/profile-audit.json')
        COMMON.atomic_write_json(out_p, rep)
        print(json.dumps(rep, indent=2, ensure_ascii=False))
        return 0 if rep['passed'] else 2
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
