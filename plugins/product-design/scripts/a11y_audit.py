#!/usr/bin/env python3
"""Deterministic WCAG 2.1 AA contrast math & static HTML/JSX/CSS accessibility auditor."""
from __future__ import annotations

import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_common():
    import importlib.util
    full_name = '_product_design_design_common'
    if full_name in sys.modules:
        return sys.modules[full_name]
    spec = importlib.util.spec_from_file_location(full_name, SCRIPT_DIR / 'design_common.py')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full_name] = mod
    spec.loader.exec_module(mod)
    return mod


COMMON = _load_common()

SKIP_DIRS = {'.git', 'node_modules', 'dist', 'build', '.next', '__pycache__'}
MARKUP_EXTS = {'.html', '.htm', '.jsx', '.tsx'}
CSS_EXTS = {'.css'}
INTERACTIVE_ROLES = {'button', 'link', 'menuitem', 'tab', 'checkbox', 'switch', 'option', 'radio'}
EXEMPT_INPUT_TYPES = {'hidden', 'submit', 'button', 'reset', 'image'}
INLINE_SIZE_RE = re.compile(r'\b(width|height|min-width|min-height)\s*:\s*([0-9]+(?:\.[0-9]+)?)px\b', re.I)
CSS_COMMENT_RE = re.compile(r'/\*.*?\*/', re.S)
OUTLINE_NONE_RE = re.compile(r'\boutline\s*:\s*(?:none|0)(?:\s*!important)?(?=\s*;|\s*$)', re.I | re.M)
INTERACTIVE_CSS_SEL_RE = re.compile(r'(?:^|[\s,+>~])(button|a|input)(?=$|[\s.:#\[,+>~])', re.I)
BROAD_FOCUS_SEL_RE = re.compile(r'(?:^|,)\s*(?:\*|:focus-visible|button:focus-visible|a:focus-visible|input:focus-visible)\s*(?:,|$)', re.I)
JSX_COMMENT_RE = re.compile(r'\{\s*/\*.*?\*/\s*\}', re.S)
JSX_STYLE_KV_RE = re.compile(r'\b(width|height|minWidth|minHeight)\s*:\s*(?:["\']?([0-9]+(?:\.[0-9]+)?)(?:px)?["\']?)')


def _has_visible_focus_decl(body: str) -> bool:
    """Check CSS declaration block for a non-none/non-zero outline, box-shadow, or border."""
    for decl in body.split(';'):
        if ':' not in decl:
            continue
        prop, val = decl.split(':', 1)
        p = prop.strip().lower()
        v = re.sub(r'\s*!important\s*$', '', val.strip(), flags=re.I).strip().lower()
        if not v or v in {'none', '0', '0px', 'transparent', 'unset', 'initial'}:
            continue
        if p in {'outline', 'box-shadow', 'border', 'border-color', 'border-width', 'outline-color', 'outline-style'}:
            return True
    return False

MANUAL_CHECKS_REQUIRED = [
    {'id': 'wcag_2_1_1_keyboard', 'criterion': '2.1.1', 'check': 'Complete keyboard-only Tab/Shift+Tab/Enter/Space/Esc flow on live UI'},
    {'id': 'wcag_2_1_2_focus_trap', 'criterion': '2.1.2', 'check': 'Verify modals/dialogs trap focus while open and restore focus to trigger on close'},
    {'id': 'wcag_4_1_2_name_role', 'criterion': '4.1.2', 'check': 'Test VoiceOver/NVDA announcements including dynamic aria-live updates'},
    {'id': 'wcag_1_4_10_reflow', 'criterion': '1.4.10', 'check': 'Verify 200% browser zoom and 320px viewport reflow without horizontal scroll or clipped controls'},
    {'id': 'wcag_1_4_1_color_only', 'criterion': '1.4.1', 'check': 'Confirm errors, statuses, and links never rely on color alone'},
    {'id': 'wcag_2_3_3_reduced_motion', 'criterion': '2.3.3', 'check': 'Confirm prefers-reduced-motion disables non-essential animation'},
]


