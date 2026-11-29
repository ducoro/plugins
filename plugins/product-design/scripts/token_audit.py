#!/usr/bin/env python3
"""Deterministic W3C DTCG + CSS design-token auditor, contrast checker, and snapshot differ."""
from __future__ import annotations

import argparse
import json
import re
import sys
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

CSS_COMMENT_RE = re.compile(r'/\*.*?\*/', re.S)
CSS_VAR_DECL_RE = re.compile(r'(--[A-Za-z0-9_-]+)\s*:\s*([^;{}]+?)\s*(?:;|$)')
DTCG_REF_RE = re.compile(r'\{([A-Za-z0-9_.-]+)\}')
DARK_SEL_RE = re.compile(r'(?:^|[\s,+>~])(?:\.dark(?=$|[\s.:#\[,+>~])|\[data-theme\s*=\s*["\']?dark["\']?\])', re.I)
LIGHT_SEL_RE = re.compile(r'(?:^|[\s,+>~])(?::root|html|\.light(?=$|[\s.:#\[,+>~])|\[data-theme\s*=\s*["\']?light["\']?\])', re.I)
RAW_COLOR_PROP_RE = re.compile(
    r'(?:(?::|=)\s*["\']?\s*(#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b)|'
    r'\b(rgba?\(\s*[^)]+\)|hsla?\(\s*[^)]+\)))',
    re.I,
)
SKIP_DIRS = {'.git', 'node_modules', 'dist', 'build', '.next', '__pycache__'}
SOURCE_EXTS = {'.css', '.html', '.htm', '.jsx', '.tsx'}

DEFAULT_SEMANTIC_PAIRS = (
    ('foreground/background', '--foreground', '--background', 'normal'),
    ('card', '--card-foreground', '--card', 'normal'),
    ('popover', '--popover-foreground', '--popover', 'normal'),
    ('primary', '--primary-foreground', '--primary', 'normal'),
    ('secondary', '--secondary-foreground', '--secondary', 'normal'),
    ('muted', '--muted-foreground', '--muted', 'normal'),
    ('accent', '--accent-foreground', '--accent', 'normal'),
    ('destructive', '--destructive-foreground', '--destructive', 'normal'),
)


def _strip_css_comments_keep_lines(text: str) -> str:
    return CSS_COMMENT_RE.sub(lambda m: '\n' * m.group(0).count('\n'), text)


def _iter_css_blocks(css_text: str) -> list[tuple[str, str]]:
    """Parse theme-level CSS blocks, skipping semicolon at-rules (@charset/@import/@layer ...;)."""
    cleaned = _strip_css_comments_keep_lines(css_text)
    blocks: list[tuple[str, str]] = []

    def parse_scope(start: int, end: int, inherited_dark: bool) -> None:
        pos = start
        while pos < end:
            while pos < end and cleaned[pos].isspace():
                pos += 1
            if pos >= end:
                break
            brace = cleaned.find('{', pos, end)
            semi = cleaned.find(';', pos, end)
            # Semicolon at-rule before next '{' (e.g. @charset, @import, @layer foo, bar;)
            if semi != -1 and (brace == -1 or semi < brace):
                if cleaned[pos:semi].lstrip().startswith('@'):
                    pos = semi + 1
                    continue
            if brace == -1:
                break
            selector = cleaned[pos:brace].strip()
            depth = 1
            j = brace + 1
            while j < end and depth > 0:
                if cleaned[j] == '{':
                    depth += 1
                elif cleaned[j] == '}':
                    depth -= 1
                j += 1
            body = cleaned[brace + 1 : j - 1]
            sel_low = selector.lower()
            if sel_low.startswith('@'):
                is_dark_media = 'prefers-color-scheme' in sel_low and 'dark' in sel_low
                parse_scope(brace + 1, j - 1, inherited_dark or is_dark_media)
            else:
                is_dark = inherited_dark or bool(DARK_SEL_RE.search(sel_low))
                is_light = (not is_dark) and bool(LIGHT_SEL_RE.search(sel_low))
                if is_dark:
                    blocks.append(('dark', body))
                elif is_light:
                    blocks.append(('light', body))
            pos = j

    parse_scope(0, len(cleaned), False)
    return blocks


