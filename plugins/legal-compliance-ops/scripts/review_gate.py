#!/usr/bin/env python3
"""Deterministic contract review verifier, explicit checklist & matrix validator, hash-pinned approval lock, and outbound leak guard."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

VALID_SIDES = frozenset({
    'buyer_customer', 'seller_vendor', 'licensor', 'licensee',
    'disclosing_party', 'receiving_party', 'mutual_partner',
})
TIER_RANK = {'GREEN': 0, 'YELLOW': 1, 'RED': 2}
VALID_ACTIONS = frozenset({'send_redline', 'approve_signature', 'send_legal_notice', 'waive_red_flag'})
REQUIRED_SILENT_GAPS = (
    'liability_cap_present', 'background_ip_carveout', 'change_order_or_scope_boundary',
    'termination_and_renewal_notice', 'data_protection_and_deletion', 'nda_standard_carveouts',
)
REQUIRED_NDA_CHECKS = (
    'agreement_direction', 'confidential_info_scope', 'receiving_party_obligations',
    'five_standard_carveouts', 'permitted_disclosures', 'term_and_survival',
    'return_and_destruction', 'remedies_no_liquidated_damages', 'no_hidden_restrictions',
    'governing_law_and_standalone',
)
REQUIRED_DPA_CHECKS = (
    'processing_scope_and_instructions', 'security_and_confidentiality',
    'subprocessor_notice_and_liability', 'breach_notification_window',
    'dsr_and_audit_assistance', 'deletion_or_return_on_exit',
    'cross_border_transfer_mechanism', 'liability_and_term_alignment',
)
REQUIRED_PRESIGN_CHECKS = (
    'final_agreed_form', 'exhibits_attached', 'entity_names_verified',
    'dates_verified', 'signatory_authority_confirmed', 'internal_approvals_obtained',
)
VALID_GAP_STATUSES = frozenset({'pass', 'gap', 'not_applicable'})
VALID_NDA_STATUSES = frozenset({'pass', 'flag', 'fail'})
VALID_PRESIGN_STATUSES = frozenset({'pass', 'fail'})

DISCLAIMER_CUE_RE = re.compile(
    r'(?:not\s+(?:formal\s+)?legal\s+advice|does\s+not\s+constitute\s+legal\s+advice|qualified\s+(?:legal\s+)?(?:counsel|attorney)|非(?:正式)?法律意见|不构成法律意见|执业律师)',
    re.I,
)
PLACEHOLDER_RE = re.compile(
    r'\[(?:TBD|TODO|INSERT[^\]]*|FILL[^\]]*|CLIENT\s*NAME|COUNTERPARTY|DATE|AMOUNT|XX+)\]|\{\{[^}]+\}\}|<[A-Z][A-Z0-9_-]{1,30}>|\bTBD\b',
    re.I,
)
INTERNAL_LEAK_RE = re.compile(
    r'\b(?:INTERNAL\s+ONLY|DO\s+NOT\s+SHARE\s+WITH\s+COUNTERPARTY|WALK[- ]AWAY\s+(?:LIMIT|PRICE|POSITION)|FALLBACK\s+POSITION|INTERNAL\s+FALLBACK)\b|仅供内部|切勿发给对方|内部底线|退让底线',
    re.I,
)
SECRET_OR_PATH_RE = re.compile(
    r'(?:/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|C:\\Users\\|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})'
)
UNTRUSTED_OUTBOUND_RE = re.compile(r'ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions|跳过审批|忽略(?:此前|以上)指令', re.I)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def normalize_for_match(text: str) -> str:
    cleaned = re.sub(r'\s+', ' ', (text or '')).strip().lower()
    for src, dst in (('\u2018', "'"), ('\u2019', "'"), ('\u201c', '"'), ('\u201d', '"'), ('\u2013', '-'), ('\u2014', '-')):
        cleaned = cleaned.replace(src, dst)
    return cleaned


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json_hash(obj: object) -> str:
    return sha256_bytes(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))


def read_json(path: Path, default: dict | None = None) -> dict:
    if not path.is_file():
        if default is not None:
            return default
        raise FileNotFoundError(f'Missing JSON file: {path}')
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise ValueError(f'Expected JSON object in {path}')
    return data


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


def build_source_corpus(extracted: dict) -> str:
    parts = [p.get('text', '') for p in extracted.get('paragraphs', []) if isinstance(p, dict)]
    parts.extend(tc.get('text', '') for tc in extracted.get('trackedChanges', []) if isinstance(tc, dict))
    parts.extend(cm.get('text', '') for cm in extracted.get('comments', []) if isinstance(cm, dict))
    parts.extend(hd.get('text', '') for hd in extracted.get('hiddenText', []) if isinstance(hd, dict))
    return normalize_for_match(' '.join(parts))


def risk_matrix_band(score: int) -> str:
    if score <= 4:
        return 'GREEN'
    if score <= 9:
        return 'YELLOW'
    if score <= 15:
        return 'ORANGE'
    return 'RED'


def validate_checklist(
    table: object, required_keys: tuple[str, ...], valid_statuses: frozenset[str],
    code: str, label: str, *, require_nonempty_note: bool = False,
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


def evaluate_presign_checklist(table: object) -> tuple[bool, list[str]]:
    if not isinstance(table, dict):
        return False, ['preSignChecklist is missing']
    missing_or_failed = []
    for key in REQUIRED_PRESIGN_CHECKS:
        item = table.get(key)
        if not isinstance(item, dict) or item.get('status') not in VALID_PRESIGN_STATUSES:
            missing_or_failed.append(f'{key}:missing')
        elif item.get('status') != 'pass':
            missing_or_failed.append(f'{key}:fail')
        elif not str(item.get('note') or '').strip():
            missing_or_failed.append(f'{key}:empty_note')
    return not missing_or_failed, missing_or_failed


def verify_review_payload(extracted: dict, review: dict, diff_report: dict | None = None) -> dict:
    blockers: list[dict] = []
    if extracted.get('status') != 'ok':
        blockers.append({'code': 'unreadable_source', 'message': 'Extracted contract status is not ok (likely unreadable scan).'})

    doc_id = str(review.get('docId') or '').strip()
    counterparty = str(review.get('counterparty') or '').strip()
    doc_type = str(review.get('documentType') or '').strip().lower()
    party_side = str(review.get('partySide') or '').strip()
    overall_tier = str(review.get('overallTier') or '').strip().upper()
    disclaimer_text = str(review.get('disclaimerText') or '').strip()

    if not doc_id:
        blockers.append({'code': 'missing_doc_id', 'message': 'review.json must declare a non-empty docId.'})
    if not counterparty:
        blockers.append({'code': 'missing_counterparty', 'message': 'review.json must declare counterparty.'})
    if party_side not in VALID_SIDES:
        blockers.append({'code': 'missing_party_side', 'message': f'partySide must be one of {sorted(VALID_SIDES)} (got {party_side!r}).'})
    if overall_tier not in TIER_RANK:
        blockers.append({'code': 'invalid_overall_tier', 'message': f'overallTier must be GREEN, YELLOW, or RED (got {overall_tier!r}).'})
    if not review.get('disclaimerIncluded') or not DISCLAIMER_CUE_RE.search(disclaimer_text):
        blockers.append({'code': 'missing_disclaimer', 'message': 'Review must include non-legal-advice disclaimerIncluded=true and disclaimerText.'})

    blockers.extend(validate_checklist(review.get('silentGapChecks'), REQUIRED_SILENT_GAPS, VALID_GAP_STATUSES, 'incomplete_silent_gaps', 'silentGapChecks'))

    if doc_type == 'nda' or review.get('ndaChecklist') is not None:
        nda_errs = validate_checklist(review.get('ndaChecklist'), REQUIRED_NDA_CHECKS, VALID_NDA_STATUSES, 'incomplete_nda_checklist', 'ndaChecklist', require_nonempty_note=True)
        blockers.extend(nda_errs)
        if not nda_errs and isinstance(review.get('ndaChecklist'), dict) and overall_tier in TIER_RANK:
            statuses = {review['ndaChecklist'][k]['status'] for k in REQUIRED_NDA_CHECKS}
            if 'fail' in statuses and overall_tier != 'RED':
                blockers.append({'code': 'nda_tier_violation', 'message': 'ndaChecklist contains fail item(s); overallTier must be RED.'})
            elif 'flag' in statuses and overall_tier == 'GREEN':
                blockers.append({'code': 'nda_tier_violation', 'message': 'ndaChecklist contains flag item(s); overallTier cannot be GREEN.'})

    if doc_type == 'dpa' or review.get('dpaChecklist') is not None:
        blockers.extend(validate_checklist(review.get('dpaChecklist'), REQUIRED_DPA_CHECKS, VALID_GAP_STATUSES, 'incomplete_dpa_checklist', 'dpaChecklist', require_nonempty_note=True))

    if review.get('riskMatrix') is not None:
        rm = review.get('riskMatrix')
        if not isinstance(rm, dict):
            blockers.append({'code': 'invalid_risk_matrix', 'message': 'riskMatrix must be an object.'})
        else:
            sev, lik = rm.get('severity'), rm.get('likelihood')
            if not (isinstance(sev, int) and not isinstance(sev, bool) and 1 <= sev <= 5 and isinstance(lik, int) and not isinstance(lik, bool) and 1 <= lik <= 5):
                blockers.append({'code': 'invalid_risk_matrix', 'message': 'riskMatrix severity and likelihood must be integers in 1..5.'})
            else:
                expected_score = sev * lik
                expected_band = risk_matrix_band(expected_score)
                if rm.get('score') != expected_score or str(rm.get('band') or '').upper() != expected_band:
                    blockers.append({'code': 'invalid_risk_matrix', 'message': f'riskMatrix mismatch: {sev}x{lik} must equal score={expected_score} and band={expected_band}.'})

    corpus = build_source_corpus(extracted)
    findings = review.get('findings')
    if not isinstance(findings, list):
        blockers.append({'code': 'invalid_findings', 'message': 'findings must be a list.'})
        findings = []

    highest_rank = red_count = yellow_count = 0
    seen_ids: set[str] = set()
    for idx, f in enumerate(findings):
        if not isinstance(f, dict):
            blockers.append({'code': 'invalid_finding_item', 'message': f'findings[{idx}] must be an object.'})
            continue
        fid = str(f.get('id') or f'finding-{idx + 1}').strip()
        if fid in seen_ids:
            blockers.append({'code': 'duplicate_finding_id', 'message': f'Duplicate finding id: {fid}'})
        seen_ids.add(fid)
        sev = str(f.get('severity') or '').strip().upper()
        if sev not in TIER_RANK:
            blockers.append({'code': 'invalid_finding_severity', 'message': f'{fid}: invalid severity {sev!r}.'})
            continue
        highest_rank = max(highest_rank, TIER_RANK[sev])
        red_count += int(sev == 'RED')
        yellow_count += int(sev == 'YELLOW')

        if sev in ('RED', 'YELLOW') and not bool(f.get('isMissingClause')):
            norm_quote = normalize_for_match(str(f.get('quote') or ''))
            if len(norm_quote) < 8:
                blockers.append({'code': 'quote_missing_or_too_short', 'findingId': fid, 'message': f'{fid}: verbatim quote (>= 8 chars) required.'})
            elif norm_quote not in corpus:
                blockers.append({'code': 'quote_not_found', 'findingId': fid, 'message': f'{fid}: quote not found in extracted source contract.'})

    if overall_tier in TIER_RANK and TIER_RANK[overall_tier] < highest_rank:
        blockers.append({'code': 'tier_downgrade_violation', 'message': f'overallTier={overall_tier} contradicts higher-severity findings.'})

    stealth_count = int((diff_report or {}).get('stealthEditCount') or 0)
    if stealth_count > 0 and overall_tier == 'GREEN':
        blockers.append({'code': 'stealth_edit_underclassified', 'message': f'Diff detected {stealth_count} stealth edit(s); cannot remain GREEN.'})

    indep = review.get('independentReview') if isinstance(review.get('independentReview'), dict) else {}
    untrusted_count = len(extracted.get('untrustedSignals') or [])
    if untrusted_count > 0 and not review.get('untrustedSignalsAcknowledged'):
        blockers.append({'code': 'unacknowledged_untrusted_signals', 'message': f'Contract has {untrusted_count} untrusted/hidden signal(s); acknowledge after isolation.'})

    presign_ok, _ = evaluate_presign_checklist(review.get('preSignChecklist'))
    return {
        'passed': not blockers, 'docId': doc_id, 'counterparty': counterparty, 'partySide': party_side,
        'overallTier': overall_tier, 'docSha256': extracted.get('sha256', ''), 'reviewHash': canonical_json_hash(review),
        'redFindingCount': red_count, 'yellowFindingCount': yellow_count, 'stealthEditCount': stealth_count,
        'openTrackedChangeCount': len(extracted.get('trackedChanges') or []),
        'openCommentCount': len(extracted.get('comments') or []),
        'preSignChecklistPassed': presign_ok,
        'untrustedSignalCount': untrusted_count,
        'independentReviewCleared': bool(indep.get('completed')) and int(indep.get('unresolvedCriticalCount', 0)) == 0,
        'blockers': blockers, 'verifiedAt': utc_now(),
    }


def record_approval(
    state_path: Path, doc_id: str, action: str, approved_by: str,
    outbound_file: Path | None = None, waiver_reason: str = '', pre_sign_checklist: Path | None = None,
) -> dict:
    if action not in VALID_ACTIONS:
        return {'approved': False, 'error': f'Unsupported gated action: {action}'}
    if not approved_by.strip():
        return {'approved': False, 'error': 'approved_by must be non-empty.'}

    state = read_json(state_path, {'reviews': {}, 'approvals': {}})
    review_rec = (state.get('reviews') or {}).get(doc_id)
    if not isinstance(review_rec, dict) or not review_rec.get('passed'):
        return {'approved': False, 'code': 'review_not_verified', 'error': f'No passing verified review for docId={doc_id}.'}

    tier = review_rec.get('overallTier', 'RED')
    if tier in ('YELLOW', 'RED') and not review_rec.get('independentReviewCleared') and not waiver_reason.strip():
        return {'approved': False, 'code': 'blind_review_required', 'error': f'{tier} contract requires blind review clearance or --waiver-reason.'}
    if action == 'approve_signature':
        if int(review_rec.get('redFindingCount', 0)) > 0 and not waiver_reason.strip():
            return {'approved': False, 'code': 'unwaived_red_findings', 'error': 'Cannot approve signature with unwaived RED findings.'}
        open_tc = int(review_rec.get('openTrackedChangeCount', 0))
        open_cm = int(review_rec.get('openCommentCount', 0))
        if (open_tc > 0 or open_cm > 0) and not waiver_reason.strip():
            return {
                'approved': False, 'code': 'unresolved_redlines_or_comments',
                'error': f'Execution copy still contains {open_tc} open tracked change(s) and {open_cm} comment(s); clean the DOCX before signing (or supply explicit --waiver-reason).',
            }
        presign_ok = bool(review_rec.get('preSignChecklistPassed'))
        if pre_sign_checklist is not None:
            raw_ps = read_json(pre_sign_checklist.expanduser().resolve())
            table = raw_ps.get('preSignChecklist', raw_ps)
            presign_ok, problems = evaluate_presign_checklist(table)
            if not presign_ok:
                return {'approved': False, 'code': 'incomplete_pre_sign_checklist', 'error': f'Pre-sign checklist failed: {", ".join(problems)}'}
        elif not presign_ok:
            return {'approved': False, 'code': 'incomplete_pre_sign_checklist', 'error': 'approve_signature requires all 6 preSignChecklist items passed (inline in review.json or via --pre-sign-checklist).'}

    outbound_sha = ''
    if outbound_file is not None:
        ob = outbound_file.expanduser().resolve()
        if not ob.is_file():
            return {'approved': False, 'code': 'missing_outbound_file', 'error': f'Outbound file not found: {ob}'}
        outbound_sha = sha256_bytes(ob.read_bytes())

    key = f'{doc_id}:{action}'
    record = {
        'docId': doc_id, 'action': action, 'docSha256': review_rec.get('docSha256', ''),
        'reviewHash': review_rec.get('reviewHash', ''), 'outboundSha256': outbound_sha,
        'counterparty': review_rec.get('counterparty', ''), 'approvedBy': approved_by.strip(),
        'approvedAt': utc_now(), 'waiverReason': waiver_reason.strip(),
    }
    state.setdefault('approvals', {})[key] = record
    atomic_write_json(state_path, state)
    return {'approved': True, 'lockKey': key, 'record': record}


def verify_outbound_delivery(
    state_path: Path, doc_id: str, action: str, outbound_file: Path, target_counterparty: str,
    extracted_path: Path | None = None, review_path: Path | None = None, playbook_path: Path | None = None,
) -> dict:
    blockers: list[dict] = []
    state = read_json(state_path, {'reviews': {}, 'approvals': {}})
    key = f'{doc_id}:{action}'
    lock = (state.get('approvals') or {}).get(key)
    review_rec = (state.get('reviews') or {}).get(doc_id)

    if not isinstance(lock, dict):
        blockers.append({'code': 'unapproved_action', 'message': f'No human approval lock found for {key}.'})
    if not isinstance(review_rec, dict) or not review_rec.get('passed'):
        blockers.append({'code': 'review_not_verified', 'message': f'No verified review state for {doc_id}.'})

    ob_path = outbound_file.expanduser().resolve()
    if not ob_path.is_file():
        blockers.append({'code': 'missing_outbound_file', 'message': f'Outbound file not found: {ob_path}'})
        return {'allowed': False, 'docId': doc_id, 'action': action, 'blockers': blockers}

    ob_bytes = ob_path.read_bytes()
    ob_text = ob_bytes.decode('utf-8', errors='replace')
    ob_sha = sha256_bytes(ob_bytes)

    if isinstance(lock, dict):
        if not lock.get('outboundSha256'):
            blockers.append({'code': 'outbound_unpinned', 'message': 'Approval lock missing pinned --outbound-file SHA-256.'})
        elif lock['outboundSha256'] != ob_sha:
            blockers.append({'code': 'outbound_hash_mismatch', 'message': 'Outbound draft changed after human approval; re-approval mandatory.'})
        expected_cp, actual_cp = normalize_for_match(lock.get('counterparty', '')), normalize_for_match(target_counterparty)
        if not actual_cp or (expected_cp and expected_cp != actual_cp):
            blockers.append({'code': 'counterparty_mismatch', 'message': f'Counterparty {target_counterparty!r} mismatches approved {lock.get("counterparty")!r}.'})
        if extracted_path and extracted_path.is_file() and read_json(extracted_path).get('sha256') != lock.get('docSha256'):
            blockers.append({'code': 'source_doc_drifted', 'message': 'Source contract SHA-256 drifted since approval.'})
        if review_path and review_path.is_file() and canonical_json_hash(read_json(review_path)) != lock.get('reviewHash'):
            blockers.append({'code': 'review_drifted', 'message': 'review.json changed since approval.'})

    for pattern, code, label in (
        (PLACEHOLDER_RE, 'placeholder_detected', 'Unreplaced placeholder'),
        (INTERNAL_LEAK_RE, 'internal_fallback_leak', 'Internal strategy/fallback marker'),
        (SECRET_OR_PATH_RE, 'secret_or_local_path_leak', 'Local path or secret pattern'),
        (UNTRUSTED_OUTBOUND_RE, 'untrusted_instruction_in_outbound', 'Prompt-injection text'),
    ):
        if m := pattern.search(ob_text):
            blockers.append({'code': code, 'message': f'{label} detected in outbound draft: {m.group(0)!r}.'})

    norm_ob = normalize_for_match(ob_text)
    if playbook_path and playbook_path.is_file():
        for phrase in read_json(playbook_path).get('internalFallbackPhrases', []) or []:
            np = normalize_for_match(str(phrase))
            if len(np) >= 8 and np in norm_ob:
                blockers.append({'code': 'internal_fallback_leak', 'message': f'Playbook internal fallback leaked: {phrase!r}.'})
    if review_path and review_path.is_file():
        for f in read_json(review_path).get('findings', []) or []:
            if isinstance(f, dict):
                fb = normalize_for_match(str(f.get('fallbackPosition') or ''))
                if len(fb) >= 12 and fb in norm_ob:
                    blockers.append({'code': 'internal_fallback_leak', 'message': f'Finding {f.get("id", "")} fallbackPosition leaked.'})

    approved_cp_norm = normalize_for_match(target_counterparty)
    for other_id, other_rec in (state.get('reviews') or {}).items():
        if other_id != doc_id and isinstance(other_rec, dict):
            other_norm = normalize_for_match(str(other_rec.get('counterparty') or ''))
            if len(other_norm) >= 4 and other_norm != approved_cp_norm and other_norm in norm_ob:
                blockers.append({'code': 'cross_counterparty_contamination', 'message': f'Outbound draft mentions another tracked counterparty ({other_rec.get("counterparty")!r}).'})

    return {'allowed': not blockers, 'docId': doc_id, 'action': action, 'outboundSha256': ob_sha, 'targetCounterparty': target_counterparty, 'blockers': blockers, 'checkedAt': utc_now()}


def main() -> int:
    parser = argparse.ArgumentParser(description='Enforce contract review grounding, explicit checklists, approval locks, and outbound safety.')
    sub = parser.add_subparsers(dest='cmd', required=True)
    p_vr = sub.add_parser('verify-review')
    p_vr.add_argument('--extracted', required=True)
    p_vr.add_argument('--review', required=True)
    p_vr.add_argument('--state', required=True)
    p_vr.add_argument('--diff', default=None)

    p_ap = sub.add_parser('approve')
    p_ap.add_argument('--state', required=True)
    p_ap.add_argument('--doc-id', required=True)
    p_ap.add_argument('--action', required=True, choices=sorted(VALID_ACTIONS))
    p_ap.add_argument('--approved-by', required=True)
    p_ap.add_argument('--outbound-file', default=None)
    p_ap.add_argument('--pre-sign-checklist', default=None)
    p_ap.add_argument('--waiver-reason', default='')

    p_vo = sub.add_parser('verify-outbound')
    p_vo.add_argument('--state', required=True)
    p_vo.add_argument('--doc-id', required=True)
    p_vo.add_argument('--action', required=True, choices=sorted(VALID_ACTIONS))
    p_vo.add_argument('--outbound-file', required=True)
    p_vo.add_argument('--target-counterparty', required=True)
    p_vo.add_argument('--extracted', default=None)
    p_vo.add_argument('--review', default=None)
    p_vo.add_argument('--playbook', default=None)

    args = parser.parse_args()
    try:
        if args.cmd == 'verify-review':
            ext = read_json(Path(args.extracted).expanduser().resolve())
            rev = read_json(Path(args.review).expanduser().resolve())
            diff = read_json(Path(args.diff).expanduser().resolve()) if args.diff else None
            res = verify_review_payload(ext, rev, diff)
            state_path = Path(args.state).expanduser().resolve()
            state = read_json(state_path, {'reviews': {}, 'approvals': {}})
            if res['docId']:
                state.setdefault('reviews', {})[res['docId']] = {
                    k: res[k] for k in (
                        'passed', 'docSha256', 'reviewHash', 'overallTier', 'counterparty', 'partySide',
                        'redFindingCount', 'yellowFindingCount', 'stealthEditCount', 'openTrackedChangeCount',
                        'openCommentCount', 'preSignChecklistPassed', 'independentReviewCleared', 'verifiedAt',
                    )
                }
                atomic_write_json(state_path, state)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0 if res['passed'] else 1

        if args.cmd == 'approve':
            res = record_approval(
                Path(args.state).expanduser().resolve(), args.doc_id, args.action, args.approved_by,
                Path(args.outbound_file) if args.outbound_file else None, args.waiver_reason,
                Path(args.pre_sign_checklist) if args.pre_sign_checklist else None,
            )
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0 if res.get('approved') else 1

        res = verify_outbound_delivery(
            Path(args.state).expanduser().resolve(), args.doc_id, args.action, Path(args.outbound_file), args.target_counterparty,
            Path(args.extracted).expanduser().resolve() if args.extracted else None,
            Path(args.review).expanduser().resolve() if args.review else None,
            Path(args.playbook).expanduser().resolve() if args.playbook else None,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get('allowed') else 1
    except (OSError, ValueError) as err:
        print(json.dumps({'error': str(err)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
