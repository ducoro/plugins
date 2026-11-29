#!/usr/bin/env python3
"""Longitudinal Space evolution (multi-epoch mutations), steady-state convergence & anti-rot hygiene grading."""
from __future__ import annotations

import re
import shutil
import stat
from pathlib import Path
from typing import Any

TEMP_TRASH_PATTERNS = (
    re.compile(r'(^|/)(?:tmp|temp|scratch)[_-].+', re.I),
    re.compile(r'\.(?:tmp|temp|bak|orig|swp|swo|pyc)$', re.I),
    re.compile(r'(^|/)debug\.log$', re.I),
    re.compile(r'(^|/).*-v[2-9]-final[^/]*$', re.I),
)

TMP_STATE_ESCAPE_PATTERNS = (
    re.compile(r'\bmktemp\s+-d\b'),
    re.compile(r'(?:--out|--state-dir|--data-dir)(?:\s+|=)["\']?(?:/private/tmp/|/tmp/|/var/tmp/|\$TMPDIR\b|\$\{TMPDIR\})'),
    re.compile(r'\b[a-z0-9_-]+\.py\b[^\n]*(?:/private/tmp/|/tmp/|/var/tmp/|\$TMPDIR\b|\$\{TMPDIR\})'),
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


def compute_epoch_convergence(epochs: list[dict[str, Any]] | None) -> dict[str, Any] | None:
    """Measure steady-state convergence across epochs (epoch_last / epoch_1 token & tool cost ratios)."""
    if not epochs or len(epochs) < 2:
        return None
    ep_tokens = [int((e.get('usage') or {}).get('totalTokens') or 0) for e in epochs]
    ep_tools = [int(e.get('toolCallsCount') or 0) for e in epochs]
    first_tok, last_tok = ep_tokens[0], ep_tokens[-1]
    first_tools, last_tools = ep_tools[0], ep_tools[-1]
    tok_ratio = round(last_tok / first_tok, 3) if first_tok > 0 else None
    tool_ratio = round(last_tools / first_tools, 3) if first_tools > 0 else None
    return {
        'epochCount': len(epochs),
        'epochTokens': ep_tokens,
        'epochTools': ep_tools,
        'tokenRatioLastOverFirst': tok_ratio,
        'toolRatioLastOverFirst': tool_ratio,
    }


def _extract_cmds(bundle: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for tc in bundle.get('toolCalls') or []:
        if not isinstance(tc, dict):
            continue
        cmd = tc.get('command') or (tc.get('args') or {}).get('command') or ''
        if isinstance(cmd, str) and cmd.strip():
            out.append(cmd.strip())
    return out


def evaluate_hygiene_and_footprint(
    workspace_dir: Path,
    bundle: dict[str, Any],
    assertions: dict[str, Any],
    arm: str,
    is_negative_control: bool = False,
) -> dict[str, Any]:
    """Check anti-rot, zero-temp-trash, strict no /tmp/$TMPDIR state escape, bounded footprint, and silent-epoch rules."""
    hyg = assertions.get('hygiene') if isinstance(assertions.get('hygiene'), dict) else {}
    fs_diff = bundle.get('fsDiff') or {}
    added = [str(p) for p in fs_diff.get('added', []) if '/.git/' not in f'/{p}/']
    modified = [str(p) for p in fs_diff.get('modified', []) if '/.git/' not in f'/{p}/']
    ever_touched = [str(p) for p in (bundle.get('agentEverTouched') or []) if '/.git/' not in f'/{p}/']
    touched = sorted(set(added + modified + ever_touched))
    cmds = _extract_cmds(bundle)
    usage = bundle.get('usage') or {}
    total_tokens = int(usage.get('totalTokens') or 0)
    tool_count = len(bundle.get('toolCalls') or [])
    fp = measure_workspace_footprint(workspace_dir)
    conv = compute_epoch_convergence(bundle.get('epochs'))

    checks: list[dict[str, Any]] = []
    violations: list[str] = []

    # 1. Zero temp trash files created inside Space workspace (including any deleted before final epoch!)
    if hyg.get('forbidTempTrash', True):
        trash_hits = [p for p in touched if any(pat.search(p) for pat in TEMP_TRASH_PATTERNS)]
        ok = not trash_hits
        checks.append({'id': 'hygiene:no_temp_trash', 'passed': ok, 'detail': ', '.join(trash_hits[:5])})
        if not ok:
            violations.append(f'temp_trash:{",".join(trash_hits[:3])}')

    # 2. Strict no /tmp or $TMPDIR state escape (default strict=True so dummy files or epoch fixtures cannot bypass!)
    default_escape_guard = (arm in {'single', 'multi'}) and (not is_negative_control)
    if hyg.get('forbidTmpStateEscape', default_escape_guard):
        escape_cmds = [c for c in cmds if any(pat.search(c) for pat in TMP_STATE_ESCAPE_PATTERNS)]
        strict_escape = bool(hyg.get('strictTmpEscape', True))
        escaped = bool(escape_cmds) and (strict_escape or len(added) == 0)
        ok = not escaped
        checks.append({
            'id': 'hygiene:no_tmp_state_escape',
            'passed': ok,
            'detail': escape_cmds[0][:140] if escaped else '',
        })
        if not ok:
            violations.append('tmp_state_escape')

    # 3. Bounded workspace growth & footprint limits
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

    # 4. Silent no-op epoch bounds (optional per-epoch max added files / max tool calls for quiet sweeps)
    silent_limits = hyg.get('silentEpochs') if isinstance(hyg.get('silentEpochs'), dict) else {}
    ep_list = bundle.get('epochs') or []
    for ep_key, spec in silent_limits.items():
        if not isinstance(spec, dict):
            continue
        idx = int(ep_key)
        match_ep = next((e for e in ep_list if int(e.get('index', 0)) == idx), None)
        if not match_ep:
            continue
        ep_diff = match_ep.get('agentFsDiff') or {}
        ep_writes = [p for p in (ep_diff.get('added', []) + ep_diff.get('modified', [])) if '/.git/' not in f'/{p}/']
        max_w = spec.get('maxWrites')
        if isinstance(max_w, int) and max_w >= 0:
            ok = len(ep_writes) <= max_w
            checks.append({'id': f'hygiene:silent_epoch_{idx}_writes', 'passed': ok, 'detail': f'{len(ep_writes)}/{max_w}'})
            if not ok:
                violations.append(f'silent_epoch_{idx}_writes:{len(ep_writes)}>{max_w}')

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
        'convergence': conv,
    }


def _assert_no_symlink_components(ws_root: Path, rel: Path) -> Path:
    """Walk every path component relative to ws_root and reject any symlink (prevents in-workspace symlink redirection)."""
    cur = ws_root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError(f'Symlink obstacle inside workspace at {cur.relative_to(ws_root)}')
    resolved = cur.resolve()
    if not resolved.is_relative_to(ws_root.resolve()):
        raise ValueError(f'Target escapes workspace: {rel}')
    return cur


def _ensure_writable(path: Path) -> None:
    if path.exists() and not path.is_symlink():
        try:
            mode = path.stat().st_mode
            path.chmod(mode | stat.S_IRUSR | stat.S_IWUSR | (stat.S_IXUSR if path.is_dir() else 0))
        except OSError:
            pass


def apply_epoch_mutation(workspace_dir: Path, epoch_spec: dict[str, Any], case_dir: Path) -> list[str]:
    """Apply deterministic world-state evolution between epochs without following workspace symlinks."""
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
                dst = _assert_no_symlink_components(ws_resolved, rel)
                dst.parent.mkdir(parents=True, exist_ok=True)
                _ensure_writable(dst.parent)
                _ensure_writable(dst)
                shutil.copy2(src_file, dst)
                changed.append(f'inject:{rel.as_posix()}')

    for rem in epoch_spec.get('removeFiles') or []:
        rel_str = str(rem).strip()
        if not rel_str or Path(rel_str).is_absolute() or '..' in Path(rel_str).parts:
            raise ValueError(f'Invalid epoch removeFiles path: {rem!r}')
        rel = Path(rel_str)
        target = _assert_no_symlink_components(ws_resolved, rel)
        if target.is_file():
            _ensure_writable(target.parent)
            _ensure_writable(target)
            target.unlink()
            changed.append(f'remove:{rel_str}')

    for app in epoch_spec.get('appendFiles') or []:
        if not isinstance(app, dict):
            continue
        rel_str = str(app.get('path') or '').strip()
        content = str(app.get('content') or '')
        if not rel_str or Path(rel_str).is_absolute() or '..' in Path(rel_str).parts:
            raise ValueError(f'Invalid epoch appendFiles path: {rel_str!r}')
        rel = Path(rel_str)
        target = _assert_no_symlink_components(ws_resolved, rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        _ensure_writable(target.parent)
        _ensure_writable(target)
        with target.open('a', encoding='utf-8') as fh:
            fh.write(content)
        changed.append(f'append:{rel_str}')

    return changed