def parse_css_tokens(path: Path) -> tuple[dict[str, dict[str, str]], dict[str, str]]:
    modes: dict[str, dict[str, str]] = {'light': {}, 'dark': {}}
    aliases: dict[str, str] = {}
    text = path.read_text(encoding='utf-8')
    for mode, body in _iter_css_blocks(text):
        for decl in body.split(';'):
            m = CSS_VAR_DECL_RE.match(decl.strip())
            if m:
                name, val = m.group(1), m.group(2).strip()
                modes[mode][name] = val
                aliases[name] = name
    return modes, aliases


def _walk_dtcg(node: Any, prefix: list[str], out: dict[str, str], aliases: dict[str, str], dark_out: dict[str, str]) -> None:
    if not isinstance(node, dict):
        return
    if '$value' in node or 'value' in node:
        raw_val = node.get('$value', node.get('value'))
        val_str = ''
        if isinstance(raw_val, (str, int, float)) and not isinstance(raw_val, bool):
            val_str = str(raw_val).strip()
        elif isinstance(raw_val, dict) and isinstance(raw_val.get('hex'), str):
            val_str = raw_val['hex'].strip()
        if val_str:
            dot_name = '.'.join(prefix)
            css_name = '--' + '-'.join(prefix).replace('.', '-')
            out[css_name] = val_str
            aliases[dot_name] = css_name
            aliases[css_name] = css_name
            ext = node.get('$extensions', {})
            if isinstance(ext, dict):
                mode_map = ext.get('mode') or ext.get('modes')
                if isinstance(mode_map, dict) and isinstance(mode_map.get('dark'), (str, int, float)):
                    dark_out[css_name] = str(mode_map['dark']).strip()
        return
    for key, child in node.items():
        if key.startswith('$'):
            continue
        _walk_dtcg(child, [*prefix, key], out, aliases, dark_out)


def parse_dtcg_tokens(path: Path) -> tuple[dict[str, dict[str, str]], dict[str, str]]:
    data = COMMON.load_json(path)
    if not isinstance(data, dict):
        raise ValueError(f'{path}: expected JSON object')
    modes: dict[str, dict[str, str]] = {'light': {}, 'dark': {}}
    aliases: dict[str, str] = {}
    if isinstance(data.get('light'), dict) and isinstance(data.get('dark'), dict):
        _walk_dtcg(data['light'], [], modes['light'], aliases, modes['dark'])
        _walk_dtcg(data['dark'], [], modes['dark'], aliases, {})
    else:
        _walk_dtcg(data, [], modes['light'], aliases, modes['dark'])
    return modes, aliases


def _split_top_level_comma(expr: str) -> tuple[str, str | None]:
    depth = 0
    for idx, ch in enumerate(expr):
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        elif ch == ',' and depth == 0:
            return expr[:idx].strip(), expr[idx + 1 :].strip()
    return expr.strip(), None


