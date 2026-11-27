#!/usr/bin/env python3
"""Zero-dependency contract revision differ and stealth-edit detector (backed by ooxml_extract.py)."""
from __future__ import annotations

import argparse
from collections import Counter
import difflib
import importlib.util
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_sibling(name: str, filename: str):
    key = f'_legal_compliance_ops_{name}'
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, SCRIPT_DIR / filename)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    return mod


_ooxml = _load_sibling('ooxml_extract', 'ooxml_extract.py')
UNTRUSTED_PATTERNS = _ooxml.UNTRUSTED_PATTERNS
atomic_write_json = _ooxml.atomic_write_json
extract_document = _ooxml.extract_document
extract_docx = _ooxml.extract_docx
extract_pdf = _ooxml.extract_pdf
extract_text_file = _ooxml.extract_text_file
normalize_ws = _ooxml.normalize_ws
scan_untrusted_text = _ooxml.scan_untrusted_text
sha256_file = _ooxml.sha256_file
utc_now = _ooxml.utc_now

PARTY_ROLE_RE = re.compile(
    r'\b(?:customer|client|buyer|vendor|supplier|provider|licensor|licensee|disclosing\s+party|receiving\s+party|each\s+party|party\s+[ab])\b|甲方|乙方|丙方|买方|卖方',
    re.I,
)
RISK_CATEGORY_RULES = (
    ('monetary_or_percent', re.compile(r'(?:\$|€|£|¥|USD|CNY|EUR|RMB)\s*[\d,]+(?:\.\d+)?|\b\d+(?:\.\d+)?\s*%|人民币|美元|万元|千元', re.I)),
    ('duration_or_days', re.compile(r'\b\d+\s*(?:days?|business\s+days?|months?|years?|hours?)\b|net[- ]?\d+|\d+\s*(?:日|天|工作日|个月|年)', re.I)),
    ('liability_or_indemnity', re.compile(r'\b(?:liabilit|indemnif|consequential|punitive|uncapped|cap\s+on|capped\s+at|hold\s+harmless|liquidated\s+damages)\b|赔偿|责任上限|连带责任|违约金|免责', re.I)),
    ('ip_ownership', re.compile(r'\b(?:intellectual\s+property|work[- ]for[- ]hire|pre-existing|background\s+ip|assigns?|perpetual|irrevocable|residuals?|vendor\s+owns|owns\s+all)\b|知识产权|著作权|专利|归属|许可', re.I)),
    ('renewal_or_termination', re.compile(r'\b(?:auto[- ]?renew|automatically\s+renew|non-?renewal|terminat|convenience|cure\s+period|wind[- ]?down|survival|notice\s+period)\b|自动续约|自动续期|解除|终止|通知期|提前通知', re.I)),
    ('governing_law_or_dispute', re.compile(r'\b(?:governing\s+law|jurisdiction|arbitration|venue|waiver\s+of\s+jury|class\s+action)\b|适用法律|管辖|仲裁|诉讼|争议解决', re.I)),
    ('data_protection', re.compile(r'\b(?:personal\s+data|dpa|gdpr|ccpa|sub-?processor|data\s+breach|cross-border|deletion)\b|个人信息|数据保护|跨境传输|数据泄露|删除义务', re.I)),
    ('exclusivity_or_noncompete', re.compile(r'\b(?:exclusiv|non-?compete|non-?solicit|most\s+favored|mfn|standstill)\b|排他|独家|竞业|不得招揽|最惠国', re.I)),
)


def classify_change_categories(before: str, after: str) -> list[str]:
    combined = f'{before}\n{after}'
    cats = [name for name, pattern in RISK_CATEGORY_RULES if pattern.search(combined)]
    c_before = Counter(m.lower() for m in PARTY_ROLE_RE.findall(before))
    c_after = Counter(m.lower() for m in PARTY_ROLE_RE.findall(after))
    if c_before != c_after and (c_before or c_after):
        cats.append('party_role_swap')
    return cats or ['general_text']