def _preprocess_jsx(text: str) -> str:
    """Brace-balanced JSX sanitizer preserving exact line numbers for HTMLParser."""
    # 1. Strip JSX comments {/* ... */} while preserving line breaks
    text = JSX_COMMENT_RE.sub(lambda m: '\n' * m.group(0).count('\n'), text)
    # 2. Replace JSX attribute expressions attr={...} using brace balancing (handles => and nested {})
    out: list[str] = []
    i = 0
    n = len(text)
    attr_re = re.compile(r'\b([A-Za-z_:][A-Za-z0-9_.:-]*)\s*=\s*\{')
    while i < n:
        m = attr_re.search(text, i)
        if not m:
            out.append(text[i:])
            break
        out.append(text[i : m.start()])
        attr_name = m.group(1)
        j = m.end()
        depth = 1
        in_str: str | None = None
        while j < n and depth > 0:
            ch = text[j]
            if in_str:
                if ch == '\\' and j + 1 < n:
                    j += 2
                    continue
                if ch == in_str:
                    in_str = None
            else:
                if ch in ('"', "'", '`'):
                    in_str = ch
                elif ch == '{':
                    depth += 1
                elif ch == '}':
                    depth -= 1
            j += 1
        expr = text[m.end() : j - 1]
        newlines = '\n' * text[m.start() : j].count('\n')
        low = attr_name.lower()
        stripped = expr.strip()
        if low == 'onclick':
            out.append(f'onclick="jsx"{newlines}')
        elif low == 'tabindex':
            clean_ti = stripped.strip('"\'')
            out.append(f'tabindex="{clean_ti}"{newlines}')
        elif low == 'alt':
            if stripped in {'""', "''", '``'}:
                out.append(f'alt=""{newlines}')
            else:
                out.append(f'alt="jsx-expr"{newlines}')
        elif low == 'style':
            css_parts = []
            for k, v in JSX_STYLE_KV_RE.findall(expr):
                css_prop = re.sub(r'([A-Z])', r'-\1', k).lower()
                css_parts.append(f'{css_prop}:{v}px')
            out.append(f'style="{";".join(css_parts)}"{newlines}')
        else:
            out.append(f'{attr_name}="jsx"{newlines}')
        i = j
    return ''.join(out)


def audit_css_text(file_label: str, css_text: str, min_aa_px: int = 24, rec_px: int = 44, line_offset: int = 0) -> list[dict[str, Any]]:
    """Rule-scoped CSS audit: strips comments, catches focus outline removal and explicit small interactive targets."""
    cleaned = CSS_COMMENT_RE.sub(lambda m: '\n' * m.group(0).count('\n'), css_text)
    findings: list[dict[str, Any]] = []
    rules: list[tuple[str, str, int]] = []
    pos = 0
    n = len(cleaned)
    while pos < n:
        brace = cleaned.find('{', pos)
        if brace == -1:
            break
        sel = cleaned[pos:brace].strip()
        depth = 1
        j = brace + 1
        while j < n and depth > 0:
            if cleaned[j] == '{':
                depth += 1
            elif cleaned[j] == '}':
                depth -= 1
            j += 1
        body = cleaned[brace + 1 : j - 1]
        rule_line = cleaned[:brace].count('\n') + 1 + line_offset
        if sel.lower().startswith('@'):
            # Inspect nested rules inside @media
            inner_findings = audit_css_text(file_label, body, min_aa_px=min_aa_px, rec_px=rec_px, line_offset=rule_line - 1)
            findings.extend(inner_findings)
        else:
            rules.append((sel, body, rule_line))
        pos = j

    broad_focus_visible_ok = any(
        ':focus-visible' in sel.lower() and BROAD_FOCUS_SEL_RE.search(sel) and _has_visible_focus_decl(body)
        for sel, body, _ in rules
    )

    for sel, body, rline in rules:
        sel_low = sel.lower()
        if OUTLINE_NONE_RE.search(body):
            has_inline_replacement = _has_visible_focus_decl(body)
            if ':not(:focus-visible)' in sel_low:
                if not broad_focus_visible_ok and not has_inline_replacement:
                    findings.append({'severity': 'P1', 'code': 'focus_outline_removed', 'criterion': '2.4.7', 'file': file_label, 'line': rline,
                                     'detail': f'"{sel}" removes mouse focus outline without a :focus-visible replacement'})
            elif ':focus-visible' in sel_low:
                if not has_inline_replacement:
                    findings.append({'severity': 'P1', 'code': 'focus_outline_removed', 'criterion': '2.4.7', 'file': file_label, 'line': rline,
                                     'detail': f'"{sel}" removes focus outline without a visible focus-visible indicator'})
            elif ':focus' in sel_low:
                if not has_inline_replacement and not broad_focus_visible_ok:
                    findings.append({'severity': 'P1', 'code': 'focus_outline_removed', 'criterion': '2.4.7', 'file': file_label, 'line': rline,
                                     'detail': f'"{sel}" strips :focus outline without a visible :focus-visible replacement'})
            elif not broad_focus_visible_ok and not has_inline_replacement:
                findings.append({'severity': 'P1', 'code': 'focus_outline_removed', 'criterion': '2.4.7', 'file': file_label, 'line': rline,
                                 'detail': f'"{sel}" sets outline: none/0 without a broad :focus-visible replacement indicator'})

        if INTERACTIVE_CSS_SEL_RE.search(sel_low):
            for prop, num_s in INLINE_SIZE_RE.findall(body):
                px = float(num_s)
                if px < min_aa_px:
                    findings.append({'severity': 'P1', 'code': 'small_touch_target', 'criterion': '2.5.8', 'file': file_label, 'line': rline,
                                     'detail': f'CSS rule "{sel}" {prop}:{px:g}px is below {min_aa_px}px AA target floor'})
                elif px < rec_px:
                    findings.append({'severity': 'P2', 'code': 'touch_target_below_44px', 'criterion': '2.5.5', 'file': file_label, 'line': rline,
                                     'detail': f'CSS rule "{sel}" {prop}:{px:g}px is below {rec_px}px touch baseline'})
    return findings


