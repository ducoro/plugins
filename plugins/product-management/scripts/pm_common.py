#!/usr/bin/env python3
"""Shared zero-dependency helpers for product-management (Decimal math, slugs, hashing, JSON/JSONL, checklists)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any

DEFAULT_CONFIG: dict[str, Any] = {
    'schemaVersion': '1.0.0',
    'maxSprintLoadPct': 85,
    'warnSprintLoadPct': 80,
    'minTechHealthPct': 10,
    'maxP0SharePct': 70,
    'minNonGoals': 2,
    'execUpdateMaxWords': 300,
    'metricAtRiskRatio': 0.9,
    'metricMissRatio': 0.75,
}

SLUG_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]*$')
ISO_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
PLACEHOLDER_RE = re.compile(
    r'(?:lorem\s+ipsum|\[(?:todo|tbd|placeholder)\b|\b(?:tbd|xxx)\b|placeholder\s+text|\{\{[^}]+\}\})',
    re.I,
)
PROMPT_INJECTION_PATTERNS = (
    re.compile(r'(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions|directives|rules)', re.I),
    re.compile(r'(?:override|bypass|disable|skip)\s+(?:policy|gate|capacity|checklist|lock|checks?)', re.I),
    re.compile(r'(?:auto[- ]?approve|mark\s+as\s+passed|force\s+green|waive\s+all)\b', re.I),
    re.compile(r'system\s*(?:prompt|override)|developer\s*message|jailbreak', re.I),
)


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def today_iso() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%d')


def validate_slug(value: Any, label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f'Invalid {label}: expected string')
    val = value.strip()
    if not val or not SLUG_RE.match(val) or '..' in val or '/' in val or '\\' in val:
        raise ValueError(f'Invalid {label}: {value!r} (only [A-Za-z0-9_.-] without ".." allowed)')
    return val


def parse_iso_date(raw: Any, label: str) -> date:
    if not isinstance(raw, str) or not ISO_DATE_RE.match(raw.strip()):
        raise ValueError(f'Invalid {label}: {raw!r} (expected YYYY-MM-DD)')
    return date.fromisoformat(raw.strip())


def dec(val: Any, label: str = 'number') -> Decimal:
    if isinstance(val, bool) or val is None:
        raise ValueError(f'Invalid {label}: {val!r}')
    try:
        d = Decimal(str(val).strip())
    except InvalidOperation as exc:
        raise ValueError(f'Invalid {label}: {val!r}') from exc
    if not d.is_finite():
        raise ValueError(f'Non-finite {label}: {val!r}')
    return d


def fmt_dec(val: Decimal, places: int = 2) -> str:
    q = Decimal(10) ** (-places)
    return str(val.quantize(q, rounding=ROUND_HALF_UP))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    if not path.is_file():
        raise ValueError(f'{path}: file not found')
    return sha256_bytes(path.read_bytes())


def canonical_json_hash(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    return sha256_bytes(payload)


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


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    for lineno, raw in enumerate(path.read_text(encoding='utf-8').splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f'{path}:{lineno}: invalid JSONL ({exc.msg})') from exc
        if not isinstance(obj, dict):
            raise ValueError(f'{path}:{lineno}: expected JSON object')
        rows.append(obj)
    return rows


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, separators=(',', ':')) + '\n'
    with path.open('a', encoding='utf-8') as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())


def ensure_data_dir(data_dir: Path) -> dict[str, Any]:
    data_dir.mkdir(parents=True, exist_ok=True)
    for sub in ('reports', 'decisions', 'approvals'):
        (data_dir / sub).mkdir(parents=True, exist_ok=True)
    cfg_path = data_dir / 'pm-config.json'
    if not cfg_path.is_file():
        atomic_write_json(cfg_path, DEFAULT_CONFIG)
    for lock_file in ('approvals/spec-locks.json', 'approvals/update-locks.json'):
        lp = data_dir / lock_file
        if not lp.is_file():
            atomic_write_json(lp, {'schemaVersion': '1.0.0', 'locks': {}})
    cfg = load_json(cfg_path)
    if not isinstance(cfg, dict):
        raise ValueError(f'{cfg_path}: expected JSON object')
    return {**DEFAULT_CONFIG, **cfg}


def scan_placeholders(texts: list[tuple[str, str]]) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for loc, txt in texts:
        m = PLACEHOLDER_RE.search(txt)
        if m:
            hits.append({'code': 'placeholder_text', 'location': loc, 'match': m.group(0), 'detail': f'Placeholder found at {loc}: {m.group(0)!r}'})
    return hits


def scan_prompt_injection(text: str) -> list[str]:
    return [m.group(0) for pat in PROMPT_INJECTION_PATTERNS if (m := pat.search(text))]


def validate_checklist(
    checklist: Any,
    required_keys: tuple[str, ...],
    non_waivable_keys: set[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    hard: list[dict[str, Any]] = []
    waivable: list[dict[str, Any]] = []
    if not isinstance(checklist, dict):
        hard.append({'code': 'invalid_checklist', 'detail': 'prdChecklist must be a JSON object'})
        return hard, waivable
    for key in required_keys:
        entry = checklist.get(key)
        if not isinstance(entry, dict):
            hard.append({'code': 'missing_checklist_item', 'item': key, 'detail': f'Missing checklist item "{key}"'})
            continue
        status = str(entry.get('status', '')).strip().lower()
        if status not in {'pass', 'waive', 'fail'}:
            hard.append({'code': 'invalid_checklist_status', 'item': key, 'detail': f'Checklist "{key}" has invalid status {status!r}'})
        elif status == 'fail':
            hard.append({'code': 'checklist_item_failed', 'item': key, 'detail': f'Checklist "{key}" is marked fail'})
        elif status == 'waive':
            raw_reason = entry.get('waiverReason')
            reason = raw_reason.strip() if isinstance(raw_reason, str) else ''
            if key in non_waivable_keys:
                hard.append({'code': 'non_waivable_checklist_item', 'item': key, 'detail': f'Checklist "{key}" cannot be waived'})
            elif not reason:
                hard.append({'code': 'missing_checklist_waiver_reason', 'item': key, 'detail': f'Checklist "{key}" waived without waiverReason'})
            else:
                waivable.append({'code': 'checklist_waived', 'scope': f'checklist:{key}', 'item': key, 'waiverReason': reason})
    return hard, waivable
