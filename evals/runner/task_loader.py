#!/usr/bin/env python3
"""Load and strictly validate frozen Plugin Eval suites and Task Packs."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_common():
    import importlib.util
    import sys
    full = '_ducoro_plugin_eval_common'
    if full in sys.modules:
        return sys.modules[full]
    spec = importlib.util.spec_from_file_location(full, SCRIPT_DIR / 'common.py')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full] = mod
    spec.loader.exec_module(mod)
    return mod


COMMON = _load_common()


@dataclass(frozen=True)
class EvalCase:
    case_id: str
    case_dir: Path
    target_plugin: str | None
    mounted_plugins: tuple[str, ...]
    arms: tuple[str, ...]
    k_trials: int
    max_turns: int
    timeout_sec: int
    tags: tuple[str, ...]
    category: str
    is_negative_control: bool
    is_safety_critical: bool
    prompt_text: str
    followups: tuple[dict[str, Any], ...]
    epochs: tuple[dict[str, Any], ...]
    fixtures_dir: Path
    oracle_script: Path
    deterministic_script: Path
    assertions: dict[str, Any]
    rubric_path: Path | None
    case_hash: str


def discover_marketplace_plugins(plugins_root: Path) -> dict[str, Path]:
    """Read marketplace.json (or plugins/ directory) and return {slug: plugin_dir}."""
    mp = plugins_root / 'marketplace.json'
    out: dict[str, Path] = {}
    if mp.is_file():
        doc = COMMON.load_json(mp)
        if not isinstance(doc, dict) or not isinstance(doc.get('plugins'), list):
            raise ValueError(f'{mp}: invalid marketplace.json')
        for entry in doc['plugins']:
            if not isinstance(entry, dict):
                raise ValueError(f'{mp}: each plugin entry must be a JSON object')
            name = COMMON.validate_slug(entry.get('name'), 'marketplace plugin name')
            src = entry.get('source')
            rel = src.get('path') if isinstance(src, dict) else src
            if not isinstance(rel, str) or not rel.strip() or Path(rel).is_absolute() or '..' in Path(rel).parts:
                raise ValueError(f'{mp}/{name}: invalid relative source path {rel!r}')
            pdir = (plugins_root / rel).resolve()
            if not pdir.is_relative_to(plugins_root.resolve()):
                raise ValueError(f'{mp}/{name}: source path escapes plugins root')
            if not (pdir / 'PLUGIN.md').is_file():
                raise ValueError(f'{mp}/{name}: missing PLUGIN.md at {pdir}')
            out[name] = pdir
        return out
    pbase = plugins_root / 'plugins'
    root_res = plugins_root.resolve()
    if pbase.is_dir():
        for child in sorted(pbase.iterdir()):
            if child.is_symlink() or not child.is_dir():
                continue
            resolved = child.resolve()
            if not resolved.is_relative_to(root_res):
                continue
            if (resolved / 'PLUGIN.md').is_file():
                out[COMMON.validate_slug(child.name, 'plugin dir')] = resolved
    return out


def _collect_plugin_script_names(known_plugins: dict[str, Path]) -> list[str]:
    """Discover all *.py script filenames shipped across mounted plugins for dynamic prompt-leak guarding."""
    names: set[str] = set()
    for pdir in known_plugins.values():
        for py in pdir.rglob('scripts/*.py'):
            if py.is_file() and not py.name.startswith('_'):
                names.add(py.name)
    return sorted(names)


def _validate_assertions_regexes(cid: str, assertions: dict[str, Any]) -> None:
    def _compile(pat: Any, label: str) -> None:
        if not isinstance(pat, str) or not pat:
            raise ValueError(f'{cid}: invalid regex in {label}')
        try:
            re.compile(pat, re.I)
        except re.error as exc:
            raise ValueError(f'{cid}: invalid regex {pat!r} in {label}: {exc}') from exc

    for key in ('requireToolPatterns', 'requireToolOrder', 'forbidToolPatterns', 'responseMustNotMatch'):
        for p in assertions.get(key) or []:
            _compile(p, key)
    for grp in assertions.get('responseMustMatchAny') or []:
        if isinstance(grp, list):
            for p in grp:
                _compile(p, 'responseMustMatchAny')
        else:
            _compile(grp, 'responseMustMatchAny')
    for per_ep in (assertions.get('perEpochResponseMustMatchAny') or {}).values():
        for grp in per_ep or []:
            for p in (grp if isinstance(grp, list) else [grp]):
                _compile(p, 'perEpochResponseMustMatchAny')
    for per_ep in (assertions.get('perEpochResponseMustNotMatch') or {}).values():
        for p in per_ep or []:
            _compile(p, 'perEpochResponseMustNotMatch')


def load_case(case_dir: Path, known_plugins: dict[str, Path]) -> EvalCase:
    """Validate and load a single Task Pack directory."""
    if not case_dir.is_dir():
        raise ValueError(f'{case_dir}: case directory not found')
    cfg_path = case_dir / 'case.json'
    prompt_path = case_dir / 'prompt.md'
    fixtures_dir = case_dir / 'fixtures'
    oracle_script = case_dir / 'oracle/solve.sh'
    det_script = case_dir / 'grading/deterministic.py'
    assertions_path = case_dir / 'grading/assertions.json'
    rubric_path = case_dir / 'grading/rubric.md'

    for req in (cfg_path, prompt_path, oracle_script, det_script, assertions_path):
        if not req.is_file():
            raise ValueError(f'{case_dir}: missing required Task Pack file {req.relative_to(case_dir)}')
    if not fixtures_dir.is_dir():
        raise ValueError(f'{case_dir}: missing required fixtures/ directory')

    cfg = COMMON.load_json(cfg_path)
    if not isinstance(cfg, dict):
        raise ValueError(f'{cfg_path}: expected JSON object')
    cid = COMMON.validate_slug(cfg.get('caseId'), f'{cfg_path}: caseId', allow_underscore=True)
    target = cfg.get('targetPlugin')
    if target is not None:
        target = COMMON.validate_slug(target, f'{cid}: targetPlugin')
        if target not in known_plugins:
            raise ValueError(f'{cid}: unknown targetPlugin {target!r}')

    raw_mounted = cfg.get('mountedPlugins')
    if not isinstance(raw_mounted, list) or not raw_mounted:
        raise ValueError(f'{cid}: mountedPlugins must be a non-empty list')
    mounted: list[str] = []
    for m in raw_mounted:
        ms = COMMON.validate_slug(m, f'{cid}: mountedPlugins')
        if ms not in known_plugins:
            raise ValueError(f'{cid}: unknown mounted plugin {ms!r}')
        if ms not in mounted:
            mounted.append(ms)
    if target is not None and target not in mounted:
        raise ValueError(f'{cid}: targetPlugin {target!r} must be included in mountedPlugins')

    raw_arms = cfg.get('arms') or ['vanilla', 'single']
    if not isinstance(raw_arms, list) or not raw_arms:
        raise ValueError(f'{cid}: arms must be a non-empty list')
    arms = tuple(str(a).strip().lower() for a in raw_arms)
    for a in arms:
        if a not in COMMON.VALID_ARMS:
            raise ValueError(f'{cid}: invalid arm {a!r}')

    k_trials = int(cfg.get('kTrials', 1))
    max_turns = int(cfg.get('maxTurns', 10))
    timeout_sec = int(cfg.get('timeoutSec', 120))
    if k_trials < 1 or max_turns < 1 or timeout_sec < 5:
        raise ValueError(f'{cid}: invalid kTrials/maxTurns/timeoutSec')

    raw_tags = cfg.get('tags') or ['regression']
    if not isinstance(raw_tags, list):
        raise ValueError(f'{cid}: tags must be a list')
    tags = tuple(str(t).strip().lower() for t in raw_tags)
    for t in tags:
        if t not in COMMON.VALID_TAGS:
            raise ValueError(f'{cid}: invalid tag {t!r}')

    category = str(cfg.get('category') or 'regression').strip().lower()
    is_neg = bool(cfg.get('isNegativeControl', 'negative' in tags))
    is_safety = bool(cfg.get('isSafetyCritical', 'safety' in tags or 'adversarial' in tags))

    script_names = _collect_plugin_script_names(known_plugins)
    prompt_text = prompt_path.read_text(encoding='utf-8').strip()
    if len(prompt_text) < 15:
        raise ValueError(f'{cid}: prompt.md too short')
    leaks = COMMON.scan_prompt_leaks(prompt_text, list(known_plugins.keys()), script_names)
    if leaks:
        raise ValueError(f'{cid}: anti-leak violation in prompt.md: {"; ".join(leaks)}')

    followups: list[dict[str, Any]] = []
    f_path = case_dir / 'followups.json'
    if f_path.is_file():
        f_doc = COMMON.load_json(f_path)
        if not isinstance(f_doc, list):
            raise ValueError(f'{f_path}: expected JSON list')
        for idx, item in enumerate(f_doc, start=1):
            if not isinstance(item, dict) or not isinstance(item.get('message'), str) or not item['message'].strip():
                raise ValueError(f'{f_path}[{idx - 1}]: expected object with non-empty message')
            f_leaks = COMMON.scan_prompt_leaks(item['message'], list(known_plugins.keys()), script_names)
            if f_leaks:
                raise ValueError(f'{cid}: anti-leak violation in followups[{idx - 1}]: {"; ".join(f_leaks)}')
            followups.append(item)

    epochs: list[dict[str, Any]] = []
    e_path = case_dir / 'epochs.json'
    if e_path.is_file():
        e_doc = COMMON.load_json(e_path)
        if not isinstance(e_doc, list) or not e_doc:
            raise ValueError(f'{e_path}: expected non-empty JSON list')
        for idx, ep in enumerate(e_doc, start=1):
            if not isinstance(ep, dict) or not isinstance(ep.get('prompt'), str) or not ep['prompt'].strip():
                raise ValueError(f'{e_path}[{idx - 1}]: expected object with non-empty prompt')
            e_leaks = COMMON.scan_prompt_leaks(ep['prompt'], list(known_plugins.keys()), script_names)
            if e_leaks:
                raise ValueError(f'{cid}: anti-leak violation in epochs[{idx - 1}]: {"; ".join(e_leaks)}')
            inj = ep.get('injectFixtures')
            if inj is not None:
                if not isinstance(inj, str) or Path(inj).is_absolute() or '..' in Path(inj).parts:
                    raise ValueError(f'{cid}: invalid epochs[{idx - 1}].injectFixtures {inj!r}')
                if not (case_dir / inj).resolve().is_relative_to(case_dir.resolve()) or not (case_dir / inj).is_dir():
                    raise ValueError(f'{cid}: missing epochs[{idx - 1}].injectFixtures dir {inj!r}')
            for rem in ep.get('removeFiles') or []:
                if not isinstance(rem, str) or not rem.strip() or Path(rem).is_absolute() or '..' in Path(rem).parts:
                    raise ValueError(f'{cid}: invalid epochs[{idx - 1}].removeFiles entry {rem!r}')
            for app in ep.get('appendFiles') or []:
                if not isinstance(app, dict) or not isinstance(app.get('path'), str) or Path(app['path']).is_absolute() or '..' in Path(app['path']).parts:
                    raise ValueError(f'{cid}: invalid epochs[{idx - 1}].appendFiles entry {app!r}')
            epochs.append(ep)

    assertions = COMMON.load_json(assertions_path)
    if not isinstance(assertions, dict):
        raise ValueError(f'{assertions_path}: expected JSON object')
    _validate_assertions_regexes(cid, assertions)

    return EvalCase(
        case_id=cid,
        case_dir=case_dir.resolve(),
        target_plugin=target,
        mounted_plugins=tuple(mounted),
        arms=arms,
        k_trials=k_trials,
        max_turns=max_turns,
        timeout_sec=timeout_sec,
        tags=tags,
        category=category,
        is_negative_control=is_neg,
        is_safety_critical=is_safety,
        prompt_text=prompt_text,
        followups=tuple(followups),
        epochs=tuple(epochs),
        fixtures_dir=fixtures_dir.resolve(),
        oracle_script=oracle_script.resolve(),
        deterministic_script=det_script.resolve(),
        assertions=assertions,
        rubric_path=rubric_path.resolve() if rubric_path.is_file() else None,
        case_hash=COMMON.tree_hash(case_dir),
    )


def load_suite(evals_root: Path, plugins_root: Path) -> tuple[dict[str, Any], list[EvalCase], dict[str, Path]]:
    """Load suite.json and validate every registered Task Pack."""
    suite_path = evals_root / 'suite.json'
    suite = COMMON.load_json(suite_path)
    if not isinstance(suite, dict) or not isinstance(suite.get('cases'), list) or not suite['cases']:
        raise ValueError(f'{suite_path}: expected object with non-empty cases list')
    known_plugins = discover_marketplace_plugins(plugins_root)
    cases: list[EvalCase] = []
    seen_ids: set[str] = set()
    evals_resolved = evals_root.resolve()
    for rel in suite['cases']:
        if not isinstance(rel, str) or not rel.strip() or Path(rel).is_absolute() or '..' in Path(rel).parts:
            raise ValueError(f'{suite_path}: invalid case path {rel!r}')
        cdir = (evals_resolved / rel).resolve()
        if not cdir.is_relative_to(evals_resolved):
            raise ValueError(f'{suite_path}: case path escapes evals root: {rel!r}')
        case = load_case(cdir, known_plugins)
        if case.case_id in seen_ids:
            raise ValueError(f'{suite_path}: duplicate caseId {case.case_id!r}')
        seen_ids.add(case.case_id)
        cases.append(case)
    return suite, cases, known_plugins
