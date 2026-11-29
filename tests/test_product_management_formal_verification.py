"""Formal verification & deterministic proof suite for plugins/product-management."""
from __future__ import annotations

import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / 'plugins/product-management'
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
            'problem_grounded', 'explicit_non_goals', 'p0_ruthless_cap', 'testable_acceptance_criteria',
            'success_metrics_quantified', 'user_stories_persona_scoped', 'edge_and_error_cases',
            'dependencies_mapped', 'rollout_and_rollback_plan', 'open_questions_triaged',
        )
    }


def _valid_spec(spec_id: str = 'sso-saml-v1', roadmap_item_id: str = 'item-sso') -> dict:
    return {
        'specId': spec_id,
        'title': 'Enterprise SAML SSO',
        'owner': 'pm-lead',
        'roadmapItemId': roadmap_item_id,
        'asOf': '2026-08-20',
        'problemStatement': 'Enterprise buyers cannot roll out workspaces without SAML 2.0 single sign-on and SCIM deprovisioning.',
        'evidenceSources': ['research/enterprise-interviews-q3.md', 'tickets/top-blockers-2026-08.csv'],
        'prdChecklist': _valid_checklist(),
        'nonGoals': [
            {'item': 'Custom OAuth broker', 'rationale': 'Out of scope for Q3 enterprise security launch'},
            {'item': 'On-prem LDAP bridge', 'rationale': 'Less than 3% of pipeline requires LDAP'},
        ],
        'requirements': [
            {
                'id': 'REQ-1', 'priority': 'P0', 'summary': 'SAML 2.0 assertion verification',
                'acceptanceCriteria': ['Valid IdP SAML assertion creates session within 500 ms with HTTP 200'],
            },
            {
                'id': 'REQ-2', 'priority': 'P1', 'summary': 'JIT user provisioning',
                'acceptanceCriteria': ['First-time SAML login provisions member role and records audit event'],
            },
            {
                'id': 'REQ-3', 'priority': 'P2', 'summary': 'Custom IdP login button label',
                'acceptanceCriteria': ['Workspace admin can set label up to 40 characters'],
            },
            {
                'id': 'REQ-4', 'priority': 'P2', 'summary': 'SAML metadata XML export',
                'acceptanceCriteria': ['Admin downloads valid SP metadata XML under 1 second'],
            },
        ],
        'successMetrics': [
            {'name': 'Enterprise SSO activation rate', 'kind': 'leading', 'baseline': 12, 'target': 65, 'unit': '%', 'evalWindow': '30d post-GA'},
            {'name': 'Enterprise logo retention', 'kind': 'lagging', 'baseline': 86, 'target': 94, 'unit': '%', 'evalWindow': '90d post-GA'},
        ],
        'openQuestions': [
            {'id': 'Q-1', 'question': 'Support IdP-initiated login?', 'blocking': True, 'status': 'resolved'},
        ],
    }


def _valid_roadmap() -> dict:
    return {
        'roadmapId': 'q3-2026',
        'sprintName': 'Sprint 14',
        'asOf': '2026-08-20',
        'teamCapacity': [
            {'member': 'alice', 'availableDays': 10, 'allocationFactor': 0.8, 'pointsPerDay': 1.5, 'notes': 'Full sprint'},
            {'member': 'bob', 'capacityPoints': 18, 'notes': '1 day PTO'},
        ],
        'items': [
            {
                'id': 'item-auth-core', 'title': 'Auth token service refactor', 'horizon': 'now',
                'status': 'in_progress', 'category': 'tech_health', 'owner': 'alice', 'effort': 8,
                'reach': 1000, 'impact': 2, 'confidence': 0.9, 'ease': 7,
                'targetDate': '2026-08-25', 'dependencies': [],
            },
            {
                'id': 'item-sso', 'title': 'Enterprise SAML SSO', 'horizon': 'now',
                'status': 'not_started', 'category': 'feature', 'owner': 'bob', 'effort': 14,
                'reach': 400, 'impact': 3, 'confidence': 0.8, 'ease': 6,
                'targetDate': '2026-09-05', 'needByDate': '2026-09-01', 'dependencies': ['item-auth-core'],
            },
            {
                'id': 'item-audit-export', 'title': 'Scheduled audit log export', 'horizon': 'next',
                'status': 'not_started', 'category': 'feature', 'owner': 'alice', 'effort': 10,
                'reach': 250, 'impact': 2, 'confidence': 0.7, 'ease': 8,
                'targetDate': '2026-09-25', 'dependencies': ['item-sso'],
            },
        ],
    }


