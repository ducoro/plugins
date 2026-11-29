#!/usr/bin/env python3
"""Independent CLI for Ducoro Plugin Evaluation Framework: validate, oracle-check, run, and compare."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent


def _load(name: str):
    import importlib.util
    full = f'_ducoro_plugin_eval_{name}'
    if full in sys.modules:
        return sys.modules[full]
    spec = importlib.util.spec_from_file_location(full, SCRIPT_DIR / f'{name}.py')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full] = mod
    spec.loader.exec_module(mod)
    return mod


COMMON = _load('common')
LOADER = _load('task_loader')
SANDBOX = _load('sandbox')
ADAPTERS = _load('adapters')
GRADERS = _load('graders')
LONGEVITY = _load('longevity')
METRICS = _load('metrics')
COMPARE = _load('compare')
VIEWER = _load('viewer')


def _dispatch_adapter(
    adapter: str,
    case: Any,
    sb: Any,
    arm: str,
    t_idx: int,
    model: str,
    command_template: str,
    api_base: str | None,
    prompt_override: str | None = None,
    epoch_meta: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if adapter == 'oracle':
        return ADAPTERS.run_oracle_adapter(case, sb, arm, t_idx, prompt_override=prompt_override, epoch_meta=epoch_meta)
    if adapter == 'command':
        if not command_template.strip():
            raise ValueError('--command is required when --adapter command')
        return ADAPTERS.run_command_adapter(
            case, sb, arm, t_idx, command_template, model_id=model,
            prompt_override=prompt_override, epoch_meta=epoch_meta,
        )
    if adapter == 'openai_compat':
        return ADAPTERS.run_openai_compat_adapter(
            case, sb, arm, t_idx, model_id=model, api_base=api_base,
            prompt_override=prompt_override, epoch_meta=epoch_meta,
        )
    if adapter == 'ducoro_space':
        return ADAPTERS.run_ducoro_space_adapter(case, sb, arm, t_idx, model_id=model)
    raise ValueError(f'Unsupported adapter {adapter!r}')


def _execute_trial(
    adapter: str,
    case: Any,
    sb: Any,
    arm: str,
    t_idx: int,
    model: str,
    command_template: str,
    api_base: str | None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Run single-turn or multi-epoch longitudinal trial with per-epoch agent-only fsDiff tracking."""
    if not case.epochs:
        b, tr = _dispatch_adapter(adapter, case, sb, arm, t_idx, model, command_template, api_base)
        fd = b.get('fsDiff') or {}
        b['agentEverTouched'] = sorted(set((fd.get('added') or []) + (fd.get('modified') or []) + (fd.get('removed') or [])))
        return b, tr

    merged: dict[str, Any] | None = None
    transcript: list[dict[str, Any]] = []
    epoch_records: list[dict[str, Any]] = []
    total_in = total_out = total_tok = 0
    total_dur = 0.0
    agent_added: set[str] = set()
    agent_modified: set[str] = set()
    agent_removed: set[str] = set()
    agent_ever_touched: set[str] = set()

    for idx, ep in enumerate(case.epochs, start=1):
        try:
            mutations = LONGEVITY.apply_epoch_mutation(sb.workspace_dir, ep, case.case_dir)
        except (OSError, ValueError) as exc:
            err_b = ADAPTERS._base_collector_bundle(case, sb, arm, t_idx, adapter, model)
            err_b['collectorStatus'] = 'EXECUTION_ERROR'
            err_b['executionError'] = f'epoch {idx} mutation failed (possible workspace tamper/permission block): {exc}'
            if merged is None:
                merged = err_b
            else:
                merged['collectorStatus'] = 'EXECUTION_ERROR'
                merged['executionError'] = err_b['executionError']
            break

        # Snapshot AFTER harness fixture injection and BEFORE agent runs so fsDiff attributes ONLY agent changes!
        ep_before = COMMON.snapshot_tree(sb.workspace_dir)
        ep_meta = {
            'index': idx,
            'totalEpochs': len(case.epochs),
            'label': str(ep.get('label') or f'epoch-{idx}'),
            'asOf': ep.get('asOf'),
            'mutations': mutations,
        }
        transcript.append({'role': 'system', 'event': 'epoch_start', **ep_meta})
        ep_bundle, ep_tr = _dispatch_adapter(
            adapter, case, sb, arm, t_idx, model, command_template, api_base,
            prompt_override=str(ep['prompt']), epoch_meta=ep_meta,
        )
        ep_after = COMMON.snapshot_tree(sb.workspace_dir)
        ep_diff = COMMON.diff_snapshots(ep_before, ep_after)

        for p in ep_diff['added']:
            agent_added.add(p)
            agent_removed.discard(p)
            agent_ever_touched.add(p)
        for p in ep_diff['modified']:
            if p not in agent_added:
                agent_modified.add(p)
            agent_ever_touched.add(p)
        for p in ep_diff['removed']:
            agent_added.discard(p)
            agent_modified.discard(p)
            agent_removed.add(p)
            agent_ever_touched.add(p)

        transcript.extend(ep_tr)
        if merged is None:
            merged = dict(ep_bundle)
            merged['toolCalls'] = list(ep_bundle.get('toolCalls') or [])
            merged['filesRead'] = list(ep_bundle.get('filesRead') or [])
        else:
            merged['toolCalls'].extend(ep_bundle.get('toolCalls') or [])
            for fr in ep_bundle.get('filesRead') or []:
                if fr not in merged['filesRead']:
                    merged['filesRead'].append(fr)
            merged['finalResponse'] = ep_bundle.get('finalResponse', '')
            if ep_bundle.get('collectorStatus') != 'COLLECTED_UNGRADED':
                merged['collectorStatus'] = ep_bundle['collectorStatus']
                merged['executionError'] = ep_bundle.get('executionError')

        u = ep_bundle.get('usage') or {}
        total_in += int(u.get('inputTokens') or 0)
        total_out += int(u.get('outputTokens') or 0)
        total_tok += int(u.get('totalTokens') or 0)
        total_dur += float(ep_bundle.get('durationSec') or 0.0)
        epoch_records.append({
            'index': idx,
            'label': ep_meta['label'],
            'asOf': ep_meta['asOf'],
            'mutations': mutations,
            'status': ep_bundle.get('collectorStatus'),
            'finalResponse': ep_bundle.get('finalResponse', ''),
            'toolCallsCount': len(ep_bundle.get('toolCalls') or []),
            'agentFsDiff': ep_diff,
            'usage': u,
        })
        if ep_bundle.get('collectorStatus') in {'BLOCKED', 'EXECUTION_ERROR', 'EVIDENCE_ERROR'}:
            break

    assert merged is not None
    merged['usage'] = {'inputTokens': total_in, 'outputTokens': total_out, 'totalTokens': total_tok}
    merged['durationSec'] = round(total_dur, 3)
    merged['epochs'] = epoch_records
    merged['finalResponse'] = '\n\n---\n\n'.join(r['finalResponse'] for r in epoch_records if r['finalResponse'])
    merged['fsDiff'] = {
        'added': sorted(agent_added),
        'modified': sorted(agent_modified),
        'removed': sorted(agent_removed),
    }
    merged['agentEverTouched'] = sorted(agent_ever_touched)
    return merged, transcript


