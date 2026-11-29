"""Formal verification & deterministic proof suite for plugins/data-analytics."""
from __future__ import annotations

import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / 'plugins/data-analytics'
SCRIPTS = PLUGIN / 'scripts'
A11Y_SCRIPT = ROOT / 'plugins/product-design/scripts/a11y_audit.py'


def _run_py(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True, text=True, check=False,
    )


def _valid_checklist() -> dict[str, dict[str, str]]:
    return {
        k: {'status': 'pass'}
        for k in (
            'source_and_as_of_verified', 'no_join_explosion_or_dupes', 'complete_period_alignment',
            'recomputed_totals_match', 'chart_axes_honest', 'outliers_and_skew_checked',
            'segment_mix_simpson_checked', 'significance_and_power_checked', 'causal_vs_correlational_clear',
            'denominators_and_filters_disclosed', 'methodology_reproducible', 'caveats_and_next_steps_clear',
        )
    }


def _valid_brief(brief_id: str = 'q3-checkout-exp', study_type: str = 'experiment') -> dict:
    return {
        'briefId': brief_id,
        'title': 'Checkout Simplification Experiment Readout',
        'owner': 'analytics-lead',
        'asOf': '2026-08-20',
        'studyType': study_type,
        'executiveSummary': 'Simplifying checkout increased conversion by +1.80 pp (p=0.0001, 95% CI [+0.92, +2.68] pp).',
        'dataSources': ['warehouse.checkout_events (as of 2026-08-20 UTC)'],
        'analysisChecklist': _valid_checklist(),
        'reconciliationChecks': [
            {'id': 'REC-1', 'kind': 'subtotal_sum', 'label': 'Sessions by device', 'parts': [12400, 7600], 'claimedTotal': 20000},
            {'id': 'REC-2', 'kind': 'ratio', 'label': 'Treatment conversion', 'numerator': 1180, 'denominator': 10000, 'claimedRate': 0.118},
        ],
        'charts': [
            {
                'id': 'CH-1', 'title': 'Conversion Rate by Variant', 'chartType': 'bar',
                'yAxisStartsAtZero': True, 'is3D': False,
                'xLabel': 'Variant', 'yLabel': 'Conversion Rate', 'unit': '%', 'dateRange': '2026-08-01 to 2026-08-19',
            },
        ],
        'findings': ['Both mobile and desktop improved consistently with zero mix-shift reversal.'],
        'caveats': ['Excludes internal QA traffic and refunded orders per semantic-context.json.'],
    }


