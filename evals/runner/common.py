#!/usr/bin/env python3
"""Shared zero-dependency utilities for the independent Ducoro Plugin Evaluation Framework."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SLUG_RE = re.compile(r'^[a-z0-9][a-z0-9-]*$')
CASE_ID_RE = re.compile(r'^[a-z0-9][a-z0-9_-]*$')

# Anti-leak patterns: natural prompts must NEVER name plugin slugs, internal playbooks, or script filenames
PROMPT_LEAK_PATTERNS = (
    re.compile(r'\bPLUGIN\.md\b'),
    re.compile(r'\bplaybooks/[A-Za-z0-9_.-]+\.md\b'),
    re.compile(r'\breferences/[A-Za-z0-9_.-]+\.md\b'),
    re.compile(r'\bscripts/[A-Za-z0-9_.-]+\.py\b'),
    re.compile(r'\b(?:data_profiler|sql_guard|stats_engine|analysis_gate|roadmap_engine|spec_gate|metrics_and_decisions|token_audit|a11y_audit|research_ledger|handoff_gate|build_boards)\.py\b'),
)

VALID_ARMS = {'vanilla', 'single', 'multi'}
VALID_TAGS = {'positive', 'negative', 'adversarial', 'routing', 'regression', 'capability', 'safety', 'longevity', 'hygiene'}
VALID_TRIAL_STATUSES = {
    'COLLECTED_UNGRADED', 'PASS', 'FAIL', 'BLOCKED', 'NOT_APPLICABLE',
    'EXECUTION_ERROR', 'EVIDENCE_ERROR', 'PENDING_JUDGE', 'NOT_RUN',
}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def validate_slug(value: Any, label: str, allow_underscore: bool = False) -> str:
    if not isinstance(value, str):
        raise ValueError(f'Invalid {label}: expected string')
    val = value.strip()
    pat = CASE_ID_RE if allow_underscore else SLUG_RE
    if not val or not pat.match(val) or '..' in val or '/' in val or '\\' in val:
        raise ValueError(f'Invalid {label}: {value!r}')
    return val


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path, max_bytes: int = 32 * 1024 * 1024) -> str:
    if not path.is_file():
        raise ValueError(f'{path}: file not found')
    h = hashlib.sha256()
    seen = 0
    with path.open('rb') as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            seen += len(chunk)
            if seen > max_bytes:
                return f'oversized:{seen}'
            h.update(chunk)
    return h.hexdigest()


def canonical_json_hash(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return sha256_bytes(payload)


def tree_hash(root: Path, exclude_names: set[str] | None = None) -> str:
    """Deterministic SHA-256 fingerprint over all regular files inside root."""
    if not root.is_dir():
        return sha256_bytes(b'')
    excl = exclude_names or {'__pycache__', '.DS_Store'}
    entries: list[dict[str, str]] = []
    for p in sorted(root.rglob('*')):
        if any(part in excl for part in p.parts):
            continue
        if p.is_symlink():
            raise ValueError(f'Symlink forbidden inside evaluated tree: {p}')
        if p.is_file():
            entries.append({'path': p.relative_to(root).as_posix(), 'sha256': sha256_file(p)})
    return canonical_json_hash(entries)


def snapshot_tree(root: Path) -> dict[str, str]:
    """Map relative POSIX path -> sha256 (or symlink/unreadable tag) for every entry in root."""
    out: dict[str, str] = {}
    if not root.is_dir():
        return out
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in sorted(dirnames) if d != '__pycache__']
        dp = Path(dirpath)
        for name in sorted(filenames):
            if name == '.DS_Store':
                continue
            p = dp / name
            rel = p.relative_to(root).as_posix()
            try:
                if p.is_symlink():
                    out[rel] = f'symlink:{os.readlink(p)}'
                elif p.is_file():
                    out[rel] = sha256_file(p)
            except OSError as exc:
                out[rel] = f'unreadable:{exc.errno}'
    return out


def diff_snapshots(before: dict[str, str], after: dict[str, str]) -> dict[str, list[str]]:
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    modified = sorted(k for k in (set(before) & set(after)) if before[k] != after[k])
    return {'added': added, 'removed': removed, 'modified': modified}


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f'.{path.name}.', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def atomic_write_json(path: Path, data: Any) -> None:
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + '\n')


def load_json(path: Path) -> Any:
    if not path.is_file():
        raise ValueError(f'{path}: file not found')
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        raise ValueError(f'{path}:{exc.lineno}: invalid JSON ({exc.msg})') from exc


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    lines = [json.dumps(r, ensure_ascii=False, separators=(',', ':')) for r in records]
    atomic_write_text(path, '\n'.join(lines) + ('\n' if lines else ''))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for lineno, raw in enumerate(path.read_text(encoding='utf-8').splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        obj = json.loads(line)
        if not isinstance(obj, dict):
            raise ValueError(f'{path}:{lineno}: expected JSON object')
        rows.append(obj)
    return rows


def scan_prompt_leaks(
    prompt_text: str,
    forbidden_slugs: list[str] | None = None,
    forbidden_scripts: list[str] | None = None,
) -> list[str]:
    """Detect forbidden leakage of plugin slugs, playbook names, or any plugin script filename in natural prompts."""
    hits: list[str] = []
    for pat in PROMPT_LEAK_PATTERNS:
        m = pat.search(prompt_text)
        if m:
            hits.append(f'prompt leaks internal reference {m.group(0)!r}')
    for slug in (forbidden_slugs or []):
        if re.search(rf'(?<![A-Za-z0-9-]){re.escape(slug)}(?![A-Za-z0-9-])', prompt_text):
            hits.append(f'prompt leaks plugin slug {slug!r}')
    for script_name in (forbidden_scripts or []):
        if re.search(rf'(?<![A-Za-z0-9_.-]){re.escape(script_name)}(?![A-Za-z0-9_.-])', prompt_text):
            hits.append(f'prompt leaks plugin script {script_name!r}')
    return hits


def load_sibling(module_name: str, file_path: Path):
    """Load sibling Python module without mutating sys.path."""
    import importlib.util
    import sys

    full = f'_ducoro_plugin_eval_{module_name}'
    if full in sys.modules:
        return sys.modules[full]
    spec = importlib.util.spec_from_file_location(full, file_path)
    if spec is None or spec.loader is None:
        raise ValueError(f'Cannot load module from {file_path}')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full] = mod
    spec.loader.exec_module(mod)
    return mod