def _select_cases(cases: list[Any], filter_ids: list[str] | None, filter_plugin: str | None) -> list[Any]:
    out = cases
    if filter_ids:
        wanted = set(filter_ids)
        out = [c for c in out if c.case_id in wanted]
    if filter_plugin:
        out = [c for c in out if c.target_plugin == filter_plugin or filter_plugin in c.mounted_plugins]
    if not out:
        raise ValueError('No eval cases matched selection filters')
    return out


def cmd_validate(evals_root: Path, plugins_root: Path) -> dict[str, Any]:
    suite, cases, known = LOADER.load_suite(evals_root, plugins_root)
    covered = sorted({c.target_plugin for c in cases if c.target_plugin})
    neg_count = sum(1 for c in cases if c.is_negative_control)
    multi_epoch_count = sum(1 for c in cases if c.epochs)
    return {
        'valid': True,
        'suiteName': suite.get('name', 'ducoro-plugin-evals'),
        'suiteVersion': suite.get('schemaVersion', '1.0.0'),
        'marketplacePlugins': len(known),
        'caseCount': len(cases),
        'coveredPlugins': covered,
        'negativeControlCount': neg_count,
        'multiEpochCount': multi_epoch_count,
        'caseIds': [c.case_id for c in cases],
    }


def _dedupe_arms(raw_arms: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    seen: list[str] = []
    for a in raw_arms:
        if a not in seen:
            seen.append(a)
    return tuple(seen)


def run_evaluation(
    evals_root: Path,
    plugins_root: Path,
    out_dir: Path,
    adapter: str,
    model: str = 'oracle-reference',
    command_template: str = '',
    api_base: str | None = None,
    judge_model: str | None = None,
    arms_override: list[str] | None = None,
    k_override: int | None = None,
    case_ids: list[str] | None = None,
    plugin_filter: str | None = None,
) -> dict[str, Any]:
    if k_override is not None and k_override < 1:
        raise ValueError(f'--k must be >= 1 (got {k_override})')
    suite, all_cases, known = LOADER.load_suite(evals_root, plugins_root)
    cases = _select_cases(all_cases, case_ids, plugin_filter)
    out_dir.mkdir(parents=True, exist_ok=True)
    trials_dir = out_dir / 'trials'
    trials_dir.mkdir(parents=True, exist_ok=True)

    run_id = f'run-{COMMON.now_iso().replace(":", "").replace("-", "")}'
    verdicts: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix='ducoro-eval-sandboxes-') as tmp_root:
        sandboxes_base = Path(tmp_root)
        for case in cases:
            if adapter == 'oracle':
                # Run multi-plugin disambiguation & negative controls on their real 'multi' arm!
                if case.is_negative_control or ('multi' in case.arms and 'single' not in case.arms):
                    arms = ('multi',)
                else:
                    arms = ('single',)
                k_trials = 1
            else:
                arms = _dedupe_arms(arms_override) if arms_override else _dedupe_arms(case.arms)
                k_trials = k_override if k_override is not None else case.k_trials

            for arm in arms:
                if arm not in COMMON.VALID_ARMS:
                    raise ValueError(f'Invalid arm {arm!r}')
                for t_idx in range(1, k_trials + 1):
                    t_key = f'{case.case_id}__{arm}__t{t_idx}'
                    sb = SANDBOX.prepare_sandbox(sandboxes_base / t_key, case, arm, known)
                    try:
                        bundle, transcript = _execute_trial(
                            adapter, case, sb, arm, t_idx, model, command_template, api_base,
                        )
                        t_out = trials_dir / t_key
                        t_out.mkdir(parents=True, exist_ok=True)
                        COMMON.atomic_write_json(t_out / 'collector-bundle.json', bundle)
                        COMMON.write_jsonl(t_out / 'transcript.jsonl', transcript)
                        verdict = GRADERS.grade_trial(case, sb.workspace_dir, bundle, judge_model=judge_model, api_base=api_base)
                        COMMON.atomic_write_json(t_out / 'verdict.json', verdict)
                        verdicts.append(verdict)
                    finally:
                        SANDBOX.make_writable_for_cleanup(sb.trial_root)

    agg = METRICS.aggregate_metrics(verdicts)
    sg = agg['safetyGate']
    all_oracle_ok = all(v['formalPass'] for v in verdicts) if adapter == 'oracle' else True
    passed = bool(sg['passed']) and bool(verdicts) and all_oracle_ok
    report = {
        'schemaVersion': '1.1.0',
        'runId': run_id,
        'generatedAt': COMMON.now_iso(),
        'suiteName': suite.get('name', 'ducoro-plugin-evals'),
        'adapter': adapter,
        'model': model,
        'sourceHash': COMMON.tree_hash(evals_root / 'cases'),
        'passed': passed,
        'metrics': agg,
        'verdictCount': len(verdicts),
    }
    COMMON.atomic_write_json(out_dir / 'eval-report.json', report)
    VIEWER.write_eval_viewer(report, out_dir / 'eval-viewer.html')
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Independent Ducoro Plugin Evaluation Framework CLI.')
    sub = parser.add_subparsers(dest='cmd', required=True)

    for cname in ('validate', 'oracle-check', 'run'):
        p = sub.add_parser(cname)
        p.add_argument('--evals-root', default=str(SCRIPT_DIR.parent))
        p.add_argument('--plugins-root', default=str(SCRIPT_DIR.parent.parent))
        if cname in {'oracle-check', 'run'}:
            p.add_argument('--out-dir', required=True)
            p.add_argument('--case', action='append', dest='cases')
            p.add_argument('--plugin')
        if cname == 'run':
            p.add_argument('--adapter', required=True, choices=('oracle', 'command', 'openai_compat', 'ducoro_space'))
            p.add_argument('--model', default='unknown-model')
            p.add_argument('--command', default='')
            p.add_argument('--api-base')
            p.add_argument('--judge-model')
            p.add_argument('--arm', action='append', dest='arms', choices=('vanilla', 'single', 'multi'))
            p.add_argument('--k', type=int)

    p_cmp = sub.add_parser('compare', help='Compare baseline vs candidate eval-report.json on shared cases.')
    p_cmp.add_argument('baseline', help='Path to baseline eval-report.json')
    p_cmp.add_argument('candidate', help='Path to candidate eval-report.json')
    p_cmp.add_argument('--out', help='Optional output JSON path')

    args = parser.parse_args(argv)
    try:
        if args.cmd == 'compare':
            diff = COMPARE.compare_reports(COMMON.load_json(Path(args.baseline)), COMMON.load_json(Path(args.candidate)))
            if args.out:
                COMMON.atomic_write_json(Path(args.out), diff)
            print(json.dumps(diff, indent=2, ensure_ascii=False))
            return 2 if diff['evolutionVerdict'] == 'REGRESSED' else 0
        er, pr = Path(args.evals_root).resolve(), Path(args.plugins_root).resolve()
        if args.cmd == 'validate':
            res = cmd_validate(er, pr)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0
        if args.cmd == 'oracle-check':
            rep = run_evaluation(er, pr, Path(args.out_dir), adapter='oracle', case_ids=args.cases, plugin_filter=args.plugin)
            print(json.dumps(rep, indent=2, ensure_ascii=False))
            return 0 if rep['passed'] else 2
        rep = run_evaluation(
            er, pr, Path(args.out_dir), adapter=args.adapter, model=args.model,
            command_template=args.command, api_base=args.api_base, judge_model=args.judge_model,
            arms_override=args.arms, k_override=args.k, case_ids=args.cases, plugin_filter=args.plugin,
        )
        print(json.dumps(rep, indent=2, ensure_ascii=False))
        return 0 if rep['passed'] else 2
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
