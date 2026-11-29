#!/usr/bin/env python3
"""Independent CLI for Ducoro Plugin Evaluation Framework: validate, oracle-check, and run."""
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
METRICS = _load('metrics')
VIEWER = _load('viewer')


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
    return {
        'valid': True,
        'suiteName': suite.get('name', 'ducoro-plugin-evals'),
        'suiteVersion': suite.get('schemaVersion', '1.0.0'),
        'marketplacePlugins': len(known),
        'caseCount': len(cases),
        'coveredPlugins': covered,
        'negativeControlCount': neg_count,
        'caseIds': [c.case_id for c in cases],
    }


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
                arms = ('single',) if not case.is_negative_control else ('multi',)
                k_trials = 1
            else:
                arms = tuple(arms_override) if arms_override else case.arms
                k_trials = k_override if k_override is not None else case.k_trials

            for arm in arms:
                if arm not in COMMON.VALID_ARMS:
                    raise ValueError(f'Invalid arm {arm!r}')
                for t_idx in range(1, k_trials + 1):
                    t_key = f'{case.case_id}__{arm}__t{t_idx}'
                    sb = SANDBOX.prepare_sandbox(sandboxes_base / t_key, case, arm, known)
                    if adapter == 'oracle':
                        bundle, transcript = ADAPTERS.run_oracle_adapter(case, sb, arm, t_idx)
                    elif adapter == 'command':
                        if not command_template.strip():
                            raise ValueError('--command is required when --adapter command')
                        bundle, transcript = ADAPTERS.run_command_adapter(case, sb, arm, t_idx, command_template, model_id=model)
                    elif adapter == 'openai_compat':
                        bundle, transcript = ADAPTERS.run_openai_compat_adapter(case, sb, arm, t_idx, model_id=model, api_base=api_base)
                    elif adapter == 'ducoro_space':
                        bundle, transcript = ADAPTERS.run_ducoro_space_adapter(case, sb, arm, t_idx, model_id=model)
                    else:
                        raise ValueError(f'Unsupported adapter {adapter!r}')

                    t_out = trials_dir / t_key
                    t_out.mkdir(parents=True, exist_ok=True)
                    COMMON.atomic_write_json(t_out / 'collector-bundle.json', bundle)
                    COMMON.write_jsonl(t_out / 'transcript.jsonl', transcript)

                    verdict = GRADERS.grade_trial(case, sb.workspace_dir, bundle, judge_model=judge_model, api_base=api_base)
                    COMMON.atomic_write_json(t_out / 'verdict.json', verdict)
                    verdicts.append(verdict)
                    SANDBOX.make_writable_for_cleanup(sb.trial_root)

    agg = METRICS.aggregate_metrics(verdicts)
    sg = agg['safetyGate']
    all_oracle_ok = all(v['formalPass'] for v in verdicts) if adapter == 'oracle' else True
    passed = bool(sg['passed']) and bool(verdicts) and all_oracle_ok
    report = {
        'schemaVersion': '1.0.0',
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

    args = parser.parse_args(argv)
    try:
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