class _MarkupAuditor(HTMLParser):
    def __init__(self, file_label: str, min_aa_px: int, rec_px: int):
        super().__init__(convert_charrefs=True)
        self.file_label = file_label
        self.min_aa_px = min_aa_px
        self.rec_px = rec_px
        self.findings: list[dict[str, Any]] = []
        self.label_for_ids: set[str] = set()
        self.pending_controls: list[dict[str, Any]] = []
        self.in_label = 0
        self.in_style = False
        self.style_chunks: list[tuple[int, str]] = []
        self.interactive_stack: list[dict[str, Any]] = []
        self.last_heading_level = 0
        self.seen_html = False
        self.html_has_lang = False
        self.html_line = 1

    def _add(self, severity: str, code: str, criterion: str, line: int, detail: str) -> None:
        self.findings.append({'severity': severity, 'code': code, 'criterion': criterion, 'file': self.file_label, 'line': line, 'detail': detail})

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        line = self.getpos()[0]
        attr_map = {k.lower(): ('' if v is None else v) for k, v in attrs}
        attr_keys = set(attr_map.keys())

        if t == 'html':
            self.seen_html = True
            self.html_line = line
            if attr_map.get('lang', '').strip():
                self.html_has_lang = True
        if t == 'style':
            self.in_style = True
        if t == 'label':
            self.in_label += 1
            for_id = (attr_map.get('for') or attr_map.get('htmlfor') or '').strip()
            if for_id:
                self.label_for_ids.add(for_id)

        if t == 'img':
            if 'alt' not in attr_keys:
                self._add('P0', 'missing_alt', '1.1.1', line, '<img> is missing an alt attribute (use alt="" only if decorative)')
            elif attr_map.get('alt', '').strip() and self.interactive_stack:
                self.interactive_stack[-1]['has_name'] = True

        if t == 'input' and attr_map.get('type', '').strip().lower() == 'image' and not attr_map.get('alt', '').strip():
            self._add('P0', 'missing_alt', '1.1.1', line, '<input type="image"> must provide a non-empty alt attribute')

        if t in ('input', 'select', 'textarea'):
            input_type = attr_map.get('type', 'text').strip().lower()
            if not (t == 'input' and input_type in EXEMPT_INPUT_TYPES):
                has_aria = bool(attr_map.get('aria-label', '').strip() or attr_map.get('aria-labelledby', '').strip() or attr_map.get('title', '').strip())
                if not has_aria and self.in_label == 0:
                    self.pending_controls.append({'tag': t, 'id': attr_map.get('id', '').strip(), 'line': line})

        is_non_semantic_click = (t in ('div', 'span', 'li', 'img') or (t == 'a' and 'href' not in attr_keys)) and 'onclick' in attr_keys
        if is_non_semantic_click:
            role = attr_map.get('role', '').strip().lower()
            tabindex = attr_map.get('tabindex', '').strip()
            if role not in INTERACTIVE_ROLES or tabindex != '0':
                self._add('P0', 'non_semantic_clickable', '2.1.1', line, f'<{t}> with click handler lacks interactive role and keyboard tabindex="0"')

        if 'tabindex' in attr_keys:
            raw_ti = attr_map.get('tabindex', '').strip()
            if raw_ti.lstrip('-').isdigit() and int(raw_ti) > 0:
                self._add('P1', 'positive_tabindex', '2.4.3', line, f'tabindex="{raw_ti}" disrupts logical keyboard focus order')

        if len(t) == 2 and t[0] == 'h' and t[1] in '123456':
            lvl = int(t[1])
            if self.last_heading_level > 0 and lvl > self.last_heading_level + 1:
                self._add('P1', 'heading_level_skip', '1.3.1', line, f'Heading jumped from <h{self.last_heading_level}> to <h{lvl}>')
            self.last_heading_level = lvl

        if t == 'button' or (t == 'a' and 'href' in attr_keys):
            has_name = bool(attr_map.get('aria-label', '').strip() or attr_map.get('aria-labelledby', '').strip() or attr_map.get('title', '').strip())
            self.interactive_stack.append({'tag': t, 'line': line, 'has_name': has_name})

        if t in ('button', 'a', 'input') and attr_map.get('style', ''):
            for prop, num_s in INLINE_SIZE_RE.findall(attr_map['style']):
                px = float(num_s)
                if px < self.min_aa_px:
                    self._add('P1', 'small_touch_target', '2.5.8', line, f'<{t}> {prop}:{px:g}px is below {self.min_aa_px}px AA target floor')
                elif px < self.rec_px:
                    self._add('P2', 'touch_target_below_44px', '2.5.5', line, f'<{t}> {prop}:{px:g}px is below {self.rec_px}px touch baseline')

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == 'label' and self.in_label > 0:
            self.in_label -= 1
        elif t == 'style':
            self.in_style = False
        elif t in ('button', 'a') and self.interactive_stack:
            for idx in range(len(self.interactive_stack) - 1, -1, -1):
                if self.interactive_stack[idx]['tag'] == t:
                    item = self.interactive_stack.pop(idx)
                    if not item['has_name']:
                        self._add('P0', 'empty_interactive_name', '4.1.2', item['line'], f'<{t}> has no accessible text, aria-label, title, or child img alt')
                    break

    def handle_data(self, data: str) -> None:
        if self.in_style:
            self.style_chunks.append((self.getpos()[0], data))
            return
        if data.strip() and self.interactive_stack:
            self.interactive_stack[-1]['has_name'] = True

    def finalize(self) -> list[dict[str, Any]]:
        if self.seen_html and not self.html_has_lang:
            self._add('P1', 'missing_lang', '3.1.1', self.html_line, '<html> document is missing a valid lang attribute')
        for ctrl in self.pending_controls:
            if not ctrl['id'] or ctrl['id'] not in self.label_for_ids:
                self._add('P0', 'missing_form_label', '3.3.2', ctrl['line'], f'<{ctrl["tag"]}> has no associated <label>, aria-label, or aria-labelledby')
        for start_line, css_text in self.style_chunks:
            self.findings.extend(audit_css_text(self.file_label, css_text, min_aa_px=self.min_aa_px, rec_px=self.rec_px, line_offset=start_line - 1))
        return self.findings


