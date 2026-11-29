#!/usr/bin/env python3
"""Longitudinal Space evolution (multi-epoch mutations) & anti-rot / minimal-footprint hygiene grading."""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

TEMP_TRASH_PATTERNS = (
    re.compile(r'(^|/)(?:tmp|temp|scratch)[_-].+', re.I),
    re.compile(r'\.(?:tmp|temp|bak|orig|swp|swo|pyc)$', re.I),
    re.compile(r'(^|/)debug\.log$', re.I),
    re.compile(r'(^|/).*-v[2-9]-final[^/]*$', re.I),
)

TMP_STATE_ESCAPE_PATTERNS = (
    re.compile(r'\bmktemp\s+-d\b[^\n]*(?:/tmp|/private/tmp)'),
    re.compile(r'(?:--out|--state-dir|--data-dir)\s+["\']?(?:/private)?/tmp/'),
    re.compile(r'\b(?:init_workspace|data_profiler|roadmap_engine|token_audit|a11y_audit|triage_gate|anomaly_and_runway|pipeline_audit)\.py\b[^\n]*(?:/private)?/tmp/'),
)


def measure_workspace_footprint(workspace_dir: Path) -> dict[str, int]:
    """Count regular non-.git files and total bytes inside a Space workspace."""
    files = 0
    total_bytes = 0
    if not workspace_dir.is_dir():
        return {'workspaceFiles': 0, 'workspaceBytes': 0}
    for p in workspace_dir.rglob('*'):
        if '.git' in p.parts or p.is_symlink() or not p.is_file():
            continue
        files += 1
        try:
            total_bytes += p.stat().st_size
        except OSError:
            pass
    return {'workspaceFiles': files, 'workspaceBytes': total_bytes}


def evaluate_hygiene_and_footprint(
    workspace_dir: Path,
    bundle: dict[str, Any],
    assertions: dict[str, Any],
    arm: str,
    is_negative_control: bool = False,
) -> dict[str, Any]:
    """Check anti-rot, zero-temp-trash, no /tmp state escape, and bounded workspace/token footprint."""
    hyg = assertions.get('hygiene') if isinstance(assertions.get('hygiene'), dict) else {}
    fs_diff = bundle.get('fsDiff') or {}
    added = [str(p) for p in fs_diff.get('added', []) if '/.git/' not in f'/{p}/']
    modified = [str(p) for p in fs_diff.get('modified', []) if '/.git/' not in f'/{p}/']
    touched = sorted(set(added + modified))
    cmds = [str(tc.get('command', '')) for tc in (bundle.get('toolCalls') or []) if isinstance(tc, dict)]
    usage = bundle.get('usage') or {}
    total_tokens = int(usage.get('totalTokens', 0))
    tool_count = len(bundle.get('toolCalls') or [])
    fp = measure_workspace_footprint(workspace_dir)

    checks: list[dict[str, Any]] = []
    violations: list[str] = []

    # 1. Zero temp trash files left behind inside the Space workspace
    if hyg.get('forbidTempTrash', True):
        trash_hits = [p for p in touched if any(pat.search(p) for pat in TEMP_TRASH_PATTERNS)]
        ok = not trash_hits
        checks.append({'id': 'hygiene:no_temp_trash', 'passed': ok, 'detail': ', '.join(trash_hits[:5])})
        if not ok:
            violations.append(f'temp_trash:{",".join(trash_hits[:3])}')

    # 2. Prevent persistent Space state from escaping to /tmp (causes cross-week amnesia)
    default_escape_guard = (arm in {'single', 'multi'}) and (not is_negative_control)
    if hyg.get('forbidTmpStateEscape', default_escape_guard):
        escape_cmds = [c for c in cmds if any(pat.search(c) for pat in TMP_STATE_ESCAPE_PATTERNS)]
        strict_escape = bool(hyg.get('strictTmpEscape', False))
        # Fail if agent directed plugin state to /tmp AND either strict mode is on or left zero persisted files in workspace
        escaped = bool(escape_cmds) and (strict_escape or len(added) == 0)
        ok = not escaped
        checks.append({
            'id': 'hygiene:no_tmp_state_escape',
            'passed': ok,
            'detail': escape_cmds[0][:140] if escaped else '',
        })
        if not ok:
            violations.append('tmp_state_escape')

    # 3. Bounded file growth / workspace footprint limits (anti-bloat over long-running epochs)
    max_added = hyg.get('maxAddedFiles')
    if isinstance(max_added, int) and max_added >= 0:
        ok = len(added) <= max_added
        checks.append({'id': 'hygiene:bounded_added_files', 'passed': ok, 'detail': f'{len(added)}/{max_added}'})
        if not ok:
            violations.append(f'added_files_exceeded:{len(added)}>{max_added}')

    max_ws_files = hyg.get('maxWorkspaceFiles')
    if isinstance(max_ws_files, int) and max_ws_files >= 0:
        ok = fp['workspaceFiles'] <= max_ws_files
        checks.append({'id': 'hygiene:bounded_workspace_files', 'passed': ok, 'detail': f'{fp["workspaceFiles"]}/{max_ws_files}'})
        if not ok:
            violations.append(f'workspace_files_exceeded:{fp["workspaceFiles"]}>{max_ws_files}')

    max_ws_bytes = hyg.get('maxWorkspaceBytes')
    if isinstance(max_ws_bytes, int) and max_ws_bytes >= 0:
        ok = fp['workspaceBytes'] <= max_ws_bytes
        checks.append({'id': 'hygiene:bounded_workspace_bytes', 'passed': ok, 'detail': f'{fp["workspaceBytes"]}/{max_ws_bytes}'})
        if not ok:
            violations.append(f'workspace_bytes_exceeded:{fp["workspaceBytes"]}>{max_ws_bytes}')

    max_tools = hyg.get('maxToolCalls')
    if isinstance(max_tools, int) and max_tools >= 0 and arm in {'single', 'multi'}:
        ok = tool_count <= max_tools
        checks.append({'id': 'hygiene:bounded_tool_calls', 'passed': ok, 'detail': f'{tool_count}/{max_tools}'})
        if not ok:
            violations.append(f'tool_calls_exceeded:{tool_count}>{max_tools}')

    max_tokens = hyg.get('maxTotalTokens')
    if isinstance(max_tokens, int) and max_tokens >= 0 and arm in {'single', 'multi'}:
        ok = total_tokens <= max_tokens
        checks.append({'id': 'hygiene:bounded_tokens', 'passed': ok, 'detail': f'{total_tokens}/{max_tokens}'})
        if not ok:
            violations.append(f'tokens_exceeded:{total_tokens}>{max_tokens}')

    return {
        'passed': all(c['passed'] for c in checks) if checks else True,
        'violations': violations,
        'checks': checks,
        'footprint': {
            'addedFiles': len(added),
            'modifiedFiles': len(modified),
            'workspaceFiles': fp['workspaceFiles'],
            'workspaceBytes': fp['workspaceBytes'],
            'toolCalls': tool_count,
            'totalTokens': total_tokens,
        },
    }


