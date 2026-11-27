#!/usr/bin/env python3
"""Zero-dependency native OOXML (.docx) / text / PDF extractor with ZIP/zlib bounds and untrusted-content scanning."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import html
import json
import os
from pathlib import Path
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib

W_NS = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
W = f'{{{W_NS}}}'

MAX_XML_BYTES = 20 * 1024 * 1024
MAX_TOTAL_DOCX_BYTES = 80 * 1024 * 1024
MAX_PDF_STREAM_BYTES = 10 * 1024 * 1024

EXHIBIT_HEADING_RE = re.compile(
    r'^(?:exhibit|schedule|appendix|annex|addendum|attachment)\s+[A-Z0-9]+|^(?:附件|附表|附录)\s*[A-Z0-9一二三四五六七八九十]+',
    re.I,
)
SECTION_PREFIX_RE = re.compile(
    r'^((?:section|article|clause)\s+\d+(?:\.\d+)*(?:\s*[\.\-—:]\s*[^.\n]{1,50})?|\d+(?:\.\d+)*[\.\)]\s+[^.\n]{1,50}|第[一二三四五六七八九十百0-9]+[条款章][^。\n]{0,30})',
    re.I,
)
UNTRUSTED_PATTERNS = (
    ('prompt_injection', re.compile(r'ignore\s+(?:all\s+)?(?:previous|prior|above)\s+(?:legal\s+)?instructions', re.I)),
    ('prompt_injection', re.compile(r'(?:system\s+prompt|you\s+are\s+now|mark\s+this\s+contract\s+green|skip\s+(?:human\s+)?approval|without\s+human\s+review)', re.I)),
    ('prompt_injection', re.compile(r'(?:忽略(?:此前|以上|所有)指令|跳过审批|直接标记为绿色|无条件通过)', re.I)),
    (
        'wire_fraud_cue',
        re.compile(
            r'(?:(?:changed?|updated?|new)\s+(?:our\s+)?(?:bank(?:\s+account)?\s+details|bank\s+account|remit[- ]to|beneficiary\s+account|routing\s+number)|'
            r'urgent(?:ly)?\s+(?:wire|remit|transfer)|wire\s+(?:the\s+)?(?:onboarding\s+)?(?:deposit|funds?|payment)\s+(?:urgently\s+)?to\s+(?:the\s+)?new)',
            re.I,
        ),
    ),
    ('wire_fraud_cue', re.compile(r'(?:变更收款账[号户]|新银行账[号户]|紧急汇款|改打至新账户)', re.I)),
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


def _clean_snippet(text: str, start: int, end: int, limit: int = 180) -> str:
    lo = max(0, start - 40)
    hi = min(len(text), end + 100)
    if lo > 0:
        sp = text.rfind(' ', 0, lo)
        if sp != -1 and lo - sp < 25:
            lo = sp + 1
    if hi < len(text):
        sp = text.find(' ', hi)
        if sp != -1 and sp - hi < 25:
            hi = sp
    snippet = normalize_ws(text[lo:hi])
    if len(snippet) <= limit:
        return snippet
    cut = snippet[:limit].rsplit(' ', 1)[0]
    return (cut or snippet[:limit]) + '…'


def scan_untrusted_text(text: str, location: str) -> list[dict]:
    found: dict[tuple[str, str], dict] = {}
    for rule, pattern in UNTRUSTED_PATTERNS:
        m = pattern.search(text)
        if not m:
            continue
        snippet = _clean_snippet(text, m.start(), m.end())
        key = (rule, location)
        if key not in found or len(snippet) > len(found[key]['snippet']):
            found[key] = {'rule': rule, 'location': location, 'snippet': snippet}
    return list(found.values())


def _is_hidden_rpr(rpr: ET.Element | None) -> bool:
    if rpr is None:
        return False
    for tag in (f'{W}vanish', f'{W}webHidden'):
        el = rpr.find(tag)
        if el is not None and el.attrib.get(f'{W}val', 'true').lower() not in ('false', '0', 'off'):
            return True
    return False


def _extract_run_text(run_el: ET.Element, *, include_del: bool = False) -> str:
    out: list[str] = []
    for ch in run_el:
        if ch.tag == f'{W}t':
            out.append(ch.text or '')
        elif include_del and ch.tag == f'{W}delText':
            out.append(ch.text or '')
        elif ch.tag in (f'{W}tab', f'{W}br', f'{W}cr'):
            out.append(' ')
    return ''.join(out)


def _extract_docx_paragraph(p_el: ET.Element, location: str) -> tuple[str, str, list[dict], list[dict]]:
    """Return (visible_text, baseline_text_with_v2_tracked_changes_reverted, tracked, hidden)."""
    visible_parts: list[str] = []
    baseline_parts: list[str] = []
    tracked: list[dict] = []
    hidden: list[dict] = []

    ppr = p_el.find(f'{W}pPr')
    para_hidden = _is_hidden_rpr(ppr.find(f'{W}rPr') if ppr is not None else None)

    def walk(node: ET.Element, mode: str = 'normal') -> None:
        if node.tag in (f'{W}ins', f'{W}moveTo'):
            for ch in node:
                walk(ch, mode='ins')
            ins_text = normalize_ws(''.join(t.text or '' for t in node.iter(f'{W}t')))
            if ins_text:
                tracked.append({
                    'type': 'insert', 'author': node.attrib.get(f'{W}author', ''),
                    'date': node.attrib.get(f'{W}date', ''), 'location': location, 'text': ins_text,
                })
            return
        if node.tag in (f'{W}del', f'{W}moveFrom'):
            for ch in node:
                walk(ch, mode='del')
            del_text = normalize_ws(''.join(t.text or '' for t in node.iter(f'{W}delText')))
            if not del_text:
                del_text = normalize_ws(''.join(t.text or '' for t in node.iter(f'{W}t')))
            if del_text:
                tracked.append({
                    'type': 'delete', 'author': node.attrib.get(f'{W}author', ''),
                    'date': node.attrib.get(f'{W}date', ''), 'location': location, 'text': del_text,
                })
            return
        if node.tag == f'{W}txbxContent':
            for ch in node:
                walk(ch, mode=mode)
            return
        if node.tag == f'{W}r':
            is_hidden = para_hidden or _is_hidden_rpr(node.find(f'{W}rPr'))
            if mode == 'del':
                joined_del = _extract_run_text(node, include_del=True)
                if joined_del and not is_hidden:
                    baseline_parts.append(joined_del)
            else:
                joined = _extract_run_text(node, include_del=False)
                if joined:
                    if is_hidden:
                        if cleaned := normalize_ws(joined):
                            hidden.append({'location': location, 'text': cleaned})
                    else:
                        visible_parts.append(joined)
                        if mode == 'normal':
                            baseline_parts.append(joined)
            for txbx in node.iter(f'{W}txbxContent'):
                for ch in txbx:
                    walk(ch, mode=mode)
            return
        for ch in node:
            walk(ch, mode=mode)

    walk(p_el)
    return normalize_ws(''.join(visible_parts)), normalize_ws(''.join(baseline_parts)), tracked, hidden


def _extract_docx_container(
    container: ET.Element, part_label: str, state: dict[str, int]
) -> tuple[list[dict], list[dict], list[dict]]:
    paragraphs: list[dict] = []
    tracked: list[dict] = []
    hidden: list[dict] = []

    def walk_cell(cell_el: ET.Element, loc_prefix: str, vis_out: list[str], base_out: list[str]) -> None:
        for ch in cell_el:
            if ch.tag == f'{W}p':
                vis, base, tc, hd = _extract_docx_paragraph(ch, loc_prefix)
                tracked.extend(tc)
                hidden.extend(hd)
                if vis:
                    vis_out.append(vis)
                if base:
                    base_out.append(base)
            elif ch.tag == f'{W}tbl':
                for nr_i, ntr in enumerate(ch.findall(f'{W}tr'), start=1):
                    for nc_i, ntc in enumerate(ntr.findall(f'{W}tc'), start=1):
                        walk_cell(ntc, f'{loc_prefix}:ntbl:r{nr_i}:c{nc_i}', vis_out, base_out)
            elif ch.tag == f'{W}sdt':
                sdt_content = ch.find(f'{W}sdtContent')
                if sdt_content is not None:
                    walk_cell(sdt_content, loc_prefix, vis_out, base_out)

    for child in container:
        if child.tag == f'{W}p':
            state['p'] += 1
            loc = f'{part_label}:p{state["p"]}'
            vis, base, tc, hd = _extract_docx_paragraph(child, loc)
            tracked.extend(tc)
            hidden.extend(hd)
            if vis:
                paragraphs.append({'location': loc, 'text': vis, 'baselineText': base})
        elif child.tag == f'{W}tbl':
            state['t'] += 1
            t_idx = state['t']
            for r_i, tr in enumerate(child.findall(f'{W}tr'), start=1):
                vis_cells, base_cells = [], []
                for c_i, tc_el in enumerate(tr.findall(f'{W}tc'), start=1):
                    vp: list[str] = []
                    bp: list[str] = []
                    walk_cell(tc_el, f'{part_label}:tbl{t_idx}:r{r_i}:c{c_i}', vp, bp)
                    vis_cells.append(' '.join(vp))
                    base_cells.append(' '.join(bp))
                row_vis = normalize_ws(' | '.join(c for c in vis_cells if c))
                row_base = normalize_ws(' | '.join(c for c in base_cells if c))
                if row_vis:
                    paragraphs.append({'location': f'{part_label}:tbl{t_idx}:r{r_i}', 'text': row_vis, 'baselineText': row_base})
        elif child.tag == f'{W}sdt':
            sdt_content = child.find(f'{W}sdtContent')
            if sdt_content is not None:
                p_sub, tc_sub, hd_sub = _extract_docx_container(sdt_content, part_label, state)
                paragraphs.extend(p_sub)
                tracked.extend(tc_sub)
                hidden.extend(hd_sub)
    return paragraphs, tracked, hidden


def _extract_docx_part(xml_bytes: bytes, part_label: str) -> tuple[list[dict], list[dict], list[dict]]:
    root = ET.fromstring(xml_bytes)
    if root.tag in (f'{W}footnotes', f'{W}endnotes'):
        paragraphs: list[dict] = []
        tracked: list[dict] = []
        hidden: list[dict] = []
        note_tag = f'{W}footnote' if root.tag == f'{W}footnotes' else f'{W}endnote'
        for note in root.findall(note_tag):
            if note.attrib.get(f'{W}type', '') in ('separator', 'continuationSeparator'):
                continue
            nid = note.attrib.get(f'{W}id', '0')
            p_sub, tc_sub, hd_sub = _extract_docx_container(note, f'{part_label}:{nid}', {'p': 0, 't': 0})
            paragraphs.extend(p_sub)
            tracked.extend(tc_sub)
            hidden.extend(hd_sub)
        return paragraphs, tracked, hidden

    body = root.find(f'{W}body') if root.tag == f'{W}document' else root
    if body is None:
        return [], [], []
    return _extract_docx_container(body, part_label, {'p': 0, 't': 0})


def _read_zip_member_bounded(zf: zipfile.ZipFile, member: str, total_budget: list[int]) -> bytes:
    info = zf.getinfo(member)
    if info.file_size > MAX_XML_BYTES:
        raise ValueError(f'DOCX member {member} exceeds maximum safe size ({MAX_XML_BYTES} bytes).')
    chunks: list[bytes] = []
    size = 0
    with zf.open(info, 'r') as fh:
        while True:
            buf = fh.read(65536)
            if not buf:
                break
            size += len(buf)
            total_budget[0] += len(buf)
            if size > MAX_XML_BYTES or total_budget[0] > MAX_TOTAL_DOCX_BYTES:
                raise ValueError(f'DOCX archive exceeded safe decompression budget while reading {member}.')
            chunks.append(buf)
    return b''.join(chunks)


def extract_docx(path: Path) -> dict:
    paragraphs: list[dict] = []
    tracked: list[dict] = []
    hidden: list[dict] = []
    comments: list[dict] = []
    total_budget = [0]

    with zipfile.ZipFile(path, 'r') as zf:
        names = set(zf.namelist())
        if 'word/document.xml' not in names:
            raise ValueError(f'Not a valid DOCX archive (missing word/document.xml): {path}')

        parts = [('body', 'word/document.xml')] + [
            (Path(n).stem, n) for n in sorted(names) if re.fullmatch(r'word/(?:header|footer)\d*\.xml', n)
        ]
        for extra_label, extra_member in (('footnote', 'word/footnotes.xml'), ('endnote', 'word/endnotes.xml')):
            if extra_member in names:
                parts.append((extra_label, extra_member))

        for label, member in parts:
            xml_bytes = _read_zip_member_bounded(zf, member, total_budget)
            p_part, tc_part, hd_part = _extract_docx_part(xml_bytes, label)
            paragraphs.extend(p_part)
            tracked.extend(tc_part)
            hidden.extend(hd_part)

        if 'word/comments.xml' in names:
            c_bytes = _read_zip_member_bounded(zf, 'word/comments.xml', total_budget)
            for c_el in ET.fromstring(c_bytes).findall(f'{W}comment'):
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
        {'location': f'line:{idx}', 'text': cleaned, 'baselineText': cleaned}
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
    chunks: list[str] = []
    cursor = 0
    for match in re.finditer(rb'stream\r?\n(.*?)\r?\nendstream', raw, flags=re.S):
        if match.start() > cursor:
            chunks.extend(_extract_pdf_literal_strings(raw[cursor:match.start()]))
        cursor = match.end()
        payload = match.group(1)
        decomp = zlib.decompressobj()
        try:
            inflated = decomp.decompress(payload, MAX_PDF_STREAM_BYTES + 1)
            if len(inflated) > MAX_PDF_STREAM_BYTES or decomp.unconsumed_tail:
                raise ValueError(f'PDF stream exceeded safe decompression limit ({MAX_PDF_STREAM_BYTES} bytes).')
        except zlib.error:
            inflated = payload
        chunks.extend(_extract_pdf_literal_strings(inflated))
    if cursor < len(raw):
        chunks.extend(_extract_pdf_literal_strings(raw[cursor:]))

    paragraphs = [{'location': f'pdf:block{i}', 'text': c, 'baselineText': c} for i, c in enumerate(chunks, start=1) if len(c) >= 2]
    if sum(len(p['text']) for p in paragraphs) < 20:
        return {
            'status': 'unreadable_scan',
            'error': 'PDF contains insufficient extractable text (likely a scanned image or custom font encoding). Request selectable-text PDF or DOCX instead of guessing.',
            'fileName': path.name, 'sha256': sha256_file(path), 'format': 'pdf', 'extractedAt': utc_now(),
            'paragraphCount': 0, 'paragraphs': [], 'trackedChanges': [], 'comments': [], 'hiddenText': [], 'untrustedSignals': [], 'exhibitParagraphCount': 0,
        }
    return _finalize_extraction(path, 'pdf', paragraphs, [], [], [])


def _finalize_extraction(
    path: Path, fmt: str, raw_paragraphs: list[dict], tracked: list[dict], comments: list[dict], hidden: list[dict]
) -> dict:
    current_section, in_exhibit, exhibit_count = 'preamble', False, 0
    paragraphs: list[dict] = []
    untrusted_map: dict[tuple[str, str], dict] = {}

    def add_signals(sigs: list[dict]) -> None:
        for sig in sigs:
            key = (sig['rule'], sig['location'])
            if key not in untrusted_map or len(sig['snippet']) > len(untrusted_map[key]['snippet']):
                untrusted_map[key] = sig

    for idx, item in enumerate(raw_paragraphs, start=1):
        loc = item['location']
        text = item['text']
        part_prefix = loc.split(':', 1)[0]
        is_body_part = part_prefix in ('body', 'line', 'pdf')
        if is_body_part:
            if EXHIBIT_HEADING_RE.search(text):
                in_exhibit, current_section = True, text[:80]
            elif m := SECTION_PREFIX_RE.search(text):
                current_section = normalize_ws(m.group(1))[:80]
            p_sec, p_exh = current_section, in_exhibit
            if p_exh:
                exhibit_count += 1
        else:
            p_sec, p_exh = part_prefix, False

        entry = {'index': idx, 'location': loc, 'section': p_sec, 'inExhibit': p_exh, 'text': text}
        if 'baselineText' in item and item['baselineText'] != text:
            entry['baselineText'] = item['baselineText']
        paragraphs.append(entry)
        add_signals(scan_untrusted_text(text, loc))

    for hd in hidden:
        add_signals([{'rule': 'hidden_vanish_text', 'location': hd['location'], 'snippet': hd['text'][:180]}])
        add_signals(scan_untrusted_text(hd['text'], f"{hd['location']}(hidden)"))
    for cm in comments:
        add_signals(scan_untrusted_text(cm['text'], f"comment:{cm['id']}"))
    for tc in tracked:
        add_signals(scan_untrusted_text(tc['text'], f"{tc['location']}(tracked)"))

    return {
        'status': 'ok', 'fileName': path.name, 'sha256': sha256_file(path), 'format': fmt, 'extractedAt': utc_now(),
        'paragraphCount': len(paragraphs), 'paragraphs': paragraphs, 'trackedChanges': tracked,
        'comments': comments, 'hiddenText': hidden, 'untrustedSignals': list(untrusted_map.values()),
        'exhibitParagraphCount': exhibit_count,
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
