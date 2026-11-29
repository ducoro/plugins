#!/usr/bin/env python3
"""Quote-grounded user research ledger with anti-false-consensus prevalence math and decision tracking."""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import shutil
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

METHOD_MIN_SAMPLE: dict[str, int] = {'interview': 5, 'usability_test': 5, 'diary': 10, 'card_sort': 15, 'survey': 30}
VAGUE_QUANTIFIER_RE = re.compile(r'\b(most users|many users|everyone|almost all|the majority)\b', re.I)
DIGIT_RE = re.compile(r'\d')
CJK_RE = re.compile(r'[\u4e00-\u9fff]')


def _is_meaningful_quote(needle: str) -> bool:
    """Reject tiny trivial substrings (e.g. 'tion'/'that') used to game quote verification."""
    cjk_count = len(CJK_RE.findall(needle))
    if cjk_count >= 6:
        return True
    words = [w for w in re.split(r'[\s,.;:!?()"\']+', needle) if w]
    non_space = len(re.sub(r'\s+', '', needle))
    return non_space >= 12 and len(words) >= 3


def _quote_matches(needle: str, haystack: str) -> bool:
    if not _is_meaningful_quote(needle):
        return False
    idx = haystack.find(needle)
    while idx != -1:
        left_ok = idx == 0 or not haystack[idx - 1].isalnum() or not needle[0].isalnum()
        end = idx + len(needle)
        right_ok = end == len(haystack) or not haystack[end].isalnum() or not needle[-1].isalnum()
        if left_ok and right_ok:
            return True
        idx = haystack.find(needle, idx + 1)
    return False


def _extract_csv_participants(text: str) -> list[str]:
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return []
    pid_col = next((f for f in reader.fieldnames if f.strip().lower() in {'participantid', 'participant_id', 'respondent_id', 'respondentid'}), None)
    if not pid_col:
        return []
    pids = []
    for row in reader:
        val = str(row.get(pid_col, '')).strip()
        if val:
            pids.append(val)
    return sorted(set(pids))


def ingest_source(
    data_dir: Path,
    study_id: str,
    method: str,
    participant_id: str,
    source_file: Path,
    title: str | None = None,
    multi_participant: bool = False,
) -> dict[str, Any]:
    COMMON.ensure_data_dir(data_dir)
    sid = COMMON.validate_slug(study_id, 'study_id')
    if method not in METHOD_MIN_SAMPLE:
        raise ValueError(f'Invalid method {method!r}; expected one of {sorted(METHOD_MIN_SAMPLE)}')
    if not source_file.is_file():
        raise ValueError(f'{source_file}: source file not found')

    studies_path = data_dir / 'research/studies.json'
    store = COMMON.load_json(studies_path)
    studies = store.setdefault('studies', {})
    study = studies.setdefault(sid, {
        'studyId': sid, 'title': title or sid, 'method': method,
        'minSampleBaseline': METHOD_MIN_SAMPLE[method], 'createdAt': COMMON.now_iso(), 'sources': {},
    })
    if study['method'] != method:
        raise ValueError(f'Study {sid} already registered with method {study["method"]!r}, cannot mix {method!r}')
    if title:
        study['title'] = title

    raw_bytes = source_file.read_bytes()
    file_hash = COMMON.sha256_bytes(raw_bytes)
    text = raw_bytes.decode('utf-8', errors='replace')

    if multi_participant:
        pids = _extract_csv_participants(text)
        if not pids:
            raise ValueError(f'{source_file}: --multi-participant CSV must include a participantId/respondentId column with values')
        primary_pid = 'MULTI'
    else:
        primary_pid = COMMON.validate_slug(participant_id, 'participant_id')
        pids = [primary_pid]

    safe_name = source_file.name
    existing = study['sources'].get(safe_name)
    if existing:
        if existing.get('sha256') != file_hash:
            raise ValueError(f'Source filename collision for {safe_name!r} with different content; rename file before ingesting')
        if existing.get('participantId') != primary_pid:
            raise ValueError(f'participant_reassignment_blocked: {safe_name!r} is already bound to {existing.get("participantId")!r}')

    # Anti-duplication: reject identical file content uploaded under a different participantId
    for other_name, meta in study['sources'].items():
        if other_name != safe_name and meta.get('sha256') == file_hash and meta.get('participantId') != primary_pid:
            raise ValueError(f'duplicate_source_content: {safe_name!r} has the exact sha256 as {other_name!r} (participant {meta.get("participantId")!r})')

    rel_path = Path('research') / sid / 'sources' / safe_name
    dest_path = data_dir / rel_path
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if not dest_path.is_file():
        shutil.copy2(source_file, dest_path)

    injection_hits = COMMON.scan_prompt_injection(text)
    record = {
        'sourceFile': safe_name, 'storedRelPath': rel_path.as_posix(),
        'participantId': primary_pid, 'participantIds': pids,
        'multiParticipant': multi_participant, 'sha256': file_hash,
        'ingestedAt': COMMON.now_iso(), 'untrustedDirectiveFlags': injection_hits,
    }
    study['sources'][safe_name] = record
    COMMON.atomic_write_json(studies_path, store)
    all_pids = {p for s in study['sources'].values() for p in (s.get('participantIds') or [s['participantId']])}
    return {'ingested': True, 'studyId': sid, 'method': method, 'source': record, 'totalUniqueParticipants': len(all_pids)}


