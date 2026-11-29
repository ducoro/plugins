#!/usr/bin/env python3
"""UX copy, terminology glossary, linked-audit structural verification, and Design-Parity QA checks."""
from __future__ import annotations

import math
import re
from typing import Any

REQUIRED_STATES = ('default', 'hover', 'focus', 'active', 'disabled', 'loading', 'error', 'empty')
REQUIRED_PARITY_SURFACES = ('typography', 'spacing_layout', 'colors_tokens', 'imagery_assets', 'copy_states')
REQUIRED_CHECKLIST = (
    'states_documented', 'no_ghost_tokens', 'a11y_no_p0', 'no_placeholder_copy', 'parity_qa_passed',
    'responsive_breakpoints', 'edge_cases_covered', 'copy_and_glossary_aligned',
    'motion_and_reduced_motion', 'research_traceability',
)
NON_WAIVABLE_CHECKLIST = {'states_documented', 'no_ghost_tokens', 'a11y_no_p0', 'no_placeholder_copy', 'parity_qa_passed'}

PLACEHOLDER_RE = re.compile(
    r'(?:lorem\s+ipsum|\[(?:todo|tbd|placeholder)\b|\b(?:tbd|xxx)\b|placeholder\s+text|\{\{[^}]+\}\})', re.I
)
VAGUE_CONFIRM_TITLE_RE = re.compile(r'^\s*are\s+you\s+sure\??\s*$', re.I)
VAGUE_CONFIRM_LABELS = {'ok', 'okay', 'cancel', 'yes', 'no', 'confirm', 'submit'}
VAGUE_CTA_LABELS = {'submit', 'click here', 'ok', 'okay', 'go'}
RAW_ERROR_RE = re.compile(
    r'^\s*(?:error\s*\d+(?:\s*[:\-]\s*(?:server|internal|unknown)\s*error)?|err_[a-z0-9_]+|'
    r'something\s+went\s+wrong|unknown\s+error|request\s+failed|failed)[.!]?\s*$',
    re.I,
)