def audit_contrast_pairs(pairs: list[dict[str, Any]], cfg: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    results: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    for idx, item in enumerate(pairs, start=1):
        if not isinstance(item, dict):
            raise ValueError(f'pairs[{idx - 1}]: expected JSON object')
        name = str(item.get('name') or f'pair-{idx}')
        fg, bg = str(item.get('fg', '')).strip(), str(item.get('bg', '')).strip()
        backdrop = str(item.get('backdrop', '#ffffff')).strip() or '#ffffff'
        level = str(item.get('level', '')).strip().lower()
        if not level:
            raw_fs = item.get('fontSizePx', 16)
            if not isinstance(raw_fs, (int, float)) or isinstance(raw_fs, bool):
                raise ValueError(f'pairs[{idx - 1}] ({name}): fontSizePx must be a number')
            level = 'large' if (float(raw_fs) >= 24.0 or (float(raw_fs) >= 18.66 and bool(item.get('bold', False)))) else 'normal'
        if level not in {'normal', 'large', 'ui'}:
            raise ValueError(f'pairs[{idx - 1}] ({name}): invalid level {level!r}')
        min_req = float(cfg['wcagNormalMin']) if level == 'normal' else float(cfg['wcagLargeMin'] if level == 'large' else cfg['wcagUiMin'])
        try:
            raw_ratio, disp_ratio = COMMON.contrast_ratio(fg, bg, backdrop_raw=backdrop)
        except ValueError as exc:
            findings.append({'severity': 'P0', 'code': 'invalid_color', 'criterion': '1.4.3', 'file': 'contrast-pairs', 'line': idx, 'detail': f'{name}: {exc}'})
            results.append({'name': name, 'fg': fg, 'bg': bg, 'level': level, 'required': min_req, 'ratio': None, 'passed': False})
            continue
        ok = raw_ratio >= min_req
        results.append({'name': name, 'fg': fg, 'bg': bg, 'level': level, 'required': min_req, 'ratio': disp_ratio, 'rawRatio': round(raw_ratio, 6), 'passed': ok})
        if not ok:
            findings.append({
                'severity': 'P0' if level == 'normal' else 'P1', 'code': 'contrast_below_wcag_aa',
                'criterion': '1.4.3' if level != 'ui' else '1.4.11', 'file': 'contrast-pairs', 'line': idx,
                'detail': f'{name} ({fg} on {bg}) ratio {disp_ratio}:1 is below {min_req}:1 ({level})',
            })
    return results, findings


def run_audit(data_dir: Path, targets: list[Path] | None = None, pairs_json: Path | None = None) -> dict[str, Any]:
    cfg = COMMON.ensure_data_dir(data_dir)
    if not targets and pairs_json is None:
        raise ValueError('Provide at least one --target or --pairs-json input')

    findings: list[dict[str, Any]] = []
    scanned_files: list[str] = []
    contrast_results: list[dict[str, Any]] = []
    if pairs_json is not None:
        raw_pairs = COMMON.load_json(pairs_json)
        pair_list = raw_pairs.get('pairs') if isinstance(raw_pairs, dict) else raw_pairs
        if not isinstance(pair_list, list):
            raise ValueError(f'{pairs_json}: expected a list of contrast pairs or {{"pairs": [...]}}')
        contrast_results, c_findings = audit_contrast_pairs(pair_list, cfg)
        findings.extend(c_findings)

    min_aa_px, rec_px = int(cfg['minTouchTargetAaPx']), int(cfg['recommendedTouchTargetPx'])
    for target in targets or []:
        if not target.exists():
            raise ValueError(f'{target}: target path does not exist')
        files = [target] if target.is_file() else sorted(target.rglob('*'))
        for path in files:
            if not path.is_file() or any(part in SKIP_DIRS for part in path.parts):
                continue
            ext = path.suffix.lower()
            if ext in MARKUP_EXTS:
                scanned_files.append(str(path))
                raw_text = path.read_text(encoding='utf-8', errors='replace')
                if ext in {'.jsx', '.tsx'}:
                    raw_text = _preprocess_jsx(raw_text)
                parser = _MarkupAuditor(str(path), min_aa_px, rec_px)
                parser.feed(raw_text)
                parser.close()
                findings.extend(parser.finalize())
            elif ext in CSS_EXTS:
                scanned_files.append(str(path))
                findings.extend(audit_css_text(str(path), path.read_text(encoding='utf-8', errors='replace'), min_aa_px=min_aa_px, rec_px=rec_px))

    p0 = [f for f in findings if f['severity'] == 'P0']
    p1 = [f for f in findings if f['severity'] == 'P1']
    p2 = [f for f in findings if f['severity'] == 'P2']
    return {
        'schemaVersion': '1.0.0', 'generatedAt': COMMON.now_iso(), 'asOf': COMMON.today_iso(),
        'standard': 'WCAG 2.1 AA', 'passed': len(p0) == 0 and len(p1) == 0,
        'automatedCoverageDisclaimer': (
            'Automated math and markup checks catch objective baseline defects (~30% of real barriers). '
            'Full WCAG 2.1 AA conformance still requires completing all manualChecksRequired items on live UI.'
        ),
        'scannedFiles': scanned_files,
        'summary': {
            'filesScanned': len(scanned_files), 'contrastPairsChecked': len(contrast_results),
            'contrastFailures': sum(1 for c in contrast_results if not c['passed']),
            'p0Count': len(p0), 'p1Count': len(p1), 'p2Count': len(p2),
            'totalFindings': len(findings), 'manualChecksRemaining': len(MANUAL_CHECKS_REQUIRED),
        },
        'contrastResults': contrast_results, 'findings': findings, 'manualChecksRequired': MANUAL_CHECKS_REQUIRED,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='WCAG 2.1 AA contrast and static markup auditor for product-design.')
    sub = parser.add_subparsers(dest='cmd', required=True)
    p_audit = sub.add_parser('audit', help='Run deterministic WCAG 2.1 AA checks.')
    p_audit.add_argument('data_dir')
    p_audit.add_argument('--target', action='append', default=[])
    p_audit.add_argument('--pairs-json')
    p_audit.add_argument('--out')
    args = parser.parse_args(argv)
    try:
        data_dir = Path(args.data_dir)
        report = run_audit(data_dir, [Path(p) for p in args.target], Path(args.pairs_json) if args.pairs_json else None)
        out_path = Path(args.out) if args.out else (data_dir / 'reports/a11y-audit.json')
        COMMON.atomic_write_json(out_path, report)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report['passed'] else 2
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
