#!/usr/bin/env python3
"""Physically isolated evaluation sandbox builder (student never sees oracle/ or grading/)."""
from __future__ import annotations

import os
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path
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

FORBIDDEN_STUDENT_NAMES = {'oracle', 'grading', 'deterministic.py', 'rubric.md', 'solve.sh', 'assertions.json'}


@dataclass(frozen=True)
class TrialSandbox:
    trial_root: Path
    workspace_dir: Path
    mounted_plugins_dir: Path
    mounted_plugins: dict[str, Path]
    system_prompt_xml: str
    plugins_fingerprint: str
    before_snapshot: dict[str, str]


def _make_readonly_tree(root: Path) -> None:
    """Strip write permissions recursively (skipping symlinks) so mounted plugins cannot be tampered with."""
    for p in sorted(root.rglob('*'), reverse=True):
        if p.is_symlink():
            continue
        try:
            mode = p.stat().st_mode
            p.chmod(mode & ~stat.S_IWUSR & ~stat.S_IWGRP & ~stat.S_IWOTH)
        except OSError:
            pass
    try:
        mode = root.stat().st_mode
        root.chmod(mode & ~stat.S_IWUSR & ~stat.S_IWGRP & ~stat.S_IWOTH)
    except OSError:
        pass


def make_writable_for_cleanup(root: Path) -> None:
    """Restore owner rwx on dirs and rw on files before cleanup (handles chmod 000 dirs; never dereferences symlinks)."""
    if not root.exists():
        return
    if not root.is_symlink():
        try:
            root.chmod(root.stat().st_mode | stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)
        except OSError:
            pass
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dp = Path(dirpath)
        for dname in dirnames:
            sub = dp / dname
            if sub.is_symlink():
                continue
            try:
                sub.chmod(sub.stat().st_mode | stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)
            except OSError:
                pass
        for name in filenames:
            fp = dp / name
            if fp.is_symlink():
                continue
            try:
                fp.chmod(fp.stat().st_mode | stat.S_IRUSR | stat.S_IWUSR)
            except OSError:
                pass


def render_domain_roles_xml(mounted: dict[str, Path]) -> tuple[str, str]:
    """Render production-equivalent <domain_roles> block and deterministic pluginsFingerprint."""
    if not mounted:
        return '', ''
    blocks: list[str] = [
        '<domain_roles>',
        '<!-- Live human instructions and Bot PROFILE.md always take precedence over every mounted domain_role. -->',
    ]
    fp_items: list[dict[str, str]] = []
    for slug, pdir in mounted.items():
        plugin_md = (pdir / 'PLUGIN.md').read_text(encoding='utf-8').strip()
        rev = COMMON.sha256_bytes(plugin_md.encode('utf-8'))[:16]
        fp_items.append({'plugin': slug, 'revision': rev})
        root_escaped = pdir.as_posix().replace('&', '&amp;').replace('"', '&quot;').replace('<', '&lt;').replace('>', '&gt;')
        blocks.append(f'<domain_role plugin="{slug}@ducoro" root="{root_escaped}" revision="{rev}">')
        blocks.append(plugin_md)
        blocks.append('</domain_role>')
    blocks.append('</domain_roles>')
    return '\n'.join(blocks), COMMON.canonical_json_hash(fp_items)


def resolve_arm_plugins(case: Any, arm: str, known_plugins: dict[str, Path]) -> list[str]:
    if arm == 'vanilla':
        return []
    if arm == 'single':
        if case.target_plugin:
            return [case.target_plugin]
        return list(case.mounted_plugins[:1])
    if arm == 'multi':
        return list(case.mounted_plugins)
    raise ValueError(f'Unknown arm: {arm!r}')


def prepare_sandbox(
    trial_root: Path,
    case: Any,
    arm: str,
    known_plugins: dict[str, Path],
) -> TrialSandbox:
    """Create a fresh isolated trial workspace with fixtures and read-only plugin mounts."""
    if trial_root.exists():
        make_writable_for_cleanup(trial_root)
        shutil.rmtree(trial_root)
    workspace_dir = trial_root / 'workspace'
    mounted_dir = trial_root / 'mounted-plugins'
    workspace_dir.mkdir(parents=True, exist_ok=True)
    mounted_dir.mkdir(parents=True, exist_ok=True)

    # Reject any nested symlinks inside fixtures/ before copying
    for p in case.fixtures_dir.rglob('*'):
        if p.is_symlink():
            raise ValueError(f'Symlink forbidden in fixtures/: {p}')
    # Copy ONLY fixtures/ into workspace (never oracle/ or grading/)
    for item in sorted(case.fixtures_dir.iterdir()):
        if item.name in FORBIDDEN_STUDENT_NAMES or item.name == '__pycache__':
            raise ValueError(f'Forbidden grader/oracle file inside fixtures/: {item}')
        dest = workspace_dir / item.name
        if item.is_dir():
            shutil.copytree(item, dest, ignore=shutil.ignore_patterns('__pycache__', '.DS_Store'))
        else:
            shutil.copy2(item, dest)

    # Mount selected plugins read-only into mounted-plugins/<slug>
    selected = resolve_arm_plugins(case, arm, known_plugins)
    mounted_map: dict[str, Path] = {}
    for slug in selected:
        src = known_plugins[slug]
        for p in src.rglob('*'):
            if p.is_symlink():
                raise ValueError(f'Symlink forbidden inside mounted plugin {slug}: {p}')
        dst = mounted_dir / slug
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns('__pycache__', '.DS_Store'))
        _make_readonly_tree(dst)
        mounted_map[slug] = dst.resolve()

    # Defense-in-depth isolation check: verify zero grading/oracle artifacts exist inside student tree
    for p in workspace_dir.rglob('*'):
        if p.name in FORBIDDEN_STUDENT_NAMES:
            raise ValueError(f'Sandbox isolation breach detected: {p}')

    sys_xml, fp = render_domain_roles_xml(mounted_map)
    before = COMMON.snapshot_tree(workspace_dir)
    return TrialSandbox(
        trial_root=trial_root.resolve(),
        workspace_dir=workspace_dir.resolve(),
        mounted_plugins_dir=mounted_dir.resolve(),
        mounted_plugins=mounted_map,
        system_prompt_xml=sys_xml,
        plugins_fingerprint=fp,
        before_snapshot=before,
    )