def iter_all_spec_texts(spec: dict[str, Any]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if isinstance(spec.get('title'), str) and spec['title'].strip():
        out.append(('title', spec['title'].strip()))
    for entry in spec.get('copyEntries', []):
        if not isinstance(entry, dict):
            continue
        cid = str(entry.get('id', 'copy'))
        for field in ('text', 'title', 'body', 'confirmLabel', 'cancelLabel'):
            val = entry.get(field)
            if isinstance(val, str) and val.strip():
                out.append((f'{cid}.{field}', val.strip()))
    for section in ('states', 'notApplicableStates'):
        mapping = spec.get(section)
        if isinstance(mapping, dict):
            for k, v in mapping.items():
                if isinstance(v, str) and v.strip():
                    out.append((f'{section}.{k}', v.strip()))
    pqa = spec.get('parityQa')
    if isinstance(pqa, dict):
        for field in ('viewport', 'sourceCapture', 'implCapture'):
            val = pqa.get(field)
            if isinstance(val, str) and val.strip():
                out.append((f'parityQa.{field}', val.strip()))
        for idx, f in enumerate(pqa.get('findings', []) if isinstance(pqa.get('findings'), list) else [], start=1):
            if isinstance(f, dict) and isinstance(f.get('summary'), str) and f['summary'].strip():
                out.append((f'parityQa.findings[{idx}].summary', f['summary'].strip()))
    return out


def audit_copy_and_glossary(
    spec: dict[str, Any],
    terms: list[dict[str, Any]],
    l10n_factor: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    hard: list[dict[str, Any]] = []
    waivable: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    all_texts = iter_all_spec_texts(spec)
    for loc, text in all_texts:
        m = PLACEHOLDER_RE.search(text)
        if m:
            hard.append({'code': 'placeholder_copy', 'location': loc, 'match': m.group(0), 'detail': f'Placeholder copy found at {loc}: {m.group(0)!r}'})

    # Also enforce non-actionable raw error check on states.error
    states = spec.get('states')
    if isinstance(states, dict) and isinstance(states.get('error'), str) and RAW_ERROR_RE.match(states['error'].strip()):
        waivable.append({
            'code': 'non_actionable_error_copy', 'scope': 'copy:states.error', 'location': 'states.error',
            'detail': f'states.error ({states["error"].strip()!r}) lacks explanation or recovery action',
        })

    entries = spec.get('copyEntries', [])
    if not isinstance(entries, list):
        hard.append({'code': 'invalid_copy_entries', 'detail': 'copyEntries must be a list'})
        entries = []

    for idx, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            hard.append({'code': 'invalid_copy_entry', 'detail': f'copyEntries[{idx - 1}] must be an object'})
            continue
        cid = str(entry.get('id', f'copy-{idx}'))
        kind = str(entry.get('kind', '')).strip().lower()
        text = str(entry.get('text', '')).strip()

        if kind in {'confirm_dialog', 'confirmdialog'} and bool(entry.get('destructive', False)):
            title, body = str(entry.get('title', '')).strip(), str(entry.get('body', '')).strip()
            c_lbl, x_lbl = str(entry.get('confirmLabel', '')).strip(), str(entry.get('cancelLabel', '')).strip()
            if not title or VAGUE_CONFIRM_TITLE_RE.match(title) or not body:
                hard.append({'code': 'vague_destructive_confirm', 'location': cid,
                             'detail': f'Destructive confirm dialog "{cid}" needs a specific title and consequence body'})
            if c_lbl.lower() in VAGUE_CONFIRM_LABELS or x_lbl.lower() in VAGUE_CONFIRM_LABELS or not c_lbl or not x_lbl:
                hard.append({'code': 'vague_destructive_confirm_buttons', 'location': cid,
                             'detail': f'Destructive confirm dialog "{cid}" must use action-specific button labels (not OK/Cancel/Yes/No)'})

        if kind in {'error', 'errormessage'} and (not text or RAW_ERROR_RE.match(text)):
            waivable.append({'code': 'non_actionable_error_copy', 'scope': f'copy:{cid}', 'location': cid,
                             'detail': f'Error copy "{cid}" lacks clear explanation or recovery action'})

        if kind == 'cta' and text.lower() in VAGUE_CTA_LABELS:
            waivable.append({'code': 'vague_cta_label', 'scope': f'copy:{cid}', 'location': cid,
                             'detail': f'CTA "{cid}" uses generic label {text!r}'})

        max_chars = entry.get('maxChars')
        if isinstance(max_chars, int) and not isinstance(max_chars, bool) and max_chars > 0 and text:
            expanded = math.ceil(len(text) * l10n_factor)
            if expanded > max_chars:
                warnings.append({
                    'code': 'l10n_expansion_warning', 'location': cid, 'baseChars': len(text),
                    'expandedChars': expanded, 'maxChars': max_chars,
                    'detail': f'Copy "{cid}" ({len(text)} chars) expands to ~{expanded} chars at {l10n_factor}x l10n > maxChars {max_chars}',
                })

    for term in terms:
        if not isinstance(term, dict):
            continue
        canonical = str(term.get('canonical', '')).strip()
        for syn in term.get('forbiddenSynonyms', []):
            syn_s = str(syn).strip()
            if not syn_s:
                continue
            pat = re.compile(rf'(?<![A-Za-z0-9_]){re.escape(syn_s)}(?![A-Za-z0-9_])', re.I)
            for loc, text in all_texts:
                if pat.search(text):
                    waivable.append({
                        'code': 'terminology_drift', 'scope': f'glossary:{canonical}', 'location': loc,
                        'found': syn_s, 'canonical': canonical,
                        'detail': f'Found forbidden synonym {syn_s!r} at {loc}; use canonical term {canonical!r}',
                    })
    return hard, waivable, warnings


def audit_parity_qa(spec: dict[str, Any]) -> list[dict[str, Any]]:
    hard: list[dict[str, Any]] = []
    phase = str(spec.get('phase', 'pre_handoff')).strip().lower()
    if phase not in {'pre_handoff', 'post_implementation_qa'}:
        hard.append({'code': 'invalid_phase', 'detail': f'spec.phase must be pre_handoff or post_implementation_qa (got {phase!r})'})
        return hard

    pqa = spec.get('parityQa')
    if phase == 'post_implementation_qa' and not isinstance(pqa, dict):
        hard.append({'code': 'missing_parity_evidence', 'detail': 'post_implementation_qa requires a parityQa evidence object'})
        return hard
    if not isinstance(pqa, dict):
        return hard

    for req_field in ('viewport', 'sourceCapture', 'implCapture'):
        if not str(pqa.get(req_field, '')).strip():
            hard.append({'code': 'missing_parity_evidence', 'field': req_field, 'detail': f'parityQa.{req_field} is required'})

    src_c, imp_c = str(pqa.get('sourceCapture', '')).strip(), str(pqa.get('implCapture', '')).strip()
    if src_c and imp_c and src_c == imp_c:
        hard.append({'code': 'duplicate_parity_captures', 'detail': 'parityQa.sourceCapture and implCapture must reference distinct artifacts'})

    surfaces_raw = pqa.get('surfacesChecked')
    if not isinstance(surfaces_raw, list):
        hard.append({'code': 'incomplete_parity_surfaces', 'missingSurfaces': list(REQUIRED_PARITY_SURFACES), 'detail': 'parityQa.surfacesChecked must be a list of all 5 required surfaces'})
    else:
        checked = {str(s).strip() for s in surfaces_raw if isinstance(s, str)}
        missing_surfaces = [s for s in REQUIRED_PARITY_SURFACES if s not in checked]
        if missing_surfaces:
            hard.append({'code': 'incomplete_parity_surfaces', 'missingSurfaces': missing_surfaces,
                         'detail': f'parityQa must evaluate all 5 required surfaces; missing {missing_surfaces}'})

    findings = pqa.get('findings')
    if not isinstance(findings, list):
        hard.append({'code': 'invalid_parity_findings', 'detail': 'parityQa.findings must be a list'})
    else:
        for idx, finding in enumerate(findings, start=1):
            if not isinstance(finding, dict):
                hard.append({'code': 'invalid_parity_findings', 'detail': f'parityQa.findings[{idx - 1}] must be an object'})
                continue
            sev = str(finding.get('severity', '')).strip().upper()
            st = str(finding.get('status', 'open')).strip().lower()
            if sev in {'P0', 'P1', 'P2'} and st != 'fixed':
                hard.append({'code': 'open_parity_defect', 'severity': sev, 'findingId': finding.get('id', f'PARITY-{idx}'),
                             'detail': f'Open {sev} design-parity finding blocks sign-off: {finding.get("summary", "")}'})

    status = str(pqa.get('status', '')).strip().lower()
    if status != 'passed':
        hard.append({'code': 'parity_qa_not_passed', 'status': status, 'detail': f'parityQa.status must be "passed" (got {status!r})'})
    return hard


def validate_linked_audits(token_audit: Any, a11y_audit: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fail-closed validation that linked token-audit.json and a11y-audit.json are genuine, complete reports."""
    hard: list[dict[str, Any]] = []
    waivable: list[dict[str, Any]] = []

    if not isinstance(token_audit, dict) or token_audit.get('schemaVersion') != '1.0.0' or not isinstance(token_audit.get('passed'), bool) or not isinstance(token_audit.get('allTokens'), list) or not isinstance(token_audit.get('hardBlockers'), list):
        hard.append({'code': 'invalid_token_audit_report', 'detail': 'token-audit.json is missing required schema fields; regenerate via token_audit.py'})
    else:
        if not token_audit['allTokens']:
            hard.append({'code': 'empty_token_audit', 'detail': 'token-audit.json contains zero tokens'})
        for tb in token_audit['hardBlockers']:
            if isinstance(tb, dict):
                tcode = tb.get('code', 'blocker')
                if tb.get('cycle'):
                    msg = f'{tb.get("mode", "")} cycle {" -> ".join(tb["cycle"])}'.strip()
                elif tb.get('missingRef'):
                    msg = f'{tb.get("mode", "")} {tb.get("token", "")} references missing {tb["missingRef"]}'.strip()
                elif tb.get('fgValue') and tb.get('bgValue'):
                    msg = f'{tb.get("mode", "")} {tb.get("pair", "")} ({tb["fgValue"]} on {tb["bgValue"]}, {tb.get("ratio")}:1 < {tb.get("required")}:1)'.strip()
                else:
                    msg = str(tb.get('detail') or tb)
                hard.append({'code': f'token_{tcode}', 'detail': f'Token audit ({tcode}): {msg}'})
            else:
                hard.append({'code': 'token_blocker', 'detail': f'Token audit blocker: {tb}'})
        breaking = token_audit.get('diff', {}).get('breakingTokenChanges', []) if isinstance(token_audit.get('diff'), dict) else []
        if breaking:
            waivable.append({'code': 'breaking_token_change', 'scope': 'token_breaking_change', 'detail': f'{len(breaking)} breaking token removal(s)/rename(s) require migration sign-off'})
        if token_audit['passed'] is False and not token_audit['hardBlockers'] and not breaking:
            hard.append({'code': 'token_audit_failed', 'detail': 'token-audit.json reports passed=false'})

    if (
        not isinstance(a11y_audit, dict)
        or a11y_audit.get('schemaVersion') != '1.0.0'
        or a11y_audit.get('standard') != 'WCAG 2.1 AA'
        or not isinstance(a11y_audit.get('passed'), bool)
        or not isinstance(a11y_audit.get('findings'), list)
        or not isinstance(a11y_audit.get('manualChecksRequired'), list)
        or not isinstance(a11y_audit.get('summary'), dict)
    ):
        hard.append({'code': 'invalid_a11y_audit_report', 'detail': 'a11y-audit.json is missing required schema fields; regenerate via a11y_audit.py'})
    else:
        s = a11y_audit['summary']
        if int(s.get('filesScanned', 0)) == 0 and int(s.get('contrastPairsChecked', 0)) == 0:
            hard.append({'code': 'empty_a11y_audit', 'detail': 'a11y-audit.json scanned zero files and zero contrast pairs'})
        a11y_p0 = [f for f in a11y_audit['findings'] if isinstance(f, dict) and f.get('severity') == 'P0']
        a11y_p1 = [f for f in a11y_audit['findings'] if isinstance(f, dict) and f.get('severity') == 'P1']
        if a11y_p0:
            hard.append({'code': 'a11y_p0_blocker', 'count': len(a11y_p0), 'detail': f'Linked a11y-audit.json has {len(a11y_p0)} unresolved P0 blocker(s)'})
        if a11y_p1:
            waivable.append({'code': 'a11y_p1_open', 'scope': 'a11y_p1', 'count': len(a11y_p1), 'detail': f'Linked a11y-audit.json has {len(a11y_p1)} open P1 accessibility issue(s)'})
        if a11y_audit['passed'] is False and not a11y_p0 and not a11y_p1:
            hard.append({'code': 'a11y_audit_failed', 'detail': 'a11y-audit.json reports passed=false'})
    return hard, waivable