def diff_documents(v1_path: Path, v2_path: Path) -> dict:
    d1, d2 = extract_document(v1_path), extract_document(v2_path)
    if d1['status'] != 'ok' or d2['status'] != 'ok':
        return {
            'status': 'unreadable_scan', 'v1Status': d1['status'], 'v2Status': d2['status'],
            'v1File': d1['fileName'], 'v2File': d2['fileName'],
            'v1Sha256': d1.get('sha256', ''), 'v2Sha256': d2.get('sha256', ''), 'generatedAt': utc_now(),
            'hasChanges': False, 'totalChangeCount': 0, 'stealthEditCount': 0, 'highRiskChanges': [], 'allChanges': [],
        }

    p1 = [p['text'] for p in d1['paragraphs']]
    p2 = [p['text'] for p in d2['paragraphs']]
    deleted_tracked_texts = [
        normalize_ws(tc.get('text', '')).lower()
        for tc in d2.get('trackedChanges', [])
        if tc.get('type') == 'delete' and normalize_ws(tc.get('text', ''))
    ]

    all_changes: list[dict] = []
    high_risk: list[dict] = []
    stealth_count = seq = 0

    def is_stealth_change(kind: str, before: str, after: str, v2_para: dict | None) -> bool:
        if kind == 'modified' and v2_para is not None:
            v2_baseline = normalize_ws(v2_para.get('baselineText', v2_para.get('text', ''))).lower()
            return v2_baseline != normalize_ws(before).lower()
        if kind == 'added' and v2_para is not None:
            v2_baseline = normalize_ws(v2_para.get('baselineText', v2_para.get('text', '')))
            return bool(v2_baseline)
        if kind == 'removed':
            norm_before = normalize_ws(before).lower()
            return not any(dt == norm_before or (len(dt) >= 12 and dt in norm_before and len(dt) >= int(len(norm_before) * 0.85)) for dt in deleted_tracked_texts)
        return True

    def record(kind: str, loc: str, before: str, after: str, v2_para: dict | None = None) -> None:
        nonlocal seq, stealth_count
        seq += 1
        cats = classify_change_categories(before, after)
        stealth = is_stealth_change(kind, before, after, v2_para)
        if stealth:
            stealth_count += 1
        entry = {'changeId': f'chg-{seq:03d}', 'kind': kind, 'location': loc, 'categories': cats, 'before': before, 'after': after, 'stealth': stealth}
        all_changes.append(entry)
        if cats != ['general_text'] or stealth or kind != 'modified':
            high_risk.append(entry)

    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, p1, p2).get_opcodes():
        if tag == 'equal':
            continue
        if tag == 'replace':
            for offset in range(max(i2 - i1, j2 - j1)):
                before = p1[i1 + offset] if (i1 + offset) < i2 else ''
                after = p2[j1 + offset] if (j1 + offset) < j2 else ''
                v2_para = d2['paragraphs'][j1 + offset] if (j1 + offset) < j2 else None
                loc = v2_para['location'] if v2_para is not None else d1['paragraphs'][i1 + offset]['location']
                record('modified' if (before and after) else ('added' if after else 'removed'), loc, before, after, v2_para)
        elif tag == 'delete':
            for idx in range(i1, i2):
                record('removed', d1['paragraphs'][idx]['location'], p1[idx], '', None)
        elif tag == 'insert':
            for idx in range(j1, j2):
                record('added', d2['paragraphs'][idx]['location'], '', p2[idx], d2['paragraphs'][idx])

    return {
        'status': 'ok', 'v1File': d1['fileName'], 'v2File': d2['fileName'],
        'v1Sha256': d1['sha256'], 'v2Sha256': d2['sha256'], 'generatedAt': utc_now(),
        'hasChanges': bool(all_changes), 'totalChangeCount': len(all_changes), 'stealthEditCount': stealth_count,
        'v2TrackedChangeCount': len(d2.get('trackedChanges', [])), 'v2HiddenTextCount': len(d2.get('hiddenText', [])),
        'v2UntrustedSignals': d2.get('untrustedSignals', []), 'highRiskChanges': high_risk, 'allChanges': all_changes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description='Extract native DOCX/text/PDF contracts and detect stealth revisions.')
    sub = parser.add_subparsers(dest='cmd', required=True)
    p_ext = sub.add_parser('extract', help='Extract paragraphs, tracked changes, comments, and hidden text')
    p_ext.add_argument('file')
    p_ext.add_argument('--out', default=None)
    p_diff = sub.add_parser('diff', help='Compare V1 and V2 drafts and flag stealth edits')
    p_diff.add_argument('v1')
    p_diff.add_argument('v2')
    p_diff.add_argument('--out', default=None)

    args = parser.parse_args()
    try:
        result = extract_document(Path(args.file)) if args.cmd == 'extract' else diff_documents(Path(args.v1), Path(args.v2))
    except (OSError, ValueError, zipfile.BadZipFile, ET.ParseError) as err:
        print(json.dumps({'status': 'error', 'error': str(err)}, ensure_ascii=False), file=sys.stderr)
        return 2

    if args.out:
        atomic_write_json(Path(args.out), result)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get('status') == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