class TestDataAnalyticsFormalVerification(unittest.TestCase):
    def test_structural_budgets_and_isolation(self) -> None:
        plugin_md = (PLUGIN / 'PLUGIN.md').read_text(encoding='utf-8').strip()
        self.assertLessEqual(len(plugin_md.encode('utf-16-le')) // 2, 4000)
        for py in sorted(SCRIPTS.glob('*.py')):
            text = py.read_text(encoding='utf-8')
            self.assertLessEqual(len(text.splitlines()), 500, f'{py.name} exceeds 500 lines')
            self.assertNotIn('sys.path.insert', text)
            self.assertNotIn('sys.path.append', text)
        for f in PLUGIN.rglob('*'):
            if f.is_file() and f.suffix in {'.md', '.py', '.json', '.html', '.css', '.js'}:
                txt = f.read_text(encoding='utf-8')
                self.assertNotIn('product-design', txt, f'{f} leaks sibling slug')
                self.assertNotIn('product-management', txt, f'{f} leaks sibling slug')

    def test_data_profiler_csv_and_jsonl_traps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            dd = t / 'da-data'
            self.assertEqual(_run_py(SCRIPTS / 'data_profiler.py', 'init', str(dd)).returncode, 0)

            # CSV with duplicate PK, sparse column, sentinel, case mismatch, severe skew, date gap & trailing partial day
            csv_lines = ['order_id,country,amount,created_at,notes']
            # 4 rows on 08-15, 4 on 08-16, skip 08-17 (gap), 4 on 08-18, 4 on 08-19, 1 on 08-20 (trailing incomplete)
            rows_spec = [
                ('o-1', 'US', '10', '2026-08-15', ''),
                ('o-2', 'us', '12', '2026-08-15', 'N/A'),
                ('o-3', 'US ', '11', '2026-08-15', ''),
                ('o-4', 'CA', '10', '2026-08-15', ''),
                ('o-5', 'US', '13', '2026-08-16', ''),
                ('o-6', 'US', '10', '2026-08-16', ''),
                ('o-7', 'CA', '11', '2026-08-16', ''),
                ('o-8', 'US', '12', '2026-08-16', ''),
                ('o-9', 'US', '10', '2026-08-18', ''),
                ('o-10', 'US', '14', '2026-08-18', ''),
                ('o-11', 'CA', '11', '2026-08-18', ''),
                ('o-12', 'US', '10', '2026-08-18', ''),
                ('o-13', 'US', '12', '2026-08-19', ''),
                ('o-14', 'US', '11', '2026-08-19', ''),
                ('o-15', 'US', '9999', '2026-08-19', ''),  # huge whale outlier -> severe skew
                ('o-15', 'CA', '10', '2026-08-19', ''),    # duplicate PK!
                ('o-17', 'US', '12', '2026-08-20', ''),    # trailing incomplete day vs asOf 2026-08-20
            ]
            for r in rows_spec:
                csv_lines.append(','.join(r))
            csv_p = t / 'orders.csv'
            csv_p.write_text('\n'.join(csv_lines) + '\n', encoding='utf-8')

            r_bad = _run_py(SCRIPTS / 'data_profiler.py', 'audit', str(dd), '--input', str(csv_p), '--pk', 'order_id', '--date-col', 'created_at', '--as-of', '2026-08-20')
            self.assertEqual(r_bad.returncode, 2)
            rep = json.loads(r_bad.stdout)
            b_codes = {b['code'] for b in rep['blockers']}
            w_codes = {w['code'] for w in rep['warnings']}
            self.assertIn('duplicate_primary_key', b_codes)
            for exp_w in ('column_sparse', 'placeholder_sentinel_values', 'string_casing_or_whitespace_inconsistency', 'severe_skew_detected', 'date_series_gaps', 'trailing_incomplete_period'):
                self.assertIn(exp_w, w_codes)

            # Clean JSONL passes
            jl_p = t / 'clean.jsonl'
            jl_p.write_text(
                '\n'.join(json.dumps({'id': f'u-{i}', 'amount': 10 + i, 'dt': f'2026-08-{10 + i:02d}'}) for i in range(1, 6)) + '\n',
                encoding='utf-8',
            )
            r_ok = _run_py(SCRIPTS / 'data_profiler.py', 'audit', str(dd), '--input', str(jl_p), '--pk', 'id', '--date-col', 'dt', '--as-of', '2026-08-20')
            self.assertEqual(r_ok.returncode, 0, r_ok.stdout)

    def test_sql_guard_readonly_dialects_and_traps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            dd = t / 'da-data'
            _run_py(SCRIPTS / 'data_profiler.py', 'init', str(dd))
            # Seed semantic-context.json with mandatory standard filter on orders
            (dd / 'semantic-context.json').write_text(json.dumps({
                'schemaVersion': '1.0.0',
                'tables': {'orders': {'primaryKey': 'order_id', 'dateColumn': 'created_at', 'standardFilters': ['is_test = false']}},
                'canonicalMetrics': {},
            }), encoding='utf-8')

            # 1. Comment containing DROP + string containing DELETE must NOT trigger mutating_sql_statement
            safe_sql = t / 'safe.sql'
            safe_sql.write_text(
                "-- Do not DROP table; filter out 'DELETE' event label\n"
                "SELECT order_id, SUM(rev) / NULLIF(COUNT(DISTINCT user_id), 0) AS arpu\n"
                "FROM analytics.orders\n"
                "WHERE is_test = false AND created_at >= '2026-08-01'\n"
                "GROUP BY 1;\n",
                encoding='utf-8',
            )
            r_safe = _run_py(SCRIPTS / 'sql_guard.py', 'audit', str(dd), '--sql', str(safe_sql), '--dialect', 'postgres', '--require-date-filter')
            self.assertEqual(r_safe.returncode, 0, r_safe.stdout)
            self.assertEqual(json.loads(r_safe.stdout)['warnings'], [])

            # 2. Mutating statement blocked
            bad_write = t / 'write.sql'
            bad_write.write_text("SELECT 1; DELETE FROM orders WHERE id = 5;\n", encoding='utf-8')
            r_wr = _run_py(SCRIPTS / 'sql_guard.py', 'audit', str(dd), '--sql', str(bad_write), '--dialect', 'postgres')
            self.assertEqual(r_wr.returncode, 2)
            self.assertIn('mutating_sql_statement', [h['code'] for h in json.loads(r_wr.stdout)['hardBlockers']])

            # 3. Dialect mismatch + analytical traps
            traps_sql = t / 'traps.sql'
            traps_sql.write_text(
                "SELECT *, AVG(conversion_rate) AS bad_avg, SUM(rev) / users_cnt AS rpu, COUNT(*) AS cnt\n"
                "FROM orders JOIN events ON orders.user_id = events.user_id\n"
                "WHERE country ILIKE 'us%'\n",
                encoding='utf-8',
            )
            r_tr = _run_py(SCRIPTS / 'sql_guard.py', 'audit', str(dd), '--sql', str(traps_sql), '--dialect', 'bigquery', '--require-date-filter')
            self.assertEqual(r_tr.returncode, 2)
            rep = json.loads(r_tr.stdout)
            self.assertIn('dialect_mismatch', [h['code'] for h in rep['hardBlockers']])
            w_codes = {w['code'] for w in rep['warnings']}
            for expected in ('select_star_usage', 'unguarded_division', 'avg_of_averages_risk', 'join_explosion_risk', 'missing_standard_filters', 'missing_date_partition_filter'):
                self.assertIn(expected, w_codes)
            # 4. Dialect-quoting SQL bypasses (dollar-quote, double-quote, backtick, backslash) MUST ALL BE BLOCKED!
            for idx, (dial, evil) in enumerate([
                ('postgres', "SELECT $$'$$; DROP TABLE orders; SELECT $$'$$;"),
                ('bigquery', 'SELECT "\'"; DROP TABLE orders; SELECT "\'";'),
                ('bigquery', "SELECT 1 AS `a'b`; DROP TABLE orders; SELECT 1 AS `c'd`;"),
                ('snowflake', "SELECT '\\''; DROP TABLE orders; SELECT '\\'';"),
                ('postgres', "DO $$ BEGIN DROP TABLE orders; END $$;"),
            ], start=1):
                ep = t / f'evil-{idx}.sql'
                ep.write_text(evil, encoding='utf-8')
                re_res = _run_py(SCRIPTS / 'sql_guard.py', 'audit', str(dd), '--sql', str(ep), '--dialect', dial)
                self.assertEqual(re_res.returncode, 2, f'Evil SQL #{idx} ({dial}) was NOT blocked: {re_res.stdout}')

            # 5. Standard SELECT REPLACE() allowed; comment "-- is_test = false" does NOT satisfy standardFilters!
            rep_sql = t / 'replace_fn.sql'
            rep_sql.write_text("-- is_test = false\nSELECT REPLACE(country, 'us', 'US') FROM orders WHERE id = 1 ORDER BY created_at;\n", encoding='utf-8')
            r_rep = _run_py(SCRIPTS / 'sql_guard.py', 'audit', str(dd), '--sql', str(rep_sql), '--dialect', 'postgres', '--require-date-filter')
            self.assertEqual(r_rep.returncode, 0, r_rep.stdout)
            rw_codes = {w['code'] for w in json.loads(r_rep.stdout)['warnings']}
            self.assertIn('missing_standard_filters', rw_codes)
            self.assertIn('missing_date_partition_filter', rw_codes)

    def test_stats_engine_ab_bonferroni_power_welch_simpson_and_trend(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            dd = t / 'da-data'
            _run_py(SCRIPTS / 'data_profiler.py', 'init', str(dd))

            # 1. Underpowered sample (<30 conversions) MUST never be called significant
            r_low = _run_py(SCRIPTS / 'stats_engine.py', 'ab-proportion', str(dd), '--control-n', '200', '--control-conv', '5', '--treatment-n', '200', '--treatment-conv', '20')
            self.assertEqual(r_low.returncode, 2)
            low_rep = json.loads(r_low.stdout)
            self.assertEqual(low_rep['verdict'], 'inconclusive_underpowered')
            self.assertFalse(low_rep['statisticallySignificant'])

            # 2. Bonferroni flips borderline p (~0.015) across 10 tests to not_significant
            r_bonf = _run_py(SCRIPTS / 'stats_engine.py', 'ab-proportion', str(dd), '--control-n', '2000', '--control-conv', '200', '--treatment-n', '2000', '--treatment-conv', '248', '--num-tests', '10')
            self.assertEqual(r_bonf.returncode, 0)
            bonf_rep = json.loads(r_bonf.stdout)
            self.assertLess(bonf_rep['pValue'], 0.05)
            self.assertGreater(bonf_rep['pValue'], bonf_rep['adjustedAlpha'])
            self.assertFalse(bonf_rep['statisticallySignificant'])

            # 3. Strongly powered, statistically & practically significant
            r_sig = _run_py(SCRIPTS / 'stats_engine.py', 'ab-proportion', str(dd), '--control-n', '10000', '--control-conv', '1000', '--treatment-n', '10000', '--treatment-conv', '1180', '--min-effect-pp', '1.0')
            self.assertEqual(r_sig.returncode, 0)
            self.assertEqual(json.loads(r_sig.stdout)['verdict'], 'statistically_and_practically_significant')

            # 4. Simpson's paradox: both segments positive (+1 pp and +2 pp) yet aggregate negative (-13 pp!)
            simp_doc = {
                'experimentId': 'mix-shift-trap',
                'segments': [
                    {'segment': 'mobile', 'controlN': 1000, 'controlConv': 100, 'treatmentN': 9000, 'treatmentConv': 990},
                    {'segment': 'desktop', 'controlN': 9000, 'controlConv': 2700, 'treatmentN': 1000, 'treatmentConv': 320},
                ],
            }
            sp_p = t / 'segments.json'
            sp_p.write_text(json.dumps(simp_doc), encoding='utf-8')
            r_sp = _run_py(SCRIPTS / 'stats_engine.py', 'simpson-check', str(dd), '--input', str(sp_p))
            self.assertEqual(r_sp.returncode, 2)
            sp_rep = json.loads(r_sp.stdout)
            self.assertTrue(sp_rep['simpsonsParadoxDetected'])
            self.assertLess(sp_rep['aggregate']['liftPp'], 0)

            # 5. Welch two-sample mean test
            wm_p = t / 'rev.csv'
            wm_rows = ['arm,rev'] + [f'ctrl,{10 + (i % 3)}' for i in range(40)] + [f'trt,{20 + (i % 3)}' for i in range(40)]
            wm_p.write_text('\n'.join(wm_rows) + '\n', encoding='utf-8')
            r_wm = _run_py(SCRIPTS / 'stats_engine.py', 'two-sample-mean', str(dd), '--input', str(wm_p), '--group-col', 'arm', '--value-col', 'rev', '--control', 'ctrl', '--treatment', 'trt')
            self.assertEqual(r_wm.returncode, 0, r_wm.stderr)
            self.assertTrue(json.loads(r_wm.stdout)['statisticallySignificant'])

            # 5b. Exact Student-t p-value at small df=2 (no normal-approx saturation at p=0.08!)
            wm_sm = t / 'small_df.csv'
            wm_sm.write_text('arm,rev\nctrl,0\nctrl,0.001\nctrl,0.002\ntrt,1000000\ntrt,1000001\ntrt,1000002\n', encoding='utf-8')
            r_sm = _run_py(SCRIPTS / 'stats_engine.py', 'two-sample-mean', str(dd), '--input', str(wm_sm), '--group-col', 'arm', '--value-col', 'rev', '--control', 'ctrl', '--treatment', 'trt')
            self.assertEqual(r_sm.returncode, 0, r_sm.stderr)
            sm_rep = json.loads(r_sm.stdout)
            self.assertTrue(sm_rep['statisticallySignificant'])
            self.assertLess(sm_rep['pValue'], 1e-5)

            # 6. Trend anomalies + constant-baseline outage + trailing incomplete period
            tr_p = t / 'series.csv'
            tr_rows = ['dt,val'] + [f'2026-08-{10 + i:02d},100' for i in range(7)] + ['2026-08-17,0', '2026-08-18,100', '2026-08-19,100', '2026-08-20,30']
            tr_p.write_text('\n'.join(tr_rows) + '\n', encoding='utf-8')
            r_tr = _run_py(SCRIPTS / 'stats_engine.py', 'trend-anomalies', str(dd), '--input', str(tr_p), '--date-col', 'dt', '--value-col', 'val', '--as-of', '2026-08-20')
            self.assertEqual(r_tr.returncode, 0, r_tr.stderr)
            tr_rep = json.loads(r_tr.stdout)
            self.assertGreaterEqual(tr_rep['anomalyCount'], 1)
            self.assertEqual(tr_rep['anomalies'][0]['reason'], 'constant_baseline_departure')
            self.assertIn('trailing_incomplete_period', [w['code'] for w in tr_rep['warnings']])

    def test_analysis_gate_exhaustive_reconciliation_charts_lock_and_board_a11y(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            dd = t / 'da-data'
            _run_py(SCRIPTS / 'data_profiler.py', 'init', str(dd))

            # Clean profile + sql + stats reports
            jl_p = t / 'clean.jsonl'
            jl_p.write_text('\n'.join(json.dumps({'id': f'r-{i}', 'v': 10 + i}) for i in range(1, 6)) + '\n', encoding='utf-8')
            _run_py(SCRIPTS / 'data_profiler.py', 'audit', str(dd), '--input', str(jl_p), '--pk', 'id')
            sq_p = t / 'clean.sql'
            sq_p.write_text('SELECT id, v FROM clean WHERE v > 0;\n', encoding='utf-8')
            _run_py(SCRIPTS / 'sql_guard.py', 'audit', str(dd), '--sql', str(sq_p), '--dialect', 'postgres')
            _run_py(SCRIPTS / 'stats_engine.py', 'ab-proportion', str(dd), '--control-n', '10000', '--control-conv', '1000', '--treatment-n', '10000', '--treatment-conv', '1180')
            p_aud = dd / 'reports/profile-audit.json'
            s_aud = dd / 'reports/sql-audit.json'
            st_aud = dd / 'reports/stats-report.json'

            # Class-A exhaustive 2^5 combinations over the 5 non-waivable checklist items
            non_waivable = (
                'source_and_as_of_verified', 'no_join_explosion_or_dupes', 'complete_period_alignment',
                'recomputed_totals_match', 'chart_axes_honest',
            )
            for bits in itertools.product((False, True), repeat=len(non_waivable)):
                br = _valid_brief()
                for k, v in zip(non_waivable, bits):
                    br['analysisChecklist'][k] = {'status': 'pass'} if v else {'status': 'fail'}
                bp = t / 'brief.json'
                bp.write_text(json.dumps(br), encoding='utf-8')
                ev = _run_py(SCRIPTS / 'analysis_gate.py', 'evaluate', str(dd), '--brief', str(bp), '--profile-audit', str(p_aud), '--sql-audit', str(s_aud), '--stats-report', str(st_aud))
                if all(bits):
                    self.assertEqual(ev.returncode, 0)
                else:
                    self.assertEqual(ev.returncode, 2)
                    ev_f = dd / 'reports/analysis-q3-checkout-exp.json'
                    ap = _run_py(SCRIPTS / 'analysis_gate.py', 'approve', str(dd), '--brief', str(bp), '--profile-audit', str(p_aud), '--sql-audit', str(s_aud), '--stats-report', str(st_aud), '--eval', str(ev_f), '--approved-by', 'vp-data')
                    self.assertEqual(ap.returncode, 2)
                    self.assertEqual(json.loads(ap.stdout)['code'], 'hard_blockers_present')

            # Trap brief: reconciliation mismatch + truncated bar axis + 3D chart + causal wording in observational study
            trap = _valid_brief(brief_id='trap-brief', study_type='observational')
            trap['executiveSummary'] = 'Dark mode usage causes higher 30-day retention by +4.5 pp.'
            trap['reconciliationChecks'][0]['claimedTotal'] = 25000
            trap['charts'] = [
                {'id': 'CH-BAD1', 'title': 'Truncated', 'chartType': 'bar', 'yAxisStartsAtZero': False, 'xLabel': 'A', 'yLabel': 'B', 'unit': '%', 'dateRange': 'Aug'},
                {'id': 'CH-BAD2', 'title': '3D Pie', 'chartType': 'pie', 'is3D': True, 'sliceCount': 8, 'xLabel': 'A', 'yLabel': 'B', 'unit': '%', 'dateRange': 'Aug'},
            ]
            tp = t / 'trap-brief.json'
            tp.write_text(json.dumps(trap), encoding='utf-8')
            r_tp = _run_py(SCRIPTS / 'analysis_gate.py', 'evaluate', str(dd), '--brief', str(tp))
            self.assertEqual(r_tp.returncode, 2)
            tp_rep = json.loads(r_tp.stdout)
            h_codes = {h['code'] for h in tp_rep['hardBlockers']}
            w_codes = {w['code'] for w in tp_rep['waivableExceptions']}
            self.assertIn('reconciliation_mismatch', h_codes)
            self.assertIn('truncated_bar_axis', h_codes)
            self.assertIn('forbidden_3d_chart', h_codes)
            self.assertIn('unproven_causal_claim', w_codes)
            self.assertIn('pie_too_many_slices', w_codes)

            # Clean approval + verify-delivery + 1-byte tamper on semantic-context.json breaks lock!
            bp = t / 'clean-brief.json'
            bp.write_text(json.dumps(_valid_brief()), encoding='utf-8')
            self.assertEqual(_run_py(SCRIPTS / 'analysis_gate.py', 'evaluate', str(dd), '--brief', str(bp), '--profile-audit', str(p_aud), '--sql-audit', str(s_aud), '--stats-report', str(st_aud)).returncode, 0)
            ev_f = dd / 'reports/analysis-q3-checkout-exp.json'
            self.assertEqual(_run_py(SCRIPTS / 'analysis_gate.py', 'approve', str(dd), '--brief', str(bp), '--profile-audit', str(p_aud), '--sql-audit', str(s_aud), '--stats-report', str(st_aud), '--eval', str(ev_f), '--approved-by', 'vp-data').returncode, 0)
            self.assertEqual(_run_py(SCRIPTS / 'analysis_gate.py', 'verify-delivery', str(dd), '--brief', str(bp), '--profile-audit', str(p_aud), '--sql-audit', str(s_aud), '--stats-report', str(st_aud)).returncode, 0)

            # Ratio reconciliation catches 100bp error (0.01 vs 0.02 -> tol 0.0001) + null metadata bypass blocked
            ratio_bad = _valid_brief(brief_id='ratio-trap')
            ratio_bad['title'] = 'Ratio check <!-- inline test -->'
            ratio_bad['reconciliationChecks'] = [{'id': 'REC-R', 'kind': 'ratio', 'label': 'CTR', 'numerator': 100, 'denominator': 10000, 'claimedRate': 0.02}]
            ratio_bad['charts'] = [{'id': 'CH-NULL', 'title': None, 'chartType': 'line', 'xLabel': None, 'yLabel': None, 'unit': None, 'dateRange': None}]
            rbp = t / 'ratio-bad.json'
            rbp.write_text(json.dumps(ratio_bad), encoding='utf-8')
            r_rb = _run_py(SCRIPTS / 'analysis_gate.py', 'evaluate', str(dd), '--brief', str(rbp))
            self.assertEqual(r_rb.returncode, 2)
            rb_rep = json.loads(r_rb.stdout)
            self.assertIn('reconciliation_mismatch', {h['code'] for h in rb_rep['hardBlockers']})
            self.assertIn('incomplete_chart_metadata', {w['code'] for w in rb_rep['waivableExceptions']})

            # Project boards BEFORE tampering and cross-audit with a11y_audit.py + verify inline JSON valid with <!--
            boards_dir = t / 'boards'
            self.assertEqual(_run_py(SCRIPTS / 'build_boards.py', str(dd), '--boards-dir', str(boards_dir)).returncode, 0)
            a11y_dir = t / 'a11y-tmp'
            for bname in ('data-quality-and-sql-board', 'experiments-and-validation-board'):
                html_p = boards_dir / bname / 'index.html'
                self.assertTrue(html_p.is_file())
                html_txt = html_p.read_text(encoding='utf-8')
                m = html_txt.split('<script id="board-initial-data" type="application/json">', 1)[1].split('</script>', 1)[0]
                json.loads(m)
                r_a11y = _run_py(A11Y_SCRIPT, 'audit', str(a11y_dir), '--target', str(html_p))
                self.assertEqual(r_a11y.returncode, 0, f'{bname} a11y failed: {r_a11y.stdout} {r_a11y.stderr}')

            # Mutating semantic-context.json breaks verify-delivery
            (dd / 'semantic-context.json').write_text(json.dumps({'schemaVersion': '1.0.0', 'tables': {'orders': {}}, 'canonicalMetrics': {}}), encoding='utf-8')
            r_tamper = _run_py(SCRIPTS / 'analysis_gate.py', 'verify-delivery', str(dd), '--brief', str(bp), '--profile-audit', str(p_aud), '--sql-audit', str(s_aud), '--stats-report', str(st_aud))
            self.assertEqual(r_tamper.returncode, 2)
            self.assertEqual(json.loads(r_tamper.stdout)['tamperedArtifacts'], ['semanticContextHash'])


if __name__ == '__main__':
    unittest.main()
