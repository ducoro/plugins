#!/usr/bin/env python3
"""Shared zero-dependency helpers for sales-pipeline-ops (Decimal math, hashing, JSON/JSONL, checklists)."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile

DEFAULT_CONFIG = {
    'currency': 'USD',
    'defaultTaxRatePct': '0',
    'taxInclusive': False,
    'standardDepositPct': '30',
    'maxAutoDiscountPct': '10',
    'blindReviewThreshold': '10000',
    'quarterlyQuota': '0',
    'medianStageDays': 21,
    'inactiveDays': 14,
    'staleNextStepDays': 14,
    'staleCloseDateAgeDays': 30,
    'renewalRadarDays': 45,
    'multiThreadMinAmount': '15000',
    'outboundCooldownHours': 24,
    'rateCard': {},
    'internalSecretPhrases': [],
    'counterPatterns': [],
}


def load_sibling(script_dir: Path, name: str, filename: str):
    """Import a sibling module by absolute path without mutating sys.path."""
    key = f'_sales_pipeline_ops_{name}'
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, script_dir / filename)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    return mod


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def parse_iso_date(value: str, field_name: str) -> date:
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError as err:
        raise ValueError(f'Invalid ISO date for {field_name}: {value!r} (expected YYYY-MM-DD)') from err


def parse_decimal(value: object, field_name: str) -> Decimal:
    if isinstance(value, bool) or value is None or str(value).strip() == '':
        raise ValueError(f'Missing numeric value for {field_name}')
    cleaned = re.sub(r'[,$\s€£¥]', '', str(value).strip())
    try:
        return Decimal(cleaned)
    except InvalidOperation as err:
        raise ValueError(f'Invalid Decimal for {field_name}: {value!r}') from err


def q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def fmt_dec(val: Decimal) -> str:
    return format(q2(val), 'f')


def parse_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    low = str(value).strip().lower()
    if low in ('true', '1', 'yes', 'y'):
        return True
    if low in ('false', '0', 'no', 'n', ''):
        return False
    raise ValueError(f'Invalid boolean value: {value!r}')


def normalize_text(text: str) -> str:
    cleaned = re.sub(r'\s+', ' ', str(text or '')).strip().lower()
    for src, dst in (('\u2018', "'"), ('\u2019', "'"), ('\u201c', '"'), ('\u201d', '"'), ('\u2013', '-'), ('\u2014', '-')):
        cleaned = cleaned.replace(src, dst)
    return cleaned


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json_hash(obj: object) -> str:
    return sha256_bytes(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))


def read_json(path: Path, default: dict | None = None) -> dict:
    path = path.expanduser().resolve()
    if not path.is_file():
        if default is not None:
            return json.loads(json.dumps(default))
        raise FileNotFoundError(f'Missing JSON file: {path}')
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise ValueError(f'Expected JSON object in {path}')
    return data


def read_jsonl(path: Path) -> list[dict]:
    path = path.expanduser().resolve()
    if not path.is_file():
        return []
    rows = []
    for idx, line in enumerate(path.read_text(encoding='utf-8').splitlines(), start=1):
        s = line.strip()
        if not s:
            continue
        obj = json.loads(s)
        if not isinstance(obj, dict):
            raise ValueError(f'Expected JSON object on line {idx} of {path}')
        rows.append(obj)
    return rows


def append_jsonl(path: Path, record: dict) -> None:
    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + '\n')


def atomic_write_json(path: Path, payload: dict, *, mode: int | None = None) -> None:
    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(payload, indent=2, ensure_ascii=False) + '\n'
    fd, tmp = tempfile.mkstemp(prefix=f'.{path.name}.', suffix='.tmp', dir=str(path.parent))
    tmp_path = Path(tmp)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            fh.write(rendered)
        if mode is not None:
            os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def load_config(data_dir: Path, config_path: Path | None = None) -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    target = config_path.expanduser().resolve() if config_path is not None else (data_dir / 'sales-config.json')
    if config_path is not None and not target.is_file():
        raise FileNotFoundError(f'Config file not found: {target}')
    if target.is_file():
        raw = read_json(target)
        cfg.update(raw)
    return cfg


def is_independent_review_cleared(indep: object) -> bool:
    if not isinstance(indep, dict) or indep.get('completed') is not True:
        return False
    job_id = str(indep.get('jobId') or '').strip()
    reviewer = str(indep.get('reviewerAgentId') or '').strip()
    unresolved = indep.get('unresolvedCriticalCount')
    if not job_id or not reviewer:
        return False
    if not isinstance(unresolved, int) or isinstance(unresolved, bool):
        return False
    return unresolved == 0


def validate_checklist(
    table: object, required_keys: tuple[str, ...], valid_statuses: frozenset[str],
    code: str, label: str, *, require_nonempty_note: bool = True,
) -> list[dict]:
    if not isinstance(table, dict):
        return [{'code': code, 'message': f'{label} object is required.'}]
    errs: list[dict] = []
    for key in required_keys:
        item = table.get(key)
        if not isinstance(item, dict) or item.get('status') not in valid_statuses:
            errs.append({'code': code, 'message': f'{label}.{key} must declare status in {sorted(valid_statuses)}.'})
        elif require_nonempty_note and not str(item.get('note') or '').strip():
            errs.append({'code': code, 'message': f'{label}.{key} must include a non-empty evidence note.'})
    return errs