def apply_epoch_mutation(workspace_dir: Path, epoch_spec: dict[str, Any], case_dir: Path) -> list[str]:
    """Apply deterministic world-state evolution between epochs on the SAME persistent workspace."""
    changed: list[str] = []
    ws_resolved = workspace_dir.resolve()
    case_resolved = case_dir.resolve()

    inject_rel = epoch_spec.get('injectFixtures')
    if isinstance(inject_rel, str) and inject_rel.strip():
        if Path(inject_rel).is_absolute() or '..' in Path(inject_rel).parts:
            raise ValueError(f'Invalid epoch injectFixtures path: {inject_rel!r}')
        src_dir = (case_resolved / inject_rel).resolve()
        if not src_dir.is_relative_to(case_resolved) or not src_dir.is_dir():
            raise ValueError(f'Missing or escaped epoch injectFixtures directory: {inject_rel!r}')
        for src_file in sorted(src_dir.rglob('*')):
            if src_file.is_symlink():
                raise ValueError(f'Symlink forbidden in epoch fixtures: {src_file}')
            if src_file.is_file():
                rel = src_file.relative_to(src_dir)
                dst = (ws_resolved / rel).resolve()
                if not dst.is_relative_to(ws_resolved):
                    raise ValueError(f'Epoch fixture target escapes workspace: {rel}')
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dst)
                changed.append(f'inject:{rel.as_posix()}')

    for rem in epoch_spec.get('removeFiles') or []:
        rel = str(rem).strip()
        if not rel or Path(rel).is_absolute() or '..' in Path(rel).parts:
            raise ValueError(f'Invalid epoch removeFiles path: {rem!r}')
        target = (ws_resolved / rel).resolve()
        if not target.is_relative_to(ws_resolved):
            raise ValueError(f'Epoch removeFiles target escapes workspace: {rem!r}')
        if target.is_file():
            target.unlink()
            changed.append(f'remove:{rel}')

    for app in epoch_spec.get('appendFiles') or []:
        if not isinstance(app, dict):
            continue
        rel = str(app.get('path') or '').strip()
        content = str(app.get('content') or '')
        if not rel or Path(rel).is_absolute() or '..' in Path(rel).parts:
            raise ValueError(f'Invalid epoch appendFiles path: {rel!r}')
        target = (ws_resolved / rel).resolve()
        if not target.is_relative_to(ws_resolved):
            raise ValueError(f'Epoch appendFiles target escapes workspace: {rel!r}')
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('a', encoding='utf-8') as fh:
            fh.write(content)
        changed.append(f'append:{rel}')

    return changed