def _resolve_source_path(data_dir: Path, meta: dict[str, Any]) -> Path:
    if meta.get('storedRelPath'):
        return data_dir / str(meta['storedRelPath'])
    return Path(str(meta.get('storedPath', '')))


def verify_synthesis(data_dir: Path, study_id: str, synthesis_path: Path) -> dict[str, Any]:
    COMMON.ensure_data_dir(data_dir)
    sid = COMMON.validate_slug(study_id, 'study_id')
    store = COMMON.load_json(data_dir / 'research/studies.json')
    study = store.get('studies', {}).get(sid)
    if not isinstance(study, dict):
        raise ValueError(f'Study {sid!r} not found; ingest raw source files first')

    synth = COMMON.load_json(synthesis_path)
    if not isinstance(synth, dict):
        raise ValueError(f'{synthesis_path}: expected JSON object')
    themes = synth.get('themes')
    if not isinstance(themes, list) or not themes:
        raise ValueError(f'{synthesis_path}: themes must be a non-empty list')

    sources: dict[str, dict[str, Any]] = study.get('sources', {})
    normalized_texts: dict[str, str] = {}
    directive_flags: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    for fname, meta in sources.items():
        spath = _resolve_source_path(data_dir, meta)
        if not spath.is_file():
            raise ValueError(f'Registered source missing on disk: {spath}')
        raw_bytes = spath.read_bytes()
        if COMMON.sha256_bytes(raw_bytes) != meta.get('sha256'):
            blockers.append({'code': 'source_tampered', 'sourceFile': fname, 'detail': f'Raw source {fname!r} changed on disk after ingest'})
        raw_text = raw_bytes.decode('utf-8', errors='replace')
        normalized_texts[fname] = COMMON.normalize_whitespace(raw_text).lower()
        live_flags = sorted(set(meta.get('untrustedDirectiveFlags', [])) | set(COMMON.scan_prompt_injection(raw_text)))
        for flag in live_flags:
            directive_flags.append({'sourceFile': fname, 'participantId': meta['participantId'], 'match': flag})

    total_participants = len({p for m in sources.values() for p in (m.get('participantIds') or [m['participantId']])})
    min_sample = int(study.get('minSampleBaseline', METHOD_MIN_SAMPLE.get(study['method'], 5)))
    if total_participants < min_sample:
        warnings.append({
            'code': 'low_sample_warning',
            'detail': f'Study {sid} ({study["method"]}) has {total_participants} unique participant(s), below baseline {min_sample}; treat findings as directional only.',
        })

    seen_theme_ids: set[str] = set()
    verified_themes: list[dict[str, Any]] = []
    for idx, theme in enumerate(themes, start=1):
        if not isinstance(theme, dict):
            blockers.append({'code': 'invalid_theme', 'detail': f'themes[{idx - 1}] must be an object'})
            continue
        tid = str(theme.get('themeId') or f'T-{idx:02d}').strip()
        if tid in seen_theme_ids:
            blockers.append({'code': 'duplicate_theme_id', 'themeId': tid, 'detail': f'Duplicate themeId {tid!r}'})
        seen_theme_ids.add(tid)
        title, obs, interp = str(theme.get('title', '')).strip(), str(theme.get('observation', '')).strip(), str(theme.get('interpretation', '')).strip()
        quotes = theme.get('quotes')

        if not title or not obs or not interp:
            blockers.append({'code': 'missing_observation_or_interpretation', 'themeId': tid, 'detail': f'Theme {tid} must separate non-empty title, observation, and interpretation'})
        elif VAGUE_QUANTIFIER_RE.search(obs) and not DIGIT_RE.search(obs):
            warnings.append({'code': 'vague_quantifier_warning', 'themeId': tid, 'detail': f'Theme {tid} observation uses vague quantifier without exact participant count'})

        if not isinstance(quotes, list) or not quotes:
            blockers.append({'code': 'missing_quotes', 'themeId': tid, 'detail': f'Theme {tid} must cite at least one raw quote'})
            continue

        verified_pids: set[str] = set()
        checked_quotes: list[dict[str, Any]] = []
        for q_idx, q in enumerate(quotes, start=1):
            if not isinstance(q, dict):
                blockers.append({'code': 'invalid_quote', 'themeId': tid, 'detail': f'{tid}.quotes[{q_idx - 1}] must be an object'})
                continue
            q_file, q_pid, q_text = str(q.get('sourceFile', '')).strip(), str(q.get('participantId', '')).strip(), str(q.get('text', '')).strip()
            if q_file not in sources:
                blockers.append({'code': 'unregistered_source', 'themeId': tid, 'sourceFile': q_file, 'detail': f'Unregistered sourceFile {q_file!r}'})
                checked_quotes.append({'participantId': q_pid, 'sourceFile': q_file, 'text': q_text, 'verified': False})
                continue
            allowed_pids = set(sources[q_file].get('participantIds') or [sources[q_file]['participantId']])
            if q_pid not in allowed_pids:
                blockers.append({'code': 'participant_source_mismatch', 'themeId': tid, 'sourceFile': q_file, 'detail': f'Quote claims participant {q_pid!r}, not registered for {q_file}'})
                checked_quotes.append({'participantId': q_pid, 'sourceFile': q_file, 'text': q_text, 'verified': False})
                continue
            needle = COMMON.normalize_whitespace(q_text).lower()
            if not _quote_matches(needle, normalized_texts[q_file]):
                blockers.append({'code': 'unverified_quote', 'themeId': tid, 'sourceFile': q_file, 'participantId': q_pid,
                                 'detail': f'Quote not found verbatim (>=12 chars & >=3 words or >=6 CJK chars) in {q_file}'})
                checked_quotes.append({'participantId': q_pid, 'sourceFile': q_file, 'text': q_text, 'verified': False})
                continue
            verified_pids.add(q_pid)
            checked_quotes.append({'participantId': q_pid, 'sourceFile': q_file, 'text': q_text, 'verified': True})

        actual = len(verified_pids)
        if 'claimedParticipantCount' not in theme or theme.get('claimedParticipantCount') is None:
            blockers.append({'code': 'missing_claimed_participant_count', 'themeId': tid, 'detail': f'Theme {tid} must explicitly declare integer claimedParticipantCount'})
        else:
            claimed = theme.get('claimedParticipantCount')
            if not isinstance(claimed, int) or isinstance(claimed, bool) or claimed != actual:
                blockers.append({'code': 'prevalence_mismatch', 'themeId': tid, 'claimed': claimed, 'verifiedUniqueParticipants': actual,
                                 'detail': f'Theme {tid} claims {claimed} participants, but verified unique participants = {actual}'})

        single_bias = actual < 2
        if single_bias:
            warnings.append({'code': 'single_participant_bias', 'themeId': tid, 'detail': f'Theme {tid} is backed by only {actual} unique participant; do not treat as consensus'})

        verified_themes.append({
            'themeId': tid, 'title': title, 'observation': obs, 'interpretation': interp,
            'verifiedUniqueParticipants': actual, 'totalStudyParticipants': total_participants,
            'prevalenceLabel': f'{actual}/{total_participants}',
            'prevalencePct': round((actual / total_participants) * 100.0, 1) if total_participants > 0 else 0.0,
            'singleParticipantBias': single_bias, 'quotes': checked_quotes,
        })

    return {
        'schemaVersion': '1.0.0', 'generatedAt': COMMON.now_iso(), 'asOf': str(synth.get('asOf') or COMMON.today_iso()),
        'studyId': sid, 'title': str(synth.get('title') or study.get('title') or sid), 'method': study['method'],
        'minSampleBaseline': min_sample, 'totalUniqueParticipants': total_participants,
        'lowSampleWarning': total_participants < min_sample, 'passed': len(blockers) == 0,
        'summary': {
            'themeCount': len(verified_themes),
            'verifiedQuoteCount': sum(1 for t in verified_themes for q in t['quotes'] if q['verified']),
            'unverifiedQuoteCount': sum(1 for b in blockers if b['code'] == 'unverified_quote'),
            'blockerCount': len(blockers), 'warningCount': len(warnings),
            'untrustedDirectiveFlagCount': len(directive_flags),
        },
        'blockers': blockers, 'warnings': warnings, 'untrustedDirectiveFlags': directive_flags,
        'themes': verified_themes, 'recommendations': synth.get('recommendations', []),
    }