class TestProductManagementFormalVerification(unittest.TestCase):
    def test_structural_budgets_and_isolation(self) -> None:
        plugin_md = (PLUGIN / 'PLUGIN.md').read_text(encoding='utf-8').strip()
        self.assertLessEqual(len(plugin_md.encode('utf-16-le')) // 2, 4000)
        for py in sorted(SCRIPTS.glob('*.py')):
            text = py.read_text(encoding='utf-8')
            self.assertLessEqual(len(text.splitlines()), 500, f'{py.name} exceeds 500 lines')
            self.assertNotIn('sys.path.insert', text, f'{py.name} must not mutate sys.path')
            self.assertNotIn('sys.path.append', text, f'{py.name} must not mutate sys.path')
        for f in PLUGIN.rglob('*'):
            if f.is_file() and f.suffix in {'.md', '.py', '.json', '.html', '.css', '.js'}:
                self.assertNotIn('product-design', f.read_text(encoding='utf-8'), f'{f} leaks sibling slug')

    def test_roadmap_engine_math_dag_capacity_and_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            dd = t / 'pm-data'
            self.assertEqual(_run_py(SCRIPTS / 'roadmap_engine.py', 'init', str(dd)).returncode, 0)

            rm_path = t / 'roadmap.json'
            rm_path.write_text(json.dumps(_valid_roadmap()), encoding='utf-8')
            r1 = _run_py(SCRIPTS / 'roadmap_engine.py', 'audit', str(dd), '--roadmap', str(rm_path))
            self.assertEqual(r1.returncode, 0, r1.stderr)
            rep1 = json.loads(r1.stdout)
            # Net capacity = 10*0.8*1.5 + 18 = 30.00; committed now = 8 + 14 = 22.00; load = 73.33%
            self.assertEqual(rep1['summary']['netCapacity'], '30.00')
            self.assertEqual(rep1['summary']['committedLoad'], '22.00')
            self.assertEqual(rep1['summary']['loadPct'], '73.33')
            # RICE for item-auth-core = 1000*2*0.9/8 = 225.00; item-sso = 400*3*0.8/14 = 68.57
            by_id = {x['id']: x for x in rep1['items']}
            self.assertEqual(by_id['item-auth-core']['riceScore'], '225.00')
            self.assertEqual(by_id['item-sso']['riceScore'], '68.57')

            # Idempotent snapshot diff -> noMaterialChange = True
            snap = dd / 'reports/roadmap-audit.json'
            r2 = _run_py(SCRIPTS / 'roadmap_engine.py', 'audit', str(dd), '--roadmap', str(rm_path), '--prev-snapshot', str(snap))
            self.assertEqual(r2.returncode, 0)
            self.assertTrue(json.loads(r2.stdout)['noMaterialChange'])

            # Trap roadmap: cycle + dangling dep + deadline inversion + overcommit + overdue + missing owner
            bad = _valid_roadmap()
            bad['teamCapacity'] = [{'member': 'alice', 'capacityPoints': 10}]
            bad['items'][0]['dependencies'] = ['item-sso']  # creates cycle with item-sso
            bad['items'][0]['targetDate'] = '2026-09-10'    # after item-sso needByDate 2026-09-01
            bad['items'][1]['owner'] = ''                   # missing owner
            bad['items'].append({
                'id': 'item-late', 'title': 'Overdue task', 'horizon': 'now', 'status': 'in_progress',
                'category': 'feature', 'owner': 'bob', 'effort': 5, 'targetDate': '2026-08-01',
                'dependencies': ['ghost-dep'],
            })
            bad_path = t / 'bad-roadmap.json'
            bad_path.write_text(json.dumps(bad), encoding='utf-8')
            r_bad = _run_py(SCRIPTS / 'roadmap_engine.py', 'audit', str(dd), '--roadmap', str(bad_path))
            self.assertEqual(r_bad.returncode, 2)
            codes = {b['code'] for b in json.loads(r_bad.stdout)['blockers']}
            for expected in ('circular_dependency', 'dangling_dependency', 'deadline_inversion', 'capacity_overcommitted', 'missing_owner', 'overdue_active_item'):
                self.assertIn(expected, codes)

    def test_spec_gate_exhaustive_hard_blockers_and_tamper_locks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            dd = t / 'pm-data'
            _run_py(SCRIPTS / 'roadmap_engine.py', 'init', str(dd))
            rm_path = t / 'roadmap.json'
            rm_path.write_text(json.dumps(_valid_roadmap()), encoding='utf-8')
            _run_py(SCRIPTS / 'roadmap_engine.py', 'audit', str(dd), '--roadmap', str(rm_path))
            rm_audit = dd / 'reports/roadmap-audit.json'

            # Class-A exhaustive 2^5 combinations over the 5 non-waivable checklist items
            non_waivable = (
                'problem_grounded', 'explicit_non_goals', 'p0_ruthless_cap',
                'testable_acceptance_criteria', 'success_metrics_quantified',
            )
            for bits in itertools.product((False, True), repeat=len(non_waivable)):
                sp = _valid_spec()
                for key, val in zip(non_waivable, bits):
                    sp['prdChecklist'][key] = {'status': 'pass'} if val else {'status': 'fail'}
                sp_path = t / 'spec.json'
                sp_path.write_text(json.dumps(sp), encoding='utf-8')
                ev = _run_py(SCRIPTS / 'spec_gate.py', 'evaluate', str(dd), '--spec', str(sp_path), '--roadmap-audit', str(rm_audit))
                rep = json.loads(ev.stdout)
                if all(bits):
                    self.assertEqual(ev.returncode, 0)
                    self.assertTrue(rep['passed'])
                else:
                    self.assertEqual(ev.returncode, 2)
                    self.assertGreater(len(rep['hardBlockers']), 0)
                    # Attempting approval MUST fail even if caller passes a waiver
                    ev_file = dd / 'reports/spec-sso-saml-v1.json'
                    ap = _run_py(
                        SCRIPTS / 'spec_gate.py', 'approve', str(dd),
                        '--spec', str(sp_path), '--roadmap-audit', str(rm_audit),
                        '--eval', str(ev_file), '--approved-by', 'vp-product',
                        '--waiver-reason', 'trying to bypass', '--waiver-scope', 'checklist:problem_grounded',
                    )
                    self.assertEqual(ap.returncode, 2)
                    self.assertEqual(json.loads(ap.stdout)['code'], 'hard_blockers_present')

            # Clean approval + verify + tamper detection + forged eval rejection
            sp_path = t / 'clean-spec.json'
            sp_path.write_text(json.dumps(_valid_spec()), encoding='utf-8')
            self.assertEqual(_run_py(SCRIPTS / 'spec_gate.py', 'evaluate', str(dd), '--spec', str(sp_path), '--roadmap-audit', str(rm_audit)).returncode, 0)
            ev_file = dd / 'reports/spec-sso-saml-v1.json'

            # Forged eval.json with altered evalHash must be rejected
            forged = json.loads(ev_file.read_text(encoding='utf-8'))
            forged['evalHash'] = '0' * 64
            forged_path = t / 'forged-eval.json'
            forged_path.write_text(json.dumps(forged), encoding='utf-8')
            r_forged = _run_py(SCRIPTS / 'spec_gate.py', 'approve', str(dd), '--spec', str(sp_path), '--roadmap-audit', str(rm_audit), '--eval', str(forged_path), '--approved-by', 'vp-product')
            self.assertEqual(r_forged.returncode, 2)
            self.assertEqual(json.loads(r_forged.stdout)['code'], 'eval_tampered')

            # Genuine approval succeeds and verifies
            r_app = _run_py(SCRIPTS / 'spec_gate.py', 'approve', str(dd), '--spec', str(sp_path), '--roadmap-audit', str(rm_audit), '--eval', str(ev_file), '--approved-by', 'vp-product')
            self.assertEqual(r_app.returncode, 0, r_app.stdout)
            self.assertEqual(_run_py(SCRIPTS / 'spec_gate.py', 'verify-spec', str(dd), '--spec', str(sp_path), '--roadmap-audit', str(rm_audit)).returncode, 0)

            # 1-byte mutation breaks verify-spec
            mutated = _valid_spec()
            mutated['title'] = 'Enterprise SAML SSO!'
            sp_path.write_text(json.dumps(mutated), encoding='utf-8')
            r_ver = _run_py(SCRIPTS / 'spec_gate.py', 'verify-spec', str(dd), '--spec', str(sp_path), '--roadmap-audit', str(rm_audit))
            self.assertEqual(r_ver.returncode, 2)
            self.assertEqual(json.loads(r_ver.stdout)['code'], 'hash_mismatch')

            # Path traversal specId rejected cleanly
            bad_id = _valid_spec(spec_id='../escape')
            bad_p = t / 'bad-id.json'
            bad_p.write_text(json.dumps(bad_id), encoding='utf-8')
            r_trav = _run_py(SCRIPTS / 'spec_gate.py', 'evaluate', str(dd), '--spec', str(bad_p))
            self.assertEqual(r_trav.returncode, 1)

    def test_metrics_adrs_anti_watermelon_and_board_a11y(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            dd = t / 'pm-data'
            _run_py(SCRIPTS / 'roadmap_engine.py', 'init', str(dd))

            # Roadmap + spec
            rm_path = t / 'roadmap.json'
            rm_path.write_text(json.dumps(_valid_roadmap()), encoding='utf-8')
            _run_py(SCRIPTS / 'roadmap_engine.py', 'audit', str(dd), '--roadmap', str(rm_path))
            sp_path = t / 'spec.json'
            sp_path.write_text(json.dumps(_valid_spec()), encoding='utf-8')
            _run_py(SCRIPTS / 'spec_gate.py', 'evaluate', str(dd), '--spec', str(sp_path), '--roadmap-audit', str(dd / 'reports/roadmap-audit.json'))
            _run_py(SCRIPTS / 'spec_gate.py', 'approve', str(dd), '--spec', str(sp_path), '--roadmap-audit', str(dd / 'reports/roadmap-audit.json'), '--eval', str(dd / 'reports/spec-sso-saml-v1.json'), '--approved-by', 'pm-director')

            # Scorecard with 1 North Star MISS + 1 lower_is_better ON_TRACK + 1 OKR with output_based_kr warning
            metrics_doc = {
                'asOf': '2026-08-20', 'period': '2026-Q3 W8',
                'metrics': [
                    {'id': 'wau-active', 'name': 'Weekly Active Teams', 'tier': 'north_star', 'polarity': 'higher_is_better', 'current': 720, 'previous': 760, 'target': 1000, 'unit': 'teams'},
                    {'id': 'p95-latency', 'name': 'API p95 Latency', 'tier': 'l1', 'polarity': 'lower_is_better', 'current': 180, 'previous': 210, 'target': 200, 'unit': 'ms'},
                ],
                'okrs': [{
                    'objectiveId': 'OBJ-1', 'objective': 'Enterprise readiness',
                    'keyResults': [
                        {'id': 'KR-1', 'title': 'Close 20 enterprise pilots', 'baseline': 0, 'current': 15, 'target': 20, 'unit': 'pilots', 'outcomeBased': True},
                        {'id': 'KR-2', 'title': 'Ship 4 SAML docs', 'baseline': 0, 'current': 2, 'target': 4, 'unit': 'docs', 'outcomeBased': False},
                    ],
                }],
            }
            m_path = t / 'metrics.json'
            m_path.write_text(json.dumps(metrics_doc), encoding='utf-8')
            r_sc = _run_py(SCRIPTS / 'metrics_and_decisions.py', 'scorecard', str(dd), '--metrics', str(m_path))
            self.assertEqual(r_sc.returncode, 2)  # North Star MISS -> exit 2
            sc = json.loads(r_sc.stdout)
            self.assertEqual(sc['summary']['northStarMissCount'], 1)
            self.assertEqual(sc['metrics'][1]['status'], 'ON_TRACK')
            self.assertEqual(sc['okrs'][0]['score'], '0.63')
            self.assertEqual(sc['warnings'][0]['code'], 'output_based_kr')

            # Record ADR
            r_adr = _run_py(
                SCRIPTS / 'metrics_and_decisions.py', 'record-adr', str(dd),
                '--adr-id', 'adr-001', '--title', 'Use SAML 2.0 before SCIM v2', '--status', 'accepted',
                '--owner', 'pm-lead', '--context', '8 of 10 enterprise prospects require SAML first',
                '--decision', 'Deliver SAML 2.0 in Sprint 14 and SCIM v2 in Sprint 16',
                '--consequences', 'Manual user deprovisioning during 4-week interim',
                '--alternative', 'Delay GA until both SAML and SCIM ship together',
            )
            self.assertEqual(r_adr.returncode, 0, r_adr.stderr)

            # Watermelon executive update (GREEN while North Star is MISS) -> requires status_color waiver
            upd_exec = {
                'updateId': 'exec-2026-w34', 'audience': 'executive', 'statusColor': 'GREEN', 'asOf': '2026-08-20',
                'tldr': 'Everything looks healthy and on schedule for Q3.',
                'body': 'SAML SSO enters development next week with full engineering coverage.',
                'risks': [{'summary': 'IdP testing environment delay', 'roam': 'mitigated', 'mitigation': 'Using Okta developer sandbox'}],
                'asks': [{'ask': 'Approve security pen-test budget', 'needByDate': '2026-08-28'}],
            }
            u_path = t / 'exec-upd.json'
            u_path.write_text(json.dumps(upd_exec), encoding='utf-8')
            r_u = _run_py(SCRIPTS / 'metrics_and_decisions.py', 'gate-update', str(dd), '--update', str(u_path), '--scorecard', str(dd / 'reports/metrics-scorecard.json'))
            self.assertEqual(r_u.returncode, 2)
            u_rep = json.loads(r_u.stdout)
            self.assertIn('watermelon_status', [w['code'] for w in u_rep['waivableExceptions']])

            # Customer update leaking internal Jira ticket + LINEAR-9 + GitHub PR URL + mitigation leak -> ALL reported
            upd_cust = {
                'updateId': 'cust-2026-w34', 'audience': 'customer', 'statusColor': 'YELLOW', 'asOf': '2026-08-20',
                'tldr': 'Enterprise SAML SSO preview (LINEAR-9) starts in September.',
                'body': 'We resolved ENG-4921 and see https://github.com/org/repo/pull/412 for details.',
                'risks': [{'summary': 'IdP delay', 'roam': 'mitigated', 'mitigation': 'See PR #888 in slack.com/archives/C123'}],
            }
            uc_path = t / 'cust-upd.json'
            uc_path.write_text(json.dumps(upd_cust), encoding='utf-8')
            r_uc = _run_py(SCRIPTS / 'metrics_and_decisions.py', 'gate-update', str(dd), '--update', str(uc_path))
            self.assertEqual(r_uc.returncode, 2)
            leaks = {h['match'] for h in json.loads(r_uc.stdout)['hardBlockers'] if h['code'] == 'internal_leak_in_customer_update'}
            self.assertIn('LINEAR-9', leaks)
            self.assertIn('ENG-4921', leaks)
            self.assertIn('PR #888', leaks)

            # Wrong artifact (pm-config.json) passed to --roadmap-audit / --scorecard cannot bypass watermelon check
            upd_green = {
                'updateId': 'exec-green-bad', 'audience': 'executive', 'statusColor': 'GREEN', 'asOf': '2026-08-20',
                'tldr': 'Everything looks healthy and on schedule.',
                'body': 'Team shipped milestone one without blockers.',
            }
            ug_path = t / 'exec-green.json'
            ug_path.write_text(json.dumps(upd_green), encoding='utf-8')
            r_cfg_bypass = _run_py(SCRIPTS / 'metrics_and_decisions.py', 'gate-update', str(dd), '--update', str(ug_path), '--roadmap-audit', str(dd / 'pm-config.json'), '--scorecard', str(dd / 'pm-config.json'))
            self.assertEqual(r_cfg_bypass.returncode, 2)
            cfg_codes = {h['code'] for h in json.loads(r_cfg_bypass.stdout)['hardBlockers']}
            self.assertIn('invalid_roadmap_audit', cfg_codes)
            self.assertIn('invalid_scorecard', cfg_codes)

            # Full approve-update + verify-update + 1-byte tamper lock proof
            upd_honest = {
                'updateId': 'exec-honest', 'audience': 'executive', 'statusColor': 'YELLOW', 'asOf': '2026-08-20',
                'tldr': 'WAU is below target; mitigation plan is underway.',
                'body': 'SAML SSO stays on track while we address onboarding drop-off.',
            }
            uh_path = t / 'exec-honest.json'
            uh_path.write_text(json.dumps(upd_honest), encoding='utf-8')
            self.assertEqual(_run_py(SCRIPTS / 'metrics_and_decisions.py', 'gate-update', str(dd), '--update', str(uh_path), '--scorecard', str(dd / 'reports/metrics-scorecard.json')).returncode, 0)
            self.assertEqual(_run_py(SCRIPTS / 'metrics_and_decisions.py', 'approve-update', str(dd), '--update', str(uh_path), '--scorecard', str(dd / 'reports/metrics-scorecard.json'), '--eval', str(dd / 'reports/update-exec-honest.json'), '--approved-by', 'vp-product').returncode, 0)
            self.assertEqual(_run_py(SCRIPTS / 'metrics_and_decisions.py', 'verify-update', str(dd), '--update', str(uh_path), '--scorecard', str(dd / 'reports/metrics-scorecard.json')).returncode, 0)

            # Audit regression checks: 0-capacity overcommit + pure ICE confidence=1 + vague AC with version number + inline <!-- JSON validity
            zero_rm = _valid_roadmap()
            zero_rm['teamCapacity'] = [{'member': 'alice', 'capacityPoints': 0}]
            zero_rm['items'] = [{'id': 'ice-only', 'title': 'Pure ICE item <!-- comment -->', 'horizon': 'now', 'status': 'in_progress', 'category': 'feature', 'owner': 'alice', 'effort': 4, 'impact': 5, 'confidence': 1, 'ease': 5}]
            zp = t / 'zero-cap.json'
            zp.write_text(json.dumps(zero_rm), encoding='utf-8')
            rz = _run_py(SCRIPTS / 'roadmap_engine.py', 'audit', str(dd), '--roadmap', str(zp))
            self.assertEqual(rz.returncode, 2)
            zrep = json.loads(rz.stdout)
            self.assertIn('capacity_overcommitted', {b['code'] for b in zrep['blockers']})
            self.assertEqual(zrep['items'][0]['iceScore'], '25.00')  # 5 * 1 * 5 = 25, NOT 250!

            # Vague AC with version digit ("SAML 2.0 is fast") must still be caught!
            vague_sp = _valid_spec(spec_id='vague-ac-test', roadmap_item_id='')
            vague_sp['requirements'][0]['acceptanceCriteria'] = ['SAML 2.0 login feels fast and intuitive']
            vp = t / 'vague-spec.json'
            vp.write_text(json.dumps(vague_sp), encoding='utf-8')
            rv = _run_py(SCRIPTS / 'spec_gate.py', 'evaluate', str(dd), '--spec', str(vp))
            self.assertEqual(rv.returncode, 2)
            v_exc = [w for w in json.loads(rv.stdout)['waivableExceptions'] if w['code'] == 'vague_acceptance_criteria']
            self.assertEqual(len(v_exc), 1)
            self.assertEqual(v_exc[0]['terms'], ['fast', 'intuitive'])

            # Project boards (including <!-- in roadmap title) -> verify inline JSON parses cleanly + cross-audit a11y
            boards_dir = t / 'boards'
            r_b = _run_py(SCRIPTS / 'build_boards.py', str(dd), '--boards-dir', str(boards_dir))
            self.assertEqual(r_b.returncode, 0, r_b.stderr)
            a11y_dir = t / 'a11y-tmp'
            for bname in ('roadmap-and-capacity-board', 'specs-and-metrics-board'):
                html_p = boards_dir / bname / 'index.html'
                self.assertTrue(html_p.is_file())
                html_txt = html_p.read_text(encoding='utf-8')
                m = html_txt.split('<script id="board-initial-data" type="application/json">', 1)[1].split('</script>', 1)[0]
                json.loads(m)  # Must be strictly valid JSON even with <!-- in data
                r_a11y = _run_py(A11Y_SCRIPT, 'audit', str(a11y_dir), '--target', str(html_p))
                self.assertEqual(r_a11y.returncode, 0, f'{bname} a11y failed: {r_a11y.stdout} {r_a11y.stderr}')


if __name__ == '__main__':
    unittest.main()
