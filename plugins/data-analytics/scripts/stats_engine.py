#!/usr/bin/env python3
"""Pure stdlib statistical & experiment engine: A/B proportions, exact Student-t Welch test, Simpson's paradox, trend anomalies."""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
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


def two_tailed_p_from_z(z: float) -> float:
    return math.erfc(abs(z) / math.sqrt(2.0))


def _betacf(a: float, b: float, x: float) -> float:
    """Modified Lentz continued fraction for regularized incomplete beta I_x(a, b)."""
    fpmin = 1e-30
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, 201):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        c = 1.0 + aa / c
        if abs(d) < fpmin:
            d = fpmin
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        c = 1.0 + aa / c
        if abs(d) < fpmin:
            d = fpmin
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < 1e-12:
            break
    return h


def _regularized_incomplete_beta(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def two_tailed_p_from_t(t_stat: float, df: float) -> float:
    """Exact two-tailed Student-t p-value for all df > 0 via I_{df/(df+t^2)}(df/2, 1/2)."""
    if df <= 0.0:
        return 1.0
    x = df / (df + t_stat * t_stat)
    return max(0.0, min(1.0, _regularized_incomplete_beta(df / 2.0, 0.5, x)))


def _normal_z_for_alpha(alpha: float) -> float:
    lo, hi = 0.0, 12.0
    for _ in range(90):
        mid = (lo + hi) / 2.0
        if two_tailed_p_from_z(mid) > alpha:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def run_ab_proportion(
    data_dir: Path,
    control_n: int,
    control_conv: int,
    treatment_n: int,
    treatment_conv: int,
    alpha: float | None = None,
    num_tests: int = 1,
    min_effect_pp: float = 0.0,
) -> dict[str, Any]:
    cfg = COMMON.ensure_data_dir(data_dir)
    if control_n <= 0 or treatment_n <= 0:
        raise ValueError('Sample sizes control_n and treatment_n must be > 0')
    if control_conv < 0 or control_conv > control_n or treatment_conv < 0 or treatment_conv > treatment_n:
        raise ValueError('Conversions must be between 0 and sample size')
    if num_tests < 1:
        raise ValueError('--num-tests must be >= 1')
    if not math.isfinite(min_effect_pp) or min_effect_pp < 0.0:
        raise ValueError('--min-effect-pp must be finite and >= 0')
    base_alpha = float(alpha if alpha is not None else cfg['defaultAlpha'])
    if not (0.0 < base_alpha < 0.5):
        raise ValueError('alpha must be in (0, 0.5)')
    adj_alpha = base_alpha / float(num_tests)

    p1 = control_conv / control_n
    p2 = treatment_conv / treatment_n
    diff = p2 - p1
    diff_pp = diff * 100.0
    rel_lift_pct = ((p2 - p1) / p1 * 100.0) if p1 > 0 else None

    p_pool = (control_conv + treatment_conv) / (control_n + treatment_n)
    se_pool = math.sqrt(max(p_pool * (1.0 - p_pool) * (1.0 / control_n + 1.0 / treatment_n), 0.0))
    z_stat = (diff / se_pool) if se_pool > 0 else 0.0
    p_val = two_tailed_p_from_z(z_stat) if se_pool > 0 else 1.0

    se_unpooled = math.sqrt(max(p1 * (1.0 - p1) / control_n + p2 * (1.0 - p2) / treatment_n, 0.0))
    z_crit = _normal_z_for_alpha(base_alpha)
    ci_pp = [round((diff - z_crit * se_unpooled) * 100.0, 4), round((diff + z_crit * se_unpooled) * 100.0, 4)]
    conf_level_pct = round((1.0 - base_alpha) * 100.0, 2)
    bonf_ci_pp = None
    if num_tests > 1:
        z_bonf = _normal_z_for_alpha(adj_alpha)
        bonf_ci_pp = [round((diff - z_bonf * se_unpooled) * 100.0, 4), round((diff + z_bonf * se_unpooled) * 100.0, 4)]

    min_events = int(cfg['minEventsPerArm'])
    min_n = int(cfg['minSamplePerArm'])
    warnings: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    underpowered = (
        control_conv < min_events or treatment_conv < min_events
        or control_n < min_n or treatment_n < min_n
    )
    if underpowered:
        blockers.append({
            'code': 'underpowered_sample',
            'detail': f'Underpowered: require >= {min_events} events & >= {min_n} samples per arm (got control={control_conv}/{control_n}, treatment={treatment_conv}/{treatment_n})',
        })
    if num_tests > 1:
        warnings.append({'code': 'bonferroni_applied', 'numTests': num_tests, 'adjustedAlpha': round(adj_alpha, 6),
                         'detail': f'Bonferroni correction applied for {num_tests} tests (adjusted alpha={adj_alpha:.6f}; inspect bonferroniCiPp)'})

    stat_sig = (not underpowered) and (p_val < adj_alpha)
    prac_sig = stat_sig and (abs(diff_pp) >= min_effect_pp)
    if underpowered:
        verdict = 'inconclusive_underpowered'
    elif stat_sig and prac_sig:
        verdict = 'statistically_and_practically_significant'
    elif stat_sig:
        verdict = 'statistically_significant_but_trivial'
    else:
        verdict = 'not_significant'

    return {
        'schemaVersion': '1.0.0', 'generatedAt': COMMON.now_iso(), 'analysisType': 'ab_proportion',
        'passed': len(blockers) == 0,
        'verdict': verdict,
        'control': {'n': control_n, 'conversions': control_conv, 'ratePct': round(p1 * 100.0, 4)},
        'treatment': {'n': treatment_n, 'conversions': treatment_conv, 'ratePct': round(p2 * 100.0, 4)},
        'liftPp': round(diff_pp, 4), 'relativeLiftPct': round(rel_lift_pct, 4) if rel_lift_pct is not None else None,
        'confidenceLevelPct': conf_level_pct, 'ciPp': ci_pp, 'ci95Pp': ci_pp, 'bonferroniCiPp': bonf_ci_pp,
        'zStat': round(z_stat, 4), 'pValue': round(p_val, 6),
        'alpha': base_alpha, 'adjustedAlpha': round(adj_alpha, 6), 'numTests': num_tests,
        'minEffectPp': min_effect_pp, 'statisticallySignificant': stat_sig, 'practicallySignificant': prac_sig,
        'blockers': blockers, 'warnings': warnings,
    }


def run_two_sample_mean(
    data_dir: Path,
    input_path: Path,
    group_col: str,
    value_col: str,
    control_label: str,
    treatment_label: str,
    alpha: float | None = None,
) -> dict[str, Any]:
    cfg = COMMON.ensure_data_dir(data_dir)
    cols, rows = COMMON.read_tabular(input_path)
    if group_col not in cols or value_col not in cols:
        raise ValueError(f'Missing required columns {group_col!r} / {value_col!r} in {cols}')
    base_alpha = float(alpha if alpha is not None else cfg['defaultAlpha'])
    if not (0.0 < base_alpha < 0.5):
        raise ValueError('alpha must be in (0, 0.5)')

    g_ctrl: list[float] = []
    g_trt: list[float] = []
    for r in rows:
        g = str(r.get(group_col) or '').strip()
        if g not in {control_label, treatment_label}:
            continue
        raw_v = r.get(value_col)
        if raw_v is None or str(raw_v).strip() == '':
            continue
        val = float(str(raw_v).strip().replace(',', ''))
        if not math.isfinite(val):
            continue
        if g == control_label:
            g_ctrl.append(val)
        else:
            g_trt.append(val)

    if len(g_ctrl) < 2 or len(g_trt) < 2:
        raise ValueError(f'Need >=2 numeric observations per arm (got control={len(g_ctrl)}, treatment={len(g_trt)})')

    m1, m2 = statistics.fmean(g_ctrl), statistics.fmean(g_trt)
    v1, v2 = statistics.variance(g_ctrl), statistics.variance(g_trt)
    med1, med2 = statistics.median(g_ctrl), statistics.median(g_trt)
    n1, n2 = len(g_ctrl), len(g_trt)
    se = math.sqrt(v1 / n1 + v2 / n2)

    warnings: list[dict[str, Any]] = []
    if se == 0.0:
        df = float(n1 + n2 - 2)
        if abs(m2 - m1) < 1e-12:
            t_stat, p_val = 0.0, 1.0
        else:
            t_stat = float('inf') if m2 > m1 else float('-inf')
            p_val = 0.0
            warnings.append({'code': 'zero_variance_arms', 'detail': 'Both arms have zero variance with distinct means; inspect data for synthetic/constant values'})
    else:
        t_stat = (m2 - m1) / se
        num = (v1 / n1 + v2 / n2) ** 2
        den = ((v1 / n1) ** 2) / (n1 - 1) + ((v2 / n2) ** 2) / (n2 - 1)
        df = (num / den) if den > 0 else float(n1 + n2 - 2)
        p_val = two_tailed_p_from_t(t_stat, df)

    skew_thr = float(cfg['severeSkewRatio'])
    for name, mean_v, med_v, var_v in ((control_label, m1, med1, v1), (treatment_label, m2, med2, v2)):
        scale = abs(med_v) if abs(med_v) >= 1e-9 else max(math.sqrt(var_v), 1e-9)
        sr = abs(mean_v - med_v) / scale
        if sr > skew_thr:
            warnings.append({'code': 'arm_severe_skew', 'arm': name, 'mean': round(mean_v, 4), 'median': round(med_v, 4),
                             'detail': f'Arm "{name}" is severely skewed (mean={mean_v:.2f} vs median={med_v:.2f}); consider non-parametric check'})
    if n1 < 30 or n2 < 30:
        warnings.append({'code': 'small_sample_mean_test', 'controlN': n1, 'treatmentN': n2,
                         'detail': 'Sample size < 30 in at least one arm; check normality/outliers carefully'})

    sig = p_val < base_alpha
    return {
        'schemaVersion': '1.0.0', 'generatedAt': COMMON.now_iso(), 'analysisType': 'two_sample_mean',
        'passed': True, 'verdict': 'statistically_significant' if sig else 'not_significant',
        'control': {'label': control_label, 'n': n1, 'mean': round(m1, 4), 'median': round(med1, 4), 'stdev': round(math.sqrt(v1), 4)},
        'treatment': {'label': treatment_label, 'n': n2, 'mean': round(m2, 4), 'median': round(med2, 4), 'stdev': round(math.sqrt(v2), 4)},
        'meanDiff': round(m2 - m1, 4), 'tStat': round(t_stat, 4) if math.isfinite(t_stat) else str(t_stat),
        'welchDf': round(df, 2), 'pValue': round(p_val, 6), 'alpha': base_alpha,
        'statisticallySignificant': sig, 'blockers': [], 'warnings': warnings,
    }


def run_simpson_check(data_dir: Path, input_path: Path) -> dict[str, Any]:
    COMMON.ensure_data_dir(data_dir)
    doc = COMMON.load_json(input_path)
    if not isinstance(doc, dict) or not isinstance(doc.get('segments'), list) or len(doc['segments']) < 2:
        raise ValueError(f'{input_path}: expected object with >=2 segments')

    tot_cn = tot_cc = tot_tn = tot_tc = 0
    seg_results: list[dict[str, Any]] = []
    seg_signs: list[int] = []
    for idx, s in enumerate(doc['segments'], start=1):
        if not isinstance(s, dict):
            raise ValueError(f'segments[{idx - 1}]: expected object')
        name = str(s.get('segment') or f'seg-{idx}').strip()
        cn, cc = int(s['controlN']), int(s['controlConv'])
        tn, tc = int(s['treatmentN']), int(s['treatmentConv'])
        if cn <= 0 or tn <= 0 or cc < 0 or cc > cn or tc < 0 or tc > tn:
            raise ValueError(f'Segment "{name}" has invalid counts')
        tot_cn += cn
        tot_cc += cc
        tot_tn += tn
        tot_tc += tc
        r_c, r_t = cc / cn, tc / tn
        lift_pp = (r_t - r_c) * 100.0
        sign = 1 if lift_pp > 1e-9 else (-1 if lift_pp < -1e-9 else 0)
        if sign != 0:
            seg_signs.append(sign)
        seg_results.append({
            'segment': name, 'controlN': cn, 'controlRatePct': round(r_c * 100.0, 4),
            'treatmentN': tn, 'treatmentRatePct': round(r_t * 100.0, 4), 'liftPp': round(lift_pp, 4),
        })

    agg_c, agg_t = tot_cc / tot_cn, tot_tc / tot_tn
    agg_lift_pp = (agg_t - agg_c) * 100.0
    agg_sign = 1 if agg_lift_pp > 1e-9 else (-1 if agg_lift_pp < -1e-9 else 0)

    paradox = bool(seg_signs) and agg_sign != 0 and all(sg == -agg_sign for sg in seg_signs)
    blockers: list[dict[str, Any]] = []
    if paradox:
        blockers.append({
            'code': 'simpsons_paradox_detected', 'aggregateLiftPp': round(agg_lift_pp, 4),
            'detail': f'Aggregate lift ({agg_lift_pp:+.2f} pp) reverses direction in EVERY segment due to mix-shift; do not report pooled result alone',
        })
    return {
        'schemaVersion': '1.0.0', 'generatedAt': COMMON.now_iso(), 'analysisType': 'simpson_check',
        'experimentId': str(doc.get('experimentId') or input_path.stem),
        'passed': not paradox, 'simpsonsParadoxDetected': paradox,
        'aggregate': {
            'controlN': tot_cn, 'controlRatePct': round(agg_c * 100.0, 4),
            'treatmentN': tot_tn, 'treatmentRatePct': round(agg_t * 100.0, 4),
            'liftPp': round(agg_lift_pp, 4),
        },
        'segments': seg_results, 'blockers': blockers, 'warnings': [],
    }


def run_trend_anomalies(
    data_dir: Path, input_path: Path, date_col: str, value_col: str, as_of: str | None = None,
) -> dict[str, Any]:
    cfg = COMMON.ensure_data_dir(data_dir)
    cols, rows = COMMON.read_tabular(input_path)
    if date_col not in cols or value_col not in cols:
        raise ValueError(f'Missing {date_col!r} or {value_col!r} in {cols}')
    as_of_date = COMMON.parse_iso_date(as_of or COMMON.today_iso(), 'asOf')
    z_thr = float(cfg['anomalyZThreshold'])

    pts: list[tuple[Any, float]] = []
    for r in rows:
        d = COMMON.try_parse_date(str(r.get(date_col) or ''))
        raw = r.get(value_col)
        if d is None or raw is None or str(raw).strip() == '':
            continue
        val = float(str(raw).strip().replace(',', ''))
        if math.isfinite(val):
            pts.append((d, val))
    pts.sort(key=lambda x: x[0])
    if len(pts) < 5:
        raise ValueError(f'Need >=5 dated points for trend anomaly detection (got {len(pts)})')

    anomalies: list[dict[str, Any]] = []
    for i in range(4, len(pts)):
        win = [v for _, v in pts[max(0, i - 7):i]]
        mean_w = statistics.fmean(win)
        med_w = statistics.median(win)
        mad_w = statistics.median([abs(v - med_w) for v in win])
        sd_w = statistics.stdev(win) if len(win) >= 2 else 0.0
        d_i, v_i = pts[i]
        if sd_w == 0.0:
            if abs(v_i - mean_w) > 1e-12:
                anomalies.append({
                    'date': d_i.isoformat(), 'value': round(v_i, 4), 'rollingMean': round(mean_w, 4),
                    'rollingMedian': round(med_w, 4), 'zScore': None, 'madZScore': None,
                    'direction': 'spike' if v_i > mean_w else 'drop', 'reason': 'constant_baseline_departure',
                })
            continue
        z = (v_i - mean_w) / sd_w
        mad_z = (0.6745 * (v_i - med_w) / mad_w) if mad_w > 0 else None
        if abs(z) >= z_thr or (mad_z is not None and abs(mad_z) >= z_thr):
            anomalies.append({
                'date': d_i.isoformat(), 'value': round(v_i, 4), 'rollingMean': round(mean_w, 4),
                'rollingMedian': round(med_w, 4), 'zScore': round(z, 3),
                'madZScore': round(mad_z, 3) if mad_z is not None else None,
                'direction': 'spike' if v_i > mean_w else 'drop',
            })

    warnings: list[dict[str, Any]] = []
    last_d, last_v = pts[-1]
    prev_med = statistics.median([v for _, v in pts[:-1]])
    if last_d >= (as_of_date - timedelta(days=1)) and prev_med > 0 and last_v < 0.6 * prev_med:
        warnings.append({
            'code': 'trailing_incomplete_period', 'lastDate': last_d.isoformat(),
            'lastValue': round(last_v, 4), 'priorMedian': round(prev_med, 4),
            'detail': f'Final date {last_d.isoformat()} value {last_v:.2f} is <60% of prior median {prev_med:.2f}; likely partial period',
        })

    return {
        'schemaVersion': '1.0.0', 'generatedAt': COMMON.now_iso(), 'analysisType': 'trend_anomalies',
        'asOf': as_of_date.isoformat(), 'passed': True,
        'pointCount': len(pts), 'anomalyCount': len(anomalies),
        'anomalies': anomalies, 'blockers': [], 'warnings': warnings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Pure stdlib statistical, experiment, Simpson, and trend engine.')
    sub = parser.add_subparsers(dest='cmd', required=True)

    p_ab = sub.add_parser('ab-proportion')
    p_ab.add_argument('data_dir')
    p_ab.add_argument('--control-n', type=int, required=True)
    p_ab.add_argument('--control-conv', type=int, required=True)
    p_ab.add_argument('--treatment-n', type=int, required=True)
    p_ab.add_argument('--treatment-conv', type=int, required=True)
    p_ab.add_argument('--alpha', type=float)
    p_ab.add_argument('--num-tests', type=int, default=1)
    p_ab.add_argument('--min-effect-pp', type=float, default=0.0)
    p_ab.add_argument('--out')

    p_wm = sub.add_parser('two-sample-mean')
    p_wm.add_argument('data_dir')
    p_wm.add_argument('--input', required=True)
    p_wm.add_argument('--group-col', required=True)
    p_wm.add_argument('--value-col', required=True)
    p_wm.add_argument('--control', required=True)
    p_wm.add_argument('--treatment', required=True)
    p_wm.add_argument('--alpha', type=float)
    p_wm.add_argument('--out')

    p_sp = sub.add_parser('simpson-check')
    p_sp.add_argument('data_dir')
    p_sp.add_argument('--input', required=True)
    p_sp.add_argument('--out')

    p_tr = sub.add_parser('trend-anomalies')
    p_tr.add_argument('data_dir')
    p_tr.add_argument('--input', required=True)
    p_tr.add_argument('--date-col', required=True)
    p_tr.add_argument('--value-col', required=True)
    p_tr.add_argument('--as-of')
    p_tr.add_argument('--out')

    args = parser.parse_args(argv)
    try:
        dd = Path(args.data_dir)
        if args.cmd == 'ab-proportion':
            rep = run_ab_proportion(dd, args.control_n, args.control_conv, args.treatment_n, args.treatment_conv, args.alpha, args.num_tests, args.min_effect_pp)
        elif args.cmd == 'two-sample-mean':
            rep = run_two_sample_mean(dd, Path(args.input), args.group_col, args.value_col, args.control, args.treatment, args.alpha)
        elif args.cmd == 'simpson-check':
            rep = run_simpson_check(dd, Path(args.input))
        else:
            rep = run_trend_anomalies(dd, Path(args.input), args.date_col, args.value_col, args.as_of)
        out_p = Path(args.out) if args.out else (dd / 'reports/stats-report.json')
        COMMON.atomic_write_json(out_p, rep)
        print(json.dumps(rep, indent=2, ensure_ascii=False))
        return 0 if rep['passed'] else 2
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