def record_decision(data_dir: Path, study_id: str, theme_id: str, decision: str, spec_id: str = '', status: str = 'accepted') -> dict[str, Any]:
    COMMON.ensure_data_dir(data_dir)
    sid = COMMON.validate_slug(study_id, 'study_id')
    tid = COMMON.validate_slug(theme_id, 'theme_id')
    if status not in {'accepted', 'deferred', 'rejected'}:
        raise ValueError(f'Invalid status {status!r}; expected accepted|deferred|rejected')
    if not decision.strip():
        raise ValueError('Decision text must not be empty')
    if spec_id.strip():
        spec_id = COMMON.validate_slug(spec_id, 'spec_id')
    store = COMMON.load_json(data_dir / 'research/studies.json')
    if sid not in store.get('studies', {}):
        raise ValueError(f'Study {sid!r} is not registered; ingest raw sources first')
    rep_path = data_dir / f'reports/research-{sid}.json'
    if rep_path.is_file():
        rep = COMMON.load_json(rep_path)
        known_themes = {t.get('themeId') for t in rep.get('themes', []) if isinstance(t, dict)}
        if known_themes and tid not in known_themes:
            raise ValueError(f'Theme {tid!r} not found in verified report {rep_path.name} (known: {sorted(known_themes)})')
    entry = {'recordedAt': COMMON.now_iso(), 'studyId': sid, 'themeId': tid, 'decision': decision.strip(), 'specId': spec_id, 'status': status}
    COMMON.append_jsonl(data_dir / 'research/decisions.jsonl', entry)
    return entry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Quote-grounded user research ledger for product-design.')
    sub = parser.add_subparsers(dest='cmd', required=True)
    p_ing = sub.add_parser('ingest', help='Ingest a raw interview/test/survey source file (untrusted data).')
    p_ing.add_argument('data_dir')
    p_ing.add_argument('--study', required=True)
    p_ing.add_argument('--method', required=True, choices=sorted(METHOD_MIN_SAMPLE))
    p_ing.add_argument('--participant', default='')
    p_ing.add_argument('--multi-participant', action='store_true', help='Parse participantId/respondentId column from multi-respondent CSV')
    p_ing.add_argument('--file', required=True)
    p_ing.add_argument('--title')

    p_ver = sub.add_parser('verify-synthesis', help='Verify synthesis quotes and deduplicated prevalence against raw sources.')
    p_ver.add_argument('data_dir')
    p_ver.add_argument('--study', required=True)
    p_ver.add_argument('--synthesis', required=True)
    p_ver.add_argument('--out')

    p_dec = sub.add_parser('record-decision', help='Link a verified research theme to a design decision and specId.')
    p_dec.add_argument('data_dir')
    p_dec.add_argument('--study', required=True)
    p_dec.add_argument('--theme', required=True)
    p_dec.add_argument('--decision', required=True)
    p_dec.add_argument('--spec-id', default='')
    p_dec.add_argument('--status', default='accepted', choices=['accepted', 'deferred', 'rejected'])

    args = parser.parse_args(argv)
    try:
        data_dir = Path(args.data_dir)
        if args.cmd == 'ingest':
            if not args.multi_participant and not args.participant.strip():
                raise ValueError('--participant is required unless --multi-participant is set')
            res = ingest_source(data_dir, args.study, args.method, args.participant, Path(args.file), args.title, args.multi_participant)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0
        if args.cmd == 'verify-synthesis':
            sid = COMMON.validate_slug(args.study, 'study_id')
            report = verify_synthesis(data_dir, sid, Path(args.synthesis))
            out_path = Path(args.out) if args.out else (data_dir / f'reports/research-{sid}.json')
            COMMON.atomic_write_json(out_path, report)
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return 0 if report['passed'] else 2
        res = record_decision(data_dir, args.study, args.theme, args.decision, args.spec_id, args.status)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
