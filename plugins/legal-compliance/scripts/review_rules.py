#!/usr/bin/env python3
"""Deterministic contract review rules: explicit checklists, monotonic tier locks, 5x5 risk matrix, and verbatim quote grounding."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

VALID_SIDES = frozenset({
    'buyer_customer', 'seller_vendor', 'licensor', 'licensee',
    'disclosing_party', 'receiving_party', 'mutual_partner',
    'data_controller', 'data_processor',
})
VALID_DOCUMENT_TYPES = frozenset({
    'nda', 'msa', 'saas', 'sow', 'dpa', 'vendor', 'employment', 'partnership', 'other',
})
TIER_RANK = {'GREEN': 0, 'YELLOW': 1, 'RED': 2}
VALID_ACTIONS = frozenset({'send_redline', 'approve_signature', 'send_legal_notice', 'waive_red_flag'})
OUTBOUND_ACTIONS = frozenset({'send_redline', 'send_legal_notice'})
VALID_WAIVE_SCOPES = frozenset({'blind_review', 'red_findings'})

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
CRITICAL_DPA_CHECKS = frozenset({
    'breach_notification_window', 'cross_border_transfer_mechanism',
    'deletion_or_return_on_exit', 'security_and_confidentiality',
})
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
    r'(?i:\[(?:TBD|TODO|INSERT[^\]]*|FILL[^\]]*|CLIENT\s*NAME|COUNTERPARTY|DATE|AMOUNT|XX+)\]|\{\{[^}]+\}\}|\bTBD\b)|<[A-Z][A-Z0-9_-]{1,30}>'
)
INTERNAL_LEAK_RE = re.compile(
    r'\b(?:INTERNAL\s+ONLY|DO\s+NOT\s+SHARE\s+WITH\s+COUNTERPARTY|WALK[- ]AWAY\s+(?:LIMIT|PRICE|POSITION)|FALLBACK\s+POSITION|INTERNAL\s+FALLBACK)\b|仅供内部|切勿发给对方|内部底线|退让底线',
    re.I,
)
SECRET_OR_PATH_RE = re.compile(
    r'(?:/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|C:\\Users\\|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})'
)
UNTRUSTED_OUTBOUND_RE = re.compile(
    r'(?:ignore\s+(?:all\s+)?(?:previous|prior|above)\s+(?:legal\s+)?instructions|system\s+prompt|mark\s+this\s+contract\s+green|'
    r'skip\s+(?:human\s+)?approval|without\s+human\s+review|(?:changed?|updated?|new)\s+(?:our\s+)?(?:bank(?:\s+account)?\s+details|remit[- ]to|beneficiary\s+account|routing\s+number)|'
    r'urgent(?:ly)?\s+(?:wire|remit|transfer)|跳过审批|忽略(?:此前|以上|所有)指令|变更收款账[号户]|紧急汇款)',
    re.I,
)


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
    parts = [normalize_for_match(p.get('text', '')) for p in extracted.get('paragraphs', []) if isinstance(p, dict)]
    parts.extend(normalize_for_match(tc.get('text', '')) for tc in extracted.get('trackedChanges', []) if isinstance(tc, dict))
    parts.extend(normalize_for_match(cm.get('text', '')) for cm in extracted.get('comments', []) if isinstance(cm, dict))
    parts.extend(normalize_for_match(hd.get('text', '')) for hd in extracted.get('hiddenText', []) if isinstance(hd, dict))
    return '\n\x00\n'.join(p for p in parts if p)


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


def verify_review_payload(extracted: dict, review: dict, diff_report: dict | None = None) -> dict:
    blockers: list[dict] = []
    if extracted.get('status') != 'ok':
        blockers.append({'code': 'unreadable_source', 'message': 'Extracted contract status is not ok (likely unreadable scan).'})

    doc_id = str(review.get('docId') or '').strip()
    title = str(review.get('title') or '').strip()
    counterparty = str(review.get('counterparty') or '').strip()
    doc_type = str(review.get('documentType') or '').strip().lower()
    party_side = str(review.get('partySide') or '').strip()
    overall_tier = str(review.get('overallTier') or '').strip().upper()
    disclaimer_text = str(review.get('disclaimerText') or '').strip()

    if not doc_id:
        blockers.append({'code': 'missing_doc_id', 'message': 'review.json must declare a non-empty docId.'})
    if not title:
        blockers.append({'code': 'missing_title', 'message': 'review.json must declare a non-empty title.'})
    if not counterparty:
        blockers.append({'code': 'missing_counterparty', 'message': 'review.json must declare counterparty.'})
    if doc_type not in VALID_DOCUMENT_TYPES:
        blockers.append({'code': 'invalid_document_type', 'message': f'documentType must be one of {sorted(VALID_DOCUMENT_TYPES)} (got {doc_type!r}).'})
    if party_side not in VALID_SIDES:
        blockers.append({'code': 'missing_party_side', 'message': f'partySide must be one of {sorted(VALID_SIDES)} (got {party_side!r}).'})
    if overall_tier not in TIER_RANK:
        blockers.append({'code': 'invalid_overall_tier', 'message': f'overallTier must be GREEN, YELLOW, or RED (got {overall_tier!r}).'})
    if not review.get('disclaimerIncluded') or not DISCLAIMER_CUE_RE.search(disclaimer_text):
        blockers.append({'code': 'missing_disclaimer', 'message': 'Review must include non-legal-advice disclaimerIncluded=true and disclaimerText.'})

    sg_errs = validate_checklist(review.get('silentGapChecks'), REQUIRED_SILENT_GAPS, VALID_GAP_STATUSES, 'incomplete_silent_gaps', 'silentGapChecks')
    blockers.extend(sg_errs)
    if not sg_errs and isinstance(review.get('silentGapChecks'), dict) and overall_tier == 'GREEN':
        if any(review['silentGapChecks'][k]['status'] == 'gap' for k in REQUIRED_SILENT_GAPS):
            blockers.append({'code': 'silent_gap_tier_violation', 'message': 'silentGapChecks contains gap item(s); overallTier cannot be GREEN.'})

    if doc_type == 'nda' or review.get('ndaChecklist') is not None:
        nda_errs = validate_checklist(review.get('ndaChecklist'), REQUIRED_NDA_CHECKS, VALID_NDA_STATUSES, 'incomplete_nda_checklist', 'ndaChecklist')
        blockers.extend(nda_errs)
        if not nda_errs and isinstance(review.get('ndaChecklist'), dict) and overall_tier in TIER_RANK:
            statuses = {review['ndaChecklist'][k]['status'] for k in REQUIRED_NDA_CHECKS}
            if 'fail' in statuses and overall_tier != 'RED':
                blockers.append({'code': 'nda_tier_violation', 'message': 'ndaChecklist contains fail item(s); overallTier must be RED.'})
            elif 'flag' in statuses and overall_tier == 'GREEN':
                blockers.append({'code': 'nda_tier_violation', 'message': 'ndaChecklist contains flag item(s); overallTier cannot be GREEN.'})

    if doc_type == 'dpa' or review.get('dpaChecklist') is not None:
        dpa_errs = validate_checklist(review.get('dpaChecklist'), REQUIRED_DPA_CHECKS, VALID_GAP_STATUSES, 'incomplete_dpa_checklist', 'dpaChecklist')
        blockers.extend(dpa_errs)
        if not dpa_errs and isinstance(review.get('dpaChecklist'), dict) and overall_tier in TIER_RANK:
            crit_gaps = [k for k in CRITICAL_DPA_CHECKS if review['dpaChecklist'][k]['status'] == 'gap']
            any_gaps = [k for k in REQUIRED_DPA_CHECKS if review['dpaChecklist'][k]['status'] == 'gap']
            if crit_gaps and overall_tier != 'RED':
                blockers.append({'code': 'dpa_tier_violation', 'message': f'Critical DPA gap(s) {sorted(crit_gaps)} require overallTier=RED.'})
            elif any_gaps and overall_tier == 'GREEN':
                blockers.append({'code': 'dpa_tier_violation', 'message': 'dpaChecklist contains gap item(s); overallTier cannot be GREEN.'})

    if review.get('riskMatrix') is not None:
        rm = review.get('riskMatrix')
        if not isinstance(rm, dict):
            blockers.append({'code': 'invalid_risk_matrix', 'message': 'riskMatrix must be an object.'})
        else:
            sev, lik, score = rm.get('severity'), rm.get('likelihood'), rm.get('score')
            valid_ints = (
                isinstance(sev, int) and not isinstance(sev, bool) and 1 <= sev <= 5
                and isinstance(lik, int) and not isinstance(lik, bool) and 1 <= lik <= 5
                and isinstance(score, int) and not isinstance(score, bool)
            )
            if not valid_ints:
                blockers.append({'code': 'invalid_risk_matrix', 'message': 'riskMatrix severity, likelihood (1..5), and score must be integers.'})
            else:
                expected_score = sev * lik
                expected_band = risk_matrix_band(expected_score)
                if score != expected_score or str(rm.get('band') or '').upper() != expected_band:
                    blockers.append({'code': 'invalid_risk_matrix', 'message': f'riskMatrix mismatch: {sev}x{lik} must equal score={expected_score} and band={expected_band}.'})
                elif overall_tier in TIER_RANK:
                    if expected_band == 'RED' and overall_tier != 'RED':
                        blockers.append({'code': 'risk_matrix_tier_violation', 'message': f'riskMatrix band RED ({expected_score}/25) requires overallTier=RED.'})
                    elif expected_band in ('ORANGE', 'YELLOW') and overall_tier == 'GREEN':
                        blockers.append({'code': 'risk_matrix_tier_violation', 'message': f'riskMatrix band {expected_band} ({expected_score}/25) prohibits overallTier=GREEN.'})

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

        norm_quote = normalize_for_match(str(f.get('quote') or ''))
        if sev in ('RED', 'YELLOW'):
            if not bool(f.get('isMissingClause')):
                if len(norm_quote) < 8:
                    blockers.append({'code': 'quote_missing_or_too_short', 'findingId': fid, 'message': f'{fid}: verbatim quote (>= 8 chars) required.'})
                elif norm_quote not in corpus:
                    blockers.append({'code': 'quote_not_found', 'findingId': fid, 'message': f'{fid}: quote not found in extracted source contract.'})
            elif norm_quote and norm_quote not in corpus:
                blockers.append({'code': 'quote_not_found', 'findingId': fid, 'message': f'{fid}: non-empty quote on isMissingClause finding must match source text.'})

    if overall_tier in TIER_RANK and TIER_RANK[overall_tier] < highest_rank:
        blockers.append({'code': 'tier_downgrade_violation', 'message': f'overallTier={overall_tier} contradicts higher-severity findings.'})

    stealth_count = 0
    if diff_report is not None:
        if diff_report.get('status') != 'ok':
            blockers.append({'code': 'unreadable_diff', 'message': 'Diff report status is not ok.'})
        elif diff_report.get('v2Sha256') and extracted.get('sha256') and diff_report.get('v2Sha256') != extracted.get('sha256'):
            blockers.append({'code': 'diff_source_mismatch', 'message': 'diff.json v2Sha256 does not match extracted.json sha256.'})
        stealth_count = int(diff_report.get('stealthEditCount') or 0)
        if stealth_count > 0 and overall_tier == 'GREEN':
            blockers.append({'code': 'stealth_edit_underclassified', 'message': f'Diff detected {stealth_count} stealth edit(s); cannot remain GREEN.'})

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
        'independentReviewCleared': is_independent_review_cleared(review.get('independentReview')),
        'blockers': blockers, 'verifiedAt': utc_now(),
    }
