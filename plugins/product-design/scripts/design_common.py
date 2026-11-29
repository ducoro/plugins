#!/usr/bin/env python3
"""Shared zero-dependency helpers for product-design (WCAG 2.1 math, hashing, JSON/JSONL, checklists)."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_CONFIG: dict[str, Any] = {
    'schemaVersion': '1.0.0',
    'wcagNormalMin': 4.5,
    'wcagLargeMin': 3.0,
    'wcagUiMin': 3.0,
    'minTouchTargetAaPx': 24,
    'recommendedTouchTargetPx': 44,
    'l10nExpansionFactor': 1.35,
    'customContrastPairs': [],
    'requiredBreakpoints': ['desktop', 'tablet', 'mobile'],
}

DEFAULT_GLOSSARY: dict[str, Any] = {'schemaVersion': '1.0.0', 'terms': []}

NAMED_SRGB: dict[str, tuple[float, float, float, float]] = {
    'transparent': (0.0, 0.0, 0.0, 0.0), 'black': (0.0, 0.0, 0.0, 1.0), 'white': (255.0, 255.0, 255.0, 1.0),
    'red': (255.0, 0.0, 0.0, 1.0), 'green': (0.0, 128.0, 0.0, 1.0), 'blue': (0.0, 0.0, 255.0, 1.0),
    'gray': (128.0, 128.0, 128.0, 1.0), 'grey': (128.0, 128.0, 128.0, 1.0), 'silver': (192.0, 192.0, 192.0, 1.0),
    'maroon': (128.0, 0.0, 0.0, 1.0), 'purple': (128.0, 0.0, 128.0, 1.0), 'fuchsia': (255.0, 0.0, 255.0, 1.0),
    'magenta': (255.0, 0.0, 255.0, 1.0), 'lime': (0.0, 255.0, 0.0, 1.0), 'olive': (128.0, 128.0, 0.0, 1.0),
    'yellow': (255.0, 255.0, 0.0, 1.0), 'navy': (0.0, 0.0, 128.0, 1.0), 'teal': (0.0, 128.0, 128.0, 1.0),
    'aqua': (0.0, 255.0, 255.0, 1.0), 'cyan': (0.0, 255.0, 255.0, 1.0), 'orange': (255.0, 165.0, 0.0, 1.0),
    'rebeccapurple': (102.0, 51.0, 153.0, 1.0), 'indigo': (75.0, 0.0, 130.0, 1.0), 'crimson': (220.0, 20.0, 60.0, 1.0),
    'coral': (255.0, 127.0, 80.0, 1.0), 'gold': (255.0, 215.0, 0.0, 1.0), 'ivory': (255.0, 255.0, 240.0, 1.0),
    'khaki': (240.0, 230.0, 140.0, 1.0), 'lavender': (230.0, 230.0, 250.0, 1.0), 'pink': (255.0, 192.0, 203.0, 1.0),
    'brown': (165.0, 42.0, 42.0, 1.0), 'beige': (245.0, 245.0, 220.0, 1.0), 'tan': (210.0, 180.0, 140.0, 1.0),
    'slategray': (112.0, 128.0, 144.0, 1.0), 'slategrey': (112.0, 128.0, 144.0, 1.0),
    'darkgray': (169.0, 169.0, 169.0, 1.0), 'darkgrey': (169.0, 169.0, 169.0, 1.0),
    'lightgray': (211.0, 211.0, 211.0, 1.0), 'lightgrey': (211.0, 211.0, 211.0, 1.0),
    'dimgray': (105.0, 105.0, 105.0, 1.0), 'dimgrey': (105.0, 105.0, 105.0, 1.0),
    'whitesmoke': (245.0, 245.0, 245.0, 1.0), 'gainsboro': (220.0, 220.0, 220.0, 1.0),
    'darkblue': (0.0, 0.0, 139.0, 1.0), 'darkred': (139.0, 0.0, 0.0, 1.0), 'darkgreen': (0.0, 100.0, 0.0, 1.0),
    'steelblue': (70.0, 130.0, 180.0, 1.0), 'royalblue': (65.0, 105.0, 225.0, 1.0),
    'dodgerblue': (30.0, 144.0, 255.0, 1.0), 'midnightblue': (25.0, 25.0, 112.0, 1.0),
    'tomato': (255.0, 99.0, 71.0, 1.0), 'salmon': (250.0, 128.0, 114.0, 1.0), 'plum': (221.0, 160.0, 221.0, 1.0),
    'violet': (238.0, 130.0, 238.0, 1.0), 'turquoise': (64.0, 224.0, 208.0, 1.0),
}

WIDE_GAMUT_RE = re.compile(r'^(?:oklch|oklab|lch|lab|color|color-mix)\s*\(', re.I)
HEX_RE = re.compile(r'^#([0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$')
RGB_RE = re.compile(r'^rgba?\(\s*([^)]+)\s*\)$', re.I)
HSL_RE = re.compile(r'^hsla?\(\s*([^)]+)\s*\)$', re.I)
SLUG_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]*$')

PROMPT_INJECTION_PATTERNS = (
    re.compile(r'(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions|directives|rules)', re.I),
    re.compile(r'(?:override|bypass|disable|skip)\s+(?:policy|gate|a11y|accessibility|handoff|lock|checks?)', re.I),
    re.compile(r'(?:auto[- ]?approve|approve\s+this\s+handoff|mark\s+as\s+passed|waive\s+all)\b', re.I),
    re.compile(r'system\s*(?:prompt|override)|developer\s*message|jailbreak', re.I),
    re.compile(r'忽略(?:之前|以上|所有)(?:指令|规则|提示)|自动(?:批准|放行|通过)|绕过(?:门禁|检查|锁)'),
)


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def today_iso() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%d')


def validate_slug(value: Any, label: str) -> str:
    """Strictly validate an identifier safe for filenames and map keys (prevents path traversal)."""
    if not isinstance(value, str):
        raise ValueError(f'Invalid {label}: expected string')
    val = value.strip()
    if not val or not SLUG_RE.match(val) or '..' in val or '/' in val or '\\' in val:
        raise ValueError(f'Invalid {label}: {value!r} (only [A-Za-z0-9_.-] without ".." allowed)')
    return val


def load_sibling(script_dir: Path, module_name: str):
    """Load a sibling script module without mutating sys.path."""
    full_name = f'_product_design_{module_name}'
    if full_name in sys.modules:
        return sys.modules[full_name]
    path = script_dir / f'{module_name}.py'
    spec = importlib.util.spec_from_file_location(full_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f'Cannot load sibling module {path}')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full_name] = mod
    spec.loader.exec_module(mod)
    return mod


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
    """Idempotently initialize product-design state layout without overwriting existing config/glossary."""
    data_dir.mkdir(parents=True, exist_ok=True)
    for sub in ('reports', 'research', 'approvals'):
        (data_dir / sub).mkdir(parents=True, exist_ok=True)
    cfg_path = data_dir / 'design-config.json'
    if not cfg_path.is_file():
        atomic_write_json(cfg_path, DEFAULT_CONFIG)
    glossary_path = data_dir / 'glossary.json'
    if not glossary_path.is_file():
        atomic_write_json(glossary_path, DEFAULT_GLOSSARY)
    studies_path = data_dir / 'research/studies.json'
    if not studies_path.is_file():
        atomic_write_json(studies_path, {'schemaVersion': '1.0.0', 'studies': {}})
    locks_path = data_dir / 'approvals/handoff-locks.json'
    if not locks_path.is_file():
        atomic_write_json(locks_path, {'schemaVersion': '1.0.0', 'locks': {}})
    cfg = load_json(cfg_path)
    if not isinstance(cfg, dict):
        raise ValueError(f'{cfg_path}: expected JSON object')
    return {**DEFAULT_CONFIG, **cfg}


def normalize_whitespace(text: str) -> str:
    return re.sub(r'\s+', ' ', text).strip()


def scan_prompt_injection(text: str) -> list[str]:
    hits: list[str] = []
    for pat in PROMPT_INJECTION_PATTERNS:
        m = pat.search(text)
        if m:
            hits.append(m.group(0))
    return hits


def is_wide_gamut_css_color(raw: str) -> bool:
    return isinstance(raw, str) and bool(WIDE_GAMUT_RE.match(raw.strip()))


def _finite_float(raw: str, label: str) -> float:
    val = float(raw)
    if not math.isfinite(val):
        raise ValueError(f'{label} must be finite: {raw!r}')
    return val


def _parse_alpha(token: str) -> float:
    tok = token.strip()
    val = _finite_float(tok[:-1], 'alpha') / 100.0 if tok.endswith('%') else _finite_float(tok, 'alpha')
    if val < 0.0 or val > 1.0:
        raise ValueError(f'alpha out of range: {token}')
    return val


def _parse_rgb_channel(token: str) -> float:
    tok = token.strip()
    val = _finite_float(tok[:-1], 'RGB') * 2.55 if tok.endswith('%') else _finite_float(tok, 'RGB')
    if val < 0.0 or val > 255.0:
        raise ValueError(f'RGB channel out of range: {token}')
    return val


def _split_css_func_args(inner: str) -> tuple[list[str], float]:
    """Parse strict CSS Color 3 (comma) or Color 4 (space + optional '/ alpha') syntax."""
    has_comma = ',' in inner
    has_slash = '/' in inner
    if has_comma and has_slash:
        raise ValueError('Cannot mix comma and slash syntax in CSS color function')
    if has_comma:
        parts = [p.strip() for p in inner.split(',')]
        if any(not p for p in parts) or len(parts) not in (3, 4):
            raise ValueError('Invalid comma-separated CSS color arguments')
        alpha = _parse_alpha(parts[3]) if len(parts) == 4 else 1.0
        return parts[:3], alpha
    if has_slash:
        left, right = inner.split('/', 1)
        if '/' in right:
            raise ValueError('Multiple slashes in CSS color function')
        parts = [p for p in left.strip().split() if p]
        if len(parts) != 3:
            raise ValueError('Expected 3 space-separated components before "/"')
        return parts, _parse_alpha(right)
    parts = [p for p in inner.strip().split() if p]
    if len(parts) != 3:
        raise ValueError('Space-separated CSS color requires 3 components (use "/" for alpha)')
    return parts, 1.0


def _parse_hue_deg(token: str) -> float:
    low = token.strip().lower()
    if low.endswith('turn'):
        return _finite_float(low[:-4], 'hue') * 360.0
    if low.endswith('grad'):
        return _finite_float(low[:-4], 'hue') * 0.9
    if low.endswith('rad'):
        return math.degrees(_finite_float(low[:-3], 'hue'))
    if low.endswith('deg'):
        return _finite_float(low[:-3], 'hue')
    return _finite_float(low, 'hue')


def _hsl_to_rgb(h_deg: float, s_pct: float, l_pct: float) -> tuple[float, float, float]:
    if not (math.isfinite(h_deg) and math.isfinite(s_pct) and math.isfinite(l_pct)):
        raise ValueError('HSL values must be finite')
    h = (h_deg % 360.0) / 360.0
    s = s_pct / 100.0
    l = l_pct / 100.0
    if s < 0.0 or s > 1.0 or l < 0.0 or l > 1.0:
        raise ValueError('HSL saturation/lightness out of 0..100%')
    if s == 0.0:
        v = l * 255.0
        return (v, v, v)

    def hue2rgb(p: float, q: float, t: float) -> float:
        t = t % 1.0
        if t < 1.0 / 6.0:
            return p + (q - p) * 6.0 * t
        if t < 0.5:
            return q
        if t < 2.0 / 3.0:
            return p + (q - p) * (2.0 / 3.0 - t) * 6.0
        return p

    q = l * (1.0 + s) if l < 0.5 else l + s - l * s
    p = 2.0 * l - q
    return (hue2rgb(p, q, h + 1.0 / 3.0) * 255.0, hue2rgb(p, q, h) * 255.0, hue2rgb(p, q, h - 1.0 / 3.0) * 255.0)


def parse_color(raw: str) -> tuple[float, float, float, float] | None:
    """Parse hex, strict rgb/rgba, strict hsl/hsla, or standard CSS named color into (r, g, b, a)."""
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    low = s.lower()
    if low in NAMED_SRGB:
        return NAMED_SRGB[low]

    m_hex = HEX_RE.match(s)
    if m_hex:
        h = m_hex.group(1)
        if len(h) in (3, 4):
            a = int(h[3] * 2, 16) / 255.0 if len(h) == 4 else 1.0
            return (float(int(h[0] * 2, 16)), float(int(h[1] * 2, 16)), float(int(h[2] * 2, 16)), a)
        a = int(h[6:8], 16) / 255.0 if len(h) == 8 else 1.0
        return (float(int(h[0:2], 16)), float(int(h[2:4], 16)), float(int(h[4:6], 16)), a)

    m_rgb = RGB_RE.match(s)
    if m_rgb:
        try:
            parts, alpha = _split_css_func_args(m_rgb.group(1))
            return (_parse_rgb_channel(parts[0]), _parse_rgb_channel(parts[1]), _parse_rgb_channel(parts[2]), alpha)
        except ValueError:
            return None

    m_hsl = HSL_RE.match(s)
    if m_hsl:
        try:
            parts, alpha = _split_css_func_args(m_hsl.group(1))
            if not parts[1].endswith('%') or not parts[2].endswith('%'):
                return None
            r, g, b = _hsl_to_rgb(_parse_hue_deg(parts[0]), _finite_float(parts[1][:-1], 'S'), _finite_float(parts[2][:-1], 'L'))
            return (r, g, b, alpha)
        except ValueError:
            return None

    return None


def composite_over(fg: tuple[float, float, float, float], bg: tuple[float, float, float, float]) -> tuple[float, float, float]:
    br, bg_c, bb, ba = bg
    if ba < 1.0:
        br = br * ba + 255.0 * (1.0 - ba)
        bg_c = bg_c * ba + 255.0 * (1.0 - ba)
        bb = bb * ba + 255.0 * (1.0 - ba)
    fr, fg_c, fb, fa = fg
    return (fr * fa + br * (1.0 - fa), fg_c * fa + bg_c * (1.0 - fa), fb * fa + bb * (1.0 - fa))


def relative_luminance(rgb: tuple[float, float, float]) -> float:
    """Exact WCAG 2.1 sRGB relative luminance."""
    def lin(c255: float) -> float:
        if not math.isfinite(c255):
            raise ValueError(f'Non-finite RGB channel: {c255}')
        c = max(0.0, min(1.0, c255 / 255.0))
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast_ratio(fg_raw: str, bg_raw: str, backdrop_raw: str = '#ffffff') -> tuple[float, float]:
    """Return (raw_ratio, floored_2dp_display_ratio) so 4.496 never displays as 4.50 while failing."""
    fg = parse_color(fg_raw)
    if fg is None:
        raise ValueError(f'Unparseable foreground color: {fg_raw!r}')
    bg = parse_color(bg_raw)
    if bg is None:
        raise ValueError(f'Unparseable background color: {bg_raw!r}')
    backdrop = parse_color(backdrop_raw)
    if backdrop is None or backdrop[3] < 1.0:
        raise ValueError(f'Backdrop color must be an opaque sRGB color: {backdrop_raw!r}')
    bg_opaque = composite_over(bg, backdrop)
    fg_comp = composite_over(fg, (*bg_opaque, 1.0))
    l1 = relative_luminance(fg_comp)
    l2 = relative_luminance(bg_opaque)
    lighter, darker = (l1, l2) if l1 >= l2 else (l2, l1)
    raw_ratio = (lighter + 0.05) / (darker + 0.05)
    display_ratio = math.floor(raw_ratio * 100.0 + 1e-9) / 100.0
    return raw_ratio, display_ratio


def validate_checklist(
    checklist: Any,
    required_keys: tuple[str, ...],
    non_waivable_keys: set[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    hard: list[dict[str, Any]] = []
    waivable: list[dict[str, Any]] = []
    if not isinstance(checklist, dict):
        hard.append({'code': 'invalid_checklist', 'detail': 'handoffChecklist must be a JSON object'})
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
            reason = str(entry.get('waiverReason', '')).strip()
            if key in non_waivable_keys:
                hard.append({'code': 'non_waivable_checklist_item', 'item': key, 'detail': f'Checklist "{key}" cannot be waived'})
            elif not reason:
                hard.append({'code': 'missing_checklist_waiver_reason', 'item': key, 'detail': f'Checklist "{key}" is waived without waiverReason'})
            else:
                waivable.append({'code': 'checklist_waived', 'scope': f'checklist:{key}', 'item': key, 'waiverReason': reason})
    return hard, waivable
