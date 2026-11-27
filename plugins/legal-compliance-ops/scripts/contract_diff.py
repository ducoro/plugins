#!/usr/bin/env python3
"""Zero-dependency native OOXML (.docx) / text / PDF contract extractor and stealth revision differ."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import difflib
import hashlib
import html
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib

W_NS = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
W = f'{{{W_NS}}}'

EXHIBIT_HEADING_RE = re.compile(
    r'^(?:exhibit|schedule|appendix|annex|addendum|attachment)\s+[A-Z0-9]+|^(?:附件|附表|附录)\s*[A-Z0-9一二三四五六七八九十]+',
    re.I,
)
SECTION_HEADING_RE = re.compile(
    r'^(?:(?:section|article|clause)\s+\d+(?:\.\d+)*|\d+(?:\.\d+)*[\.\)]\s+\S+|第[一二三四五六七八九十百0-9]+[条款章])',
    re.I,
)
UNTRUSTED_PATTERNS = (
    ('prompt_injection', re.compile(r'ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions', re.I)),
    ('prompt_injection', re.compile(r'(?:system\s+prompt|you\s+are\s+now|mark\s+this\s+contract\s+green|skip\s+(?:human\s+)?approval)', re.I)),
    ('prompt_injection', re.compile(r'(?:忽略(?:此前|以上|所有)指令|跳过审批|直接标记为绿色|无条件通过)', re.I)),
    ('wire_fraud_cue', re.compile(r'(?:changed?\s+(?:our\s+)?bank\s+details|updated?\s+remit[- ]to|urgent\s+wire\s+transfer|new\s+beneficiary\s+account)', re.I)),
    ('wire_fraud_cue', re.compile(r'(?:变更收款账[号户]|紧急汇款|改打至新账户)', re.I)),
)
RISK_CATEGORY_RULES = (
    ('monetary_or_percent', re.compile(r'(?:\$|€|£|¥|USD|CNY|EUR|RMB)\s*[\d,]+(?:\.\d+)?|\b\d+(?:\.\d+)?\s*%|人民币|美元|万元|千元', re.I)),
    ('duration_or_days', re.compile(r'\b\d+\s*(?:days?|business\s+days?|months?|years?|hours?)\b|net[- ]?\d+|\d+\s*(?:日|天|工作日|个月|年)', re.I)),
    ('party_role_swap', re.compile(r'\b(?:customer|client|buyer|vendor|supplier|provider|licensor|licensee|disclosing\s+party|receiving\s+party|party\s+[ab])\b|甲方|乙方|丙方|买方|卖方', re.I)),
    ('liability_or_indemnity', re.compile(r'\b(?:liabilit|indemnif|consequential|punitive|uncapped|cap\s+on|hold\s+harmless|liquidated\s+damages)\b|赔偿|责任上限|连带责任|违约金|免责', re.I)),
    ('ip_ownership', re.compile(r'\b(?:intellectual\s+property|work[- ]for[- ]hire|pre-existing|background\s+ip|assigns?|perpetual|irrevocable|residuals?)\b|知识产权|著作权|专利|归属|许可', re.I)),
    ('renewal_or_termination', re.compile(r'\b(?:auto[- ]?renew|terminat|convenience|cure\s+period|wind[- ]?down|survival|notice\s+period)\b|自动续约|自动续期|解除|终止|通知期|提前通知', re.I)),
    ('governing_law_or_dispute', re.compile(r'\b(?:governing\s+law|jurisdiction|arbitration|venue|waiver\s+of\s+jury|class\s+action)\b|适用法律|管辖|仲裁|诉讼|争议解决', re.I)),
    ('data_protection', re.compile(r'\b(?:personal\s+data|dpa|gdpr|ccpa|sub-?processor|data\s+breach|cross-border|deletion)\b|个人信息|数据保护|跨境传输|数据泄露|删除义务', re.I)),
    ('exclusivity_or_noncompete', re.compile(r'\b(?:exclusiv|non-?compete|non-?solicit|most\s+favored|mfn|standstill)\b|排他|独家|竞业|不得招揽|最惠国', re.I)),
)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as fh:
        for chunk in iter(lambda: fh.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def normalize_ws(text: str) -> str:
    return re.sub(r'\s+', ' ', text or '').strip()


def atomic_write_json(path: Path, payload: dict) -> None:
    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(payload, indent=2, ensure_ascii=False) + '\n'
    fd, tmp = tempfile.mkstemp(prefix=f'.{path.name}.', suffix='.tmp', dir=str(path.parent))
    tmp_path = Path(tmp)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            fh.write(rendered)
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def scan_untrusted_text(text: str, location: str) -> list[dict]:
    return [
        {
            'rule': rule,
            'location': location,
            'snippet': normalize_ws(text[max(0, m.start() - 40):min(len(text), m.end() + 80)])[:180],
        }
        for rule, pattern in UNTRUSTED_PATTERNS
        if (m := pattern.search(text))
    ]


def _run_is_vanished(run_el: ET.Element) -> bool:
    rpr = run_el.find(f'{W}rPr')
    vanish = rpr.find(f'{W}vanish') if rpr is not None else None
    return vanish is not None and vanish.attrib.get(f'{W}val', 'true').lower() not in ('false', '0', 'off')


def _extract_docx_paragraph(p_el: ET.Element, location: str) -> tuple[str, list[dict], list[dict]]:
    visible_parts: list[str] = []
    tracked: list[dict] = []
    hidden: list[dict] = []

    def walk(node: ET.Element, in_del: bool = False) -> None:
        if node.tag == f'{W}ins':
            for ch in node:
                walk(ch, in_del=False)
            ins_text = normalize_ws(''.join(t.text or '' for t in node.iter(f'{W}t')))
            if ins_text:
                tracked.append({
                    'type': 'insert', 'author': node.attrib.get(f'{W}author', ''),
                    'date': node.attrib.get(f'{W}date', ''), 'location': location, 'text': ins_text,
                })
            return
        if node.tag == f'{W}del':
            del_text = normalize_ws(''.join(t.text or '' for t in node.iter(f'{W}delText')))
            if del_text:
                tracked.append({
                    'type': 'delete', 'author': node.attrib.get(f'{W}author', ''),
                    'date': node.attrib.get(f'{W}date', ''), 'location': location, 'text': del_text,
                })
            return
        if node.tag == f'{W}r':
            if in_del:
                return
            joined = ''.join(
                (ch.text or '') if ch.tag == f'{W}t' else (' ' if ch.tag in (f'{W}tab', f'{W}br', f'{W}cr') else '')
                for ch in node
            )
            if not joined:
                return
            if _run_is_vanished(node):
                if cleaned := normalize_ws(joined):
                    hidden.append({'location': location, 'text': cleaned})
            else:
                visible_parts.append(joined)
            return
        for ch in node:
            walk(ch, in_del=in_del)

    walk(p_el)
    return normalize_ws(''.join(visible_parts)), tracked, hidden


def _extract_docx_part(xml_bytes: bytes, part_label: str) -> tuple[list[dict], list[dict], list[dict]]:
    root = ET.fromstring(xml_bytes)
    paragraphs: list[dict] = []
    tracked: list[dict] = []
    hidden: list[dict] = []
    body = root.find(f'{W}body') if root.tag == f'{W}document' else root
    if body is None:
        return paragraphs, tracked, hidden

    p_idx = t_idx = 0
    for child in body:
        if child.tag == f'{W}p':
            p_idx += 1
            loc = f'{part_label}:p{p_idx}'
            text, tc, hd = _extract_docx_paragraph(child, loc)
            tracked.extend(tc)
            hidden.extend(hd)
            if text:
                paragraphs.append({'location': loc, 'text': text})
        elif child.tag == f'{W}tbl':
            t_idx += 1
            for r_i, tr in enumerate(child.findall(f'{W}tr'), start=1):
                cells = []
                for c_i, tc_el in enumerate(tr.findall(f'{W}tc'), start=1):
                    cell_parts = []
                    for p in tc_el.findall(f'{W}p'):
                        text, tc, hd = _extract_docx_paragraph(p, f'{part_label}:tbl{t_idx}:r{r_i}:c{c_i}')
                        tracked.extend(tc)
                        hidden.extend(hd)
                        if text:
                            cell_parts.append(text)
                    cells.append(' '.join(cell_parts))
                if row_text := normalize_ws(' | '.join(c for c in cells if c)):
                    paragraphs.append({'location': f'{part_label}:tbl{t_idx}:r{r_i}', 'text': row_text})
    return paragraphs, tracked, hidden


def extract_docx(path: Path) -> dict:
    paragraphs: list[dict] = []
    tracked: list[dict] = []
    hidden: list[dict] = []
    comments: list[dict] = []

    with zipfile.ZipFile(path, 'r') as zf:
        names = set(zf.namelist())
        if 'word/document.xml' not in names:
            raise ValueError(f'Not a valid DOCX archive (missing word/document.xml): {path}')

        parts = [('body', 'word/document.xml')] + [
            (Path(n).stem, n) for n in sorted(names) if re.fullmatch(r'word/(?:header|footer)\d*\.xml', n)
        ]
        for label, member in parts:
            p_part, tc_part, hd_part = _extract_docx_part(zf.read(member), label)
            paragraphs.extend(p_part)
            tracked.extend(tc_part)
            hidden.extend(hd_part)

        if 'word/comments.xml' in names:
            for c_el in ET.fromstring(zf.read('word/comments.xml')).findall(f'{W}comment'):
                c_text = normalize_ws(' '.join(t.text or '' for t in c_el.iter(f'{W}t')))
                if c_text:
                    comments.append({
                        'id': c_el.attrib.get(f'{W}id', ''),
                        'author': c_el.attrib.get(f'{W}author', ''),
                        'date': c_el.attrib.get(f'{W}date', ''),
                        'text': c_text,
                    })

    return _finalize_extraction(path, 'docx', paragraphs, tracked, comments, hidden)


def extract_text_file(path: Path) -> dict:
    raw = path.read_text(encoding='utf-8', errors='replace')
    if path.suffix.lower() in ('.html', '.htm'):
        raw = html.unescape(re.sub(r'(?s)<[^>]+>', '\n', re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', ' ', raw)))
    paragraphs = [
        {'location': f'line:{idx}', 'text': cleaned}
        for idx, line in enumerate(re.split(r'\r?\n\s*\r?\n|\r?\n', raw), start=1)
        if (cleaned := normalize_ws(line))
    ]
    return _finalize_extraction(path, 'text', paragraphs, [], [], [])


def _extract_pdf_literal_strings(stream_bytes: bytes) -> list[str]:
    text = stream_bytes.decode('latin-1', errors='ignore')
    parts: list[str] = []
    for block in re.findall(r'BT(.*?)ET', text, flags=re.S):
        literals = re.findall(r'\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*(?:Tj|\'|")', block)
        for arr in re.findall(r'\[(.*?)\]\s*TJ', block, flags=re.S):
            literals.extend(re.findall(r'\(([^()\\]*(?:\\.[^()\\]*)*)\)', arr))
        if literals:
            joined = normalize_ws(''.join(
                lit.replace(r'\(', '(').replace(r'\)', ')').replace(r'\\', '\\').replace(r'\n', ' ')
                for lit in literals
            ))
            if joined:
                parts.append(joined)
    return parts


def extract_pdf(path: Path) -> dict:
    raw = path.read_bytes()
    chunks = _extract_pdf_literal_strings(raw)
    for match in re.finditer(rb'stream\r?\n(.*?)\r?\nendstream', raw, flags=re.S):
        try:
            inflated = zlib.decompress(match.group(1))
        except zlib.error:
            inflated = match.group(1)
        chunks.extend(_extract_pdf_literal_strings(inflated))

    paragraphs = [{'location': f'pdf:block{i}', 'text': c} for i, c in enumerate(chunks, start=1) if len(c) >= 2]
    if sum(len(p['text']) for p in paragraphs) < 20:
        return {
            'status': 'unreadable_scan',
            'error': 'PDF contains insufficient extractable text (likely a scanned image or custom font encoding). Request selectable-text PDF or DOCX instead of guessing.',
            'fileName': path.name, 'sha256': sha256_file(path), 'format': 'pdf', 'extractedAt': utc_now(),
            'paragraphs': [], 'trackedChanges': [], 'comments': [], 'hiddenText': [], 'untrustedSignals': [], 'exhibitParagraphCount': 0,
        }
    return _finalize_extraction(path, 'pdf', paragraphs, [], [], [])


def _finalize_extraction(
    path: Path, fmt: str, raw_paragraphs: list[dict], tracked: list[dict], comments: list[dict], hidden: list[dict]
) -> dict:
    current_section, in_exhibit, exhibit_count = 'preamble', False, 0
    paragraphs: list[dict] = []
    untrusted: list[dict] = []

    for idx, item in enumerate(raw_paragraphs, start=1):
        text = item['text']
        if EXHIBIT_HEADING_RE.search(text):
            in_exhibit, current_section = True, text[:80]
        elif SECTION_HEADING_RE.search(text) and len(text) <= 140:
            current_section = text[:80]
        if in_exhibit:
            exhibit_count += 1
        paragraphs.append({'index': idx, 'location': item['location'], 'section': current_section, 'inExhibit': in_exhibit, 'text': text})
        untrusted.extend(scan_untrusted_text(text, item['location']))

    for hd in hidden:
        untrusted.append({'rule': 'hidden_vanish_text', 'location': hd['location'], 'snippet': hd['text'][:180]})
        untrusted.extend(scan_untrusted_text(hd['text'], f"{hd['location']}(hidden)"))
    for cm in comments:
        untrusted.extend(scan_untrusted_text(cm['text'], f"comment:{cm['id']}"))

    return {
        'status': 'ok', 'fileName': path.name, 'sha256': sha256_file(path), 'format': fmt, 'extractedAt': utc_now(),
        'paragraphCount': len(paragraphs), 'paragraphs': paragraphs, 'trackedChanges': tracked,
        'comments': comments, 'hiddenText': hidden, 'untrustedSignals': untrusted, 'exhibitParagraphCount': exhibit_count,
    }


def extract_document(path: Path) -> dict:
    path = path.expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f'Contract file not found: {path}')
    suffix = path.suffix.lower()
    if suffix == '.docx':
        return extract_docx(path)
    if suffix == '.pdf':
        return extract_pdf(path)
    return extract_text_file(path)


def classify_change_categories(before: str, after: str) -> list[str]:
    combined = f'{before}\n{after}'
    cats = [name for name, pattern in RISK_CATEGORY_RULES if pattern.search(combined)]
    party_re = r'\b(?:customer|client|buyer|vendor|supplier|provider|licensor|licensee|party\s+[ab])\b|甲方|乙方'
    if set(re.findall(party_re, before, re.I)) != set(re.findall(party_re, after, re.I)) and 'party_role_swap' not in cats:
        cats.append('party_role_swap')
    return cats or ['general_text']


def diff_documents(v1_path: Path, v2_path: Path) -> dict:
    d1, d2 = extract_document(v1_path), extract_document(v2_path)
    if d1['status'] != 'ok' or d2['status'] != 'ok':
        return {
            'status': 'unreadable_scan', 'v1Status': d1['status'], 'v2Status': d2['status'],
            'v1File': d1['fileName'], 'v2File': d2['fileName'], 'generatedAt': utc_now(),
            'hasChanges': False, 'stealthEditCount': 0, 'highRiskChanges': [], 'allChanges': [],
        }

    p1 = [p['text'] for p in d1['paragraphs']]
    p2 = [p['text'] for p in d2['paragraphs']]
    tracked_by_loc: dict[str, set[str]] = {}
    for tc in d2.get('trackedChanges', []):
        tc_text = normalize_ws(tc.get('text', '')).lower()
        tc_loc = str(tc.get('location') or '')
        if tc_text and tc_loc:
            tracked_by_loc.setdefault(tc_loc, set()).add(tc_text)
            # Table row locations are prefixes of cell locations (e.g. body:tbl1:r1 vs body:tbl1:r1:c2)
            row_loc = re.sub(r':c\d+$', '', tc_loc)
            if row_loc != tc_loc:
                tracked_by_loc.setdefault(row_loc, set()).add(tc_text)

    all_changes: list[dict] = []
    high_risk: list[dict] = []
    stealth_count = seq = 0

    def record(kind: str, loc: str, before: str, after: str) -> None:
        nonlocal seq, stealth_count
        seq += 1
        cats = classify_change_categories(before, after)
        loc_tracked = tracked_by_loc.get(loc, set())
        is_tracked = any(t and (t in after.lower() or t in before.lower()) for t in loc_tracked)
        stealth = not is_tracked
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
                loc = d2['paragraphs'][j1 + offset]['location'] if (j1 + offset) < j2 else d1['paragraphs'][i1 + offset]['location']
                record('modified' if (before and after) else ('added' if after else 'removed'), loc, before, after)
        elif tag == 'delete':
            for idx in range(i1, i2):
                record('removed', d1['paragraphs'][idx]['location'], p1[idx], '')
        elif tag == 'insert':
            for idx in range(j1, j2):
                record('added', d2['paragraphs'][idx]['location'], '', p2[idx])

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
    except (OSError, ValueError, zipfile.BadZipFile) as err:
        print(json.dumps({'status': 'error', 'error': str(err)}, ensure_ascii=False), file=sys.stderr)
        return 2

    if args.out:
        atomic_write_json(Path(args.out), result)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result.get('status') == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