def _replace_var_calls(text: str, resolver) -> str:
    """Balanced-parenthesis var(--ref, fallback) expander supporting nested var() and rgba()."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        idx = text.find('var(', i)
        if idx == -1:
            out.append(text[i:])
            break
        out.append(text[i:idx])
        depth = 1
        j = idx + 4
        while j < n and depth > 0:
            if text[j] == '(':
                depth += 1
            elif text[j] == ')':
                depth -= 1
            j += 1
        if depth != 0:
            out.append(text[idx:])
            break
        inner = text[idx + 4 : j - 1]
        ref_name, fallback = _split_top_level_comma(inner)
        out.append(resolver(ref_name, fallback, text[idx:j]))
        i = j
    return ''.join(out)


def _resolve_mode_tokens(
    mode: str,
    raw_map: dict[str, str],
    fallback_map: dict[str, str],
    aliases: dict[str, str],
) -> tuple[dict[str, str], list[dict[str, Any]], list[dict[str, Any]]]:
    """Resolve nested var(--x, fallback) and DTCG {a.b} chains using 3-color DFS."""
    combined = {**fallback_map, **raw_map}
    resolved: dict[str, str] = {}
    circular: list[dict[str, Any]] = []
    undefined: list[dict[str, Any]] = []
    seen_cycles: set[tuple[str, ...]] = set()
    seen_undef: set[tuple[str, str]] = set()
    visiting: list[str] = []

    def resolve_expr(owner: str, expr: str) -> str:
        def repl_dtcg(match: re.Match[str]) -> str:
            dot_ref = match.group(1)
            target = aliases.get(dot_ref) or ('--' + dot_ref.replace('.', '-'))
            if target not in combined:
                if (owner, dot_ref) not in seen_undef:
                    seen_undef.add((owner, dot_ref))
                    undefined.append({'mode': mode, 'token': owner, 'missingRef': dot_ref})
                return match.group(0)
            return resolve_key(target)

        def repl_var(ref_name: str, fallback: str | None, raw_call: str) -> str:
            if fallback is not None:
                # Always inspect nested var() inside fallback for missing refs too
                _ = resolve_expr(owner, fallback)
            if ref_name not in combined:
                if (owner, ref_name) not in seen_undef:
                    seen_undef.add((owner, ref_name))
                    undefined.append({'mode': mode, 'token': owner, 'missingRef': ref_name})
                return raw_call
            return resolve_key(ref_name)

        cur = expr
        for _ in range(8):
            before_cycles = len(seen_cycles)
            nxt = DTCG_REF_RE.sub(repl_dtcg, cur)
            nxt = _replace_var_calls(nxt, repl_var)
            if nxt == cur or len(seen_cycles) > before_cycles:
                break
            cur = nxt
        return cur

    def resolve_key(key: str) -> str:
        if key in resolved:
            return resolved[key]
        if key in visiting:
            cycle = visiting[visiting.index(key) :] + [key]
            cycle_key = tuple(sorted(set(cycle)))
            if cycle_key not in seen_cycles:
                seen_cycles.add(cycle_key)
                circular.append({'mode': mode, 'cycle': cycle})
            return combined[key]
        visiting.append(key)
        val = resolve_expr(key, combined[key])
        visiting.pop()
        resolved[key] = val
        return val

    for tok in sorted(raw_map):
        resolve_key(tok)
    return resolved, circular, undefined


def scan_hardcoded_colors(source_dirs: list[Path], excluded_files: set[Path]) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for root in source_dirs:
        if not root.exists():
            raise ValueError(f'{root}: source-dir not found')
        files = [root] if root.is_file() else sorted(root.rglob('*'))
        for path in files:
            if not path.is_file() or path.suffix.lower() not in SOURCE_EXTS:
                continue
            if any(part in SKIP_DIRS for part in path.parts) or path.resolve() in excluded_files:
                continue
            raw_text = path.read_text(encoding='utf-8', errors='replace')
            cleaned = _strip_css_comments_keep_lines(raw_text) if path.suffix.lower() == '.css' else raw_text
            for lineno, line in enumerate(cleaned.splitlines(), start=1):
                stripped = line.strip()
                if stripped.startswith('//') or 'data:image/' in line:
                    continue
                # Strip CSS custom property declarations on this line before scanning property values
                scan_line = CSS_VAR_DECL_RE.sub('', line)
                if 'href=' in scan_line.lower():
                    scan_line = re.sub(r'href\s*=\s*["\']#[^"\']*["\']', '', scan_line, flags=re.I)
                for match in RAW_COLOR_PROP_RE.finditer(scan_line):
                    val = match.group(1) or match.group(2)
                    if val:
                        hits.append({'file': str(path), 'line': lineno, 'value': val})
    return hits


def _diff_snapshots(prev: dict[str, Any], cur_tokens: dict[str, dict[str, str]]) -> dict[str, Any]:
    prev_modes = prev.get('resolvedTokens', {}) if isinstance(prev, dict) else {}
    added: list[str] = []
    removed: list[str] = []
    changed: list[dict[str, Any]] = []
    breaking: list[dict[str, Any]] = []
    for mode in ('light', 'dark'):
        pm = prev_modes.get(mode, {}) if isinstance(prev_modes, dict) and isinstance(prev_modes.get(mode), dict) else {}
        cm = cur_tokens.get(mode, {})
        for k in sorted(set(cm.keys()) - set(pm.keys())):
            added.append(f'{mode}:{k}')
        for k in sorted(set(pm.keys()) - set(cm.keys())):
            removed.append(f'{mode}:{k}')
            breaking.append({'mode': mode, 'token': k, 'reason': 'removed_or_renamed'})
        for k in sorted(set(pm.keys()) & set(cm.keys())):
            if pm[k] != cm[k]:
                changed.append({'mode': mode, 'token': k, 'before': pm[k], 'after': cm[k]})
    return {'addedTokens': added, 'removedTokens': removed, 'changedTokens': changed, 'breakingTokenChanges': breaking}


def run_audit(
    data_dir: Path,
    token_files: list[Path],
    source_dirs: list[Path] | None = None,
    prev_snapshot_path: Path | None = None,
) -> dict[str, Any]:
    cfg = COMMON.ensure_data_dir(data_dir)
    if not token_files:
        raise ValueError('At least one --tokens file is required')

    raw_modes: dict[str, dict[str, str]] = {'light': {}, 'dark': {}}
    aliases: dict[str, str] = {}
    source_hashes: dict[str, str] = {}
    for path in token_files:
        if not path.is_file():
            raise ValueError(f'{path}: token file not found')
        source_hashes[str(path)] = COMMON.sha256_file(path)
        modes, file_aliases = parse_dtcg_tokens(path) if path.suffix.lower() == '.json' else parse_css_tokens(path)
        raw_modes['light'].update(modes['light'])
        raw_modes['dark'].update(modes['dark'])
        aliases.update(file_aliases)

    light_res, circ_l, undef_l = _resolve_mode_tokens('light', raw_modes['light'], {}, aliases)
    dark_res, circ_d, undef_d = _resolve_mode_tokens('dark', raw_modes['dark'], raw_modes['light'], aliases)
    circular, undefined = circ_l + circ_d, undef_l + undef_d
    resolved_modes = {'light': light_res, 'dark': dark_res}

    missing_dark: list[str] = []
    missing_light: list[str] = []
    if raw_modes['light'] and raw_modes['dark']:
        for k, v in light_res.items():
            if (COMMON.parse_color(v) is not None or COMMON.is_wide_gamut_css_color(v)) and k not in raw_modes['dark']:
                missing_dark.append(k)
        for k, v in dark_res.items():
            if (COMMON.parse_color(v) is not None or COMMON.is_wide_gamut_css_color(v)) and k not in raw_modes['light']:
                missing_light.append(k)

    non_srgb = [
        {'mode': mode, 'token': k, 'value': v}
        for mode, tmap in resolved_modes.items()
        for k, v in sorted(tmap.items())
        if COMMON.is_wide_gamut_css_color(v)
    ]

    pairs = list(DEFAULT_SEMANTIC_PAIRS)
    for custom in cfg.get('customContrastPairs', []):
        if isinstance(custom, dict) and custom.get('fg') and custom.get('bg'):
            lvl = str(custom.get('level', 'normal')).strip().lower()
            if lvl not in {'normal', 'large', 'ui'}:
                raise ValueError(f'customContrastPairs invalid level {lvl!r} (expected normal|large|ui)')
            pairs.append((str(custom.get('name', f"{custom['fg']}/{custom['bg']}")), str(custom['fg']), str(custom['bg']), lvl))

    # Effective mode maps preserve CSS inheritance (:root -> .dark) so partial dark overrides are still contrast-checked!
    effective_modes = {'light': light_res, 'dark': ({**light_res, **dark_res} if dark_res else {})}
    contrast_checks: list[dict[str, Any]] = []
    contrast_failures: list[dict[str, Any]] = []
    for mode in ('light', 'dark'):
        tmap = effective_modes[mode]
        if not tmap:
            continue
        backdrop = tmap.get('--background') if (tmap.get('--background') and COMMON.parse_color(tmap['--background'])) else ('#09090b' if mode == 'dark' else '#ffffff')
        if COMMON.parse_color(backdrop) is None or COMMON.parse_color(backdrop)[3] < 1.0:
            backdrop = '#09090b' if mode == 'dark' else '#ffffff'
        for label, fg_tok, bg_tok, level in pairs:
            fg_key, bg_key = aliases.get(fg_tok, fg_tok), aliases.get(bg_tok, bg_tok)
            if fg_key not in tmap or bg_key not in tmap:
                continue
            fg_val, bg_val = tmap[fg_key], tmap[bg_key]
            if COMMON.is_wide_gamut_css_color(fg_val) or COMMON.is_wide_gamut_css_color(bg_val):
                continue
            if COMMON.parse_color(fg_val) is None or COMMON.parse_color(bg_val) is None:
                continue
            raw_ratio, disp_ratio = COMMON.contrast_ratio(fg_val, bg_val, backdrop_raw=backdrop)
            min_req = float(cfg['wcagNormalMin']) if level == 'normal' else float(cfg['wcagLargeMin'] if level == 'large' else cfg['wcagUiMin'])
            passed_pair = raw_ratio >= min_req
            rec = {
                'mode': mode, 'pair': label, 'fgToken': fg_key, 'bgToken': bg_key,
                'fgValue': fg_val, 'bgValue': bg_val, 'ratio': disp_ratio,
                'rawRatio': round(raw_ratio, 6), 'required': min_req, 'passed': passed_pair,
            }
            contrast_checks.append(rec)
            if not passed_pair:
                contrast_failures.append(rec)

    hardcoded = scan_hardcoded_colors(source_dirs or [], {p.resolve() for p in token_files})
    diff_summary: dict[str, Any] = {'addedTokens': [], 'removedTokens': [], 'changedTokens': [], 'breakingTokenChanges': []}
    no_material_change = False
    if prev_snapshot_path is not None:
        prev = COMMON.load_json(prev_snapshot_path)
        diff_summary = _diff_snapshots(prev, resolved_modes)
        prev_sum = prev.get('summary', {}) if isinstance(prev, dict) else {}
        no_material_change = (
            not diff_summary['addedTokens'] and not diff_summary['removedTokens'] and not diff_summary['changedTokens']
            and not circular and not undefined and not contrast_failures
            and len(hardcoded) == int(prev_sum.get('hardcodedColorCount', len(hardcoded)))
            and len(missing_dark) == int(prev_sum.get('missingDarkPairCount', len(missing_dark)))
            and len(missing_light) == int(prev_sum.get('missingLightPairCount', len(missing_light)))
        )

    hard_blockers: list[dict[str, Any]] = (
        [{'code': 'circular_reference', **c} for c in circular]
        + [{'code': 'undefined_token_ref', **u} for u in undefined]
        + [{'code': 'semantic_contrast_failure', **cf} for cf in contrast_failures]
    )
    breaking = diff_summary['breakingTokenChanges']
    passed = len(hard_blockers) == 0 and len(breaking) == 0
    return {
        'schemaVersion': '1.0.0', 'generatedAt': COMMON.now_iso(), 'asOf': COMMON.today_iso(),
        'passed': passed, 'noMaterialChange': no_material_change,
        'tokenFiles': [str(p) for p in token_files], 'sourceHashes': source_hashes,
        'summary': {
            'lightTokenCount': len(light_res), 'darkTokenCount': len(dark_res),
            'totalUniqueTokens': len(set(light_res.keys()) | set(dark_res.keys())),
            'circularReferenceCount': len(circular), 'undefinedRefCount': len(undefined),
            'semanticContrastFailures': len(contrast_failures), 'missingDarkPairCount': len(missing_dark),
            'missingLightPairCount': len(missing_light), 'hardcodedColorCount': len(hardcoded),
            'breakingTokenChangeCount': len(breaking), 'nonSrgbTokenCount': len(non_srgb),
        },
        'allTokens': sorted(set(light_res.keys()) | set(dark_res.keys()) | set(aliases.keys())),
        'resolvedTokens': resolved_modes, 'hardBlockers': hard_blockers,
        'circularReferences': circular, 'undefinedRefs': undefined,
        'contrastChecks': contrast_checks, 'semanticContrastFailures': contrast_failures,
        'missingDarkPairs': sorted(missing_dark), 'missingLightPairs': sorted(missing_light),
        'nonSrgbTokens': non_srgb, 'hardcodedColors': hardcoded, 'diff': diff_summary,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Audit W3C DTCG and CSS design tokens for product-design.')
    sub = parser.add_subparsers(dest='cmd', required=True)
    p_init = sub.add_parser('init', help='Initialize product-design data directory.')
    p_init.add_argument('data_dir', help='Path to product-design data directory')
    p_audit = sub.add_parser('audit', help='Audit token files, dark/light pairs, contrast, and hardcoded colors.')
    p_audit.add_argument('data_dir')
    p_audit.add_argument('--tokens', action='append', required=True)
    p_audit.add_argument('--source-dir', action='append', default=[])
    p_audit.add_argument('--prev-snapshot')
    p_audit.add_argument('--out')
    args = parser.parse_args(argv)
    try:
        data_dir = Path(args.data_dir)
        if args.cmd == 'init':
            cfg = COMMON.ensure_data_dir(data_dir)
            print(json.dumps({'initialized': True, 'dataDir': str(data_dir), 'schemaVersion': cfg['schemaVersion']}))
            return 0
        report = run_audit(data_dir, [Path(p) for p in args.tokens], [Path(p) for p in args.source_dir], Path(args.prev_snapshot) if args.prev_snapshot else None)
        out_path = Path(args.out) if args.out else (data_dir / 'reports/token-audit.json')
        COMMON.atomic_write_json(out_path, report)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report['passed'] else 2
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
