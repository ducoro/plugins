#!/usr/bin/env python3
"""Deterministic contract review verifier, scoped human approval lock, and outbound leak guard."""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys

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


_rules = _load_sibling('review_rules', 'review_rules.py')
CRITICAL_DPA_CHECKS = _rules.CRITICAL_DPA_CHECKS
DISCLAIMER_CUE_RE = _rules.DISCLAIMER_CUE_RE
INTERNAL_LEAK_RE = _rules.INTERNAL_LEAK_RE
OUTBOUND_ACTIONS = _rules.OUTBOUND_ACTIONS
PLACEHOLDER_RE = _rules.PLACEHOLDER_RE
REQUIRED_DPA_CHECKS = _rules.REQUIRED_DPA_CHECKS
REQUIRED_NDA_CHECKS = _rules.REQUIRED_NDA_CHECKS
REQUIRED_PRESIGN_CHECKS = _rules.REQUIRED_PRESIGN_CHECKS
REQUIRED_SILENT_GAPS = _rules.REQUIRED_SILENT_GAPS
SECRET_OR_PATH_RE = _rules.SECRET_OR_PATH_RE
TIER_RANK = _rules.TIER_RANK
UNTRUSTED_OUTBOUND_RE = _rules.UNTRUSTED_OUTBOUND_RE
VALID_ACTIONS = _rules.VALID_ACTIONS
VALID_DOCUMENT_TYPES = _rules.VALID_DOCUMENT_TYPES
VALID_GAP_STATUSES = _rules.VALID_GAP_STATUSES
VALID_NDA_STATUSES = _rules.VALID_NDA_STATUSES
VALID_PRESIGN_STATUSES = _rules.VALID_PRESIGN_STATUSES
VALID_SIDES = _rules.VALID_SIDES
VALID_WAIVE_SCOPES = _rules.VALID_WAIVE_SCOPES
atomic_write_json = _rules.atomic_write_json
build_source_corpus = _rules.build_source_corpus
canonical_json_hash = _rules.canonical_json_hash
evaluate_presign_checklist = _rules.evaluate_presign_checklist
is_independent_review_cleared = _rules.is_independent_review_cleared
normalize_for_match = _rules.normalize_for_match
read_json = _rules.read_json
risk_matrix_band = _rules.risk_matrix_band
sha256_bytes = _rules.sha256_bytes
utc_now = _rules.utc_now
validate_checklist = _rules.validate_checklist
verify_review_payload = _rules.verify_review_payload


def _parse_waive_scopes(waive_scopes: str | list[str] | set[str] | None) -> set[str]:
    if not waive_scopes:
        return set()
    items = waive_scopes.split(',') if isinstance(waive_scopes, str) else waive_scopes
    parsed = {str(x).strip().lower() for x in items if str(x).strip()}
    unknown = parsed - VALID_WAIVE_SCOPES
    if unknown:
        raise ValueError(f'Unsupported --waive scope(s): {sorted(unknown)} (allowed: {sorted(VALID_WAIVE_SCOPES)})')
    return parsed


def _has_valid_red_waiver_lock(state: dict, doc_id: str, review_rec: dict) -> bool:
    lock = (state.get('approvals') or {}).get(f'{doc_id}:waive_red_flag')
    return bool(
        isinstance(lock, dict)
        and str(lock.get('waiverReason') or '').strip()
        and lock.get('docSha256') == review_rec.get('docSha256')
        and lock.get('reviewHash') == review_rec.get('reviewHash')
    )


def record_approval(
    state_path: Path, doc_id: str, action: str, approved_by: str,
    outbound_file: Path | None = None, waiver_reason: str = '',
    pre_sign_checklist: Path | None = None, waive_scopes: str | set[str] | None = None,
) -> dict:
    if action not in VALID_ACTIONS:
        raise ValueError(f'Unsupported gated action: {action}')
    if not approved_by.strip():
        raise ValueError('approved_by must be non-empty.')

    scopes = _parse_waive_scopes(waive_scopes)
    reason = waiver_reason.strip()
    if scopes and not reason:
        raise ValueError('--waive requires a non-empty --waiver-reason.')

    state = read_json(state_path, {'reviews': {}, 'approvals': {}})
    review_rec = (state.get('reviews') or {}).get(doc_id)
    if not isinstance(review_rec, dict) or not review_rec.get('passed'):
        blocker = {'code': 'review_not_verified', 'message': f'No passing verified review for docId={doc_id}.'}
        return {'approved': False, 'code': blocker['code'], 'error': blocker['message'], 'blockers': [blocker]}

    blockers: list[dict] = []
    tier = review_rec.get('overallTier', 'RED')
    if action == 'waive_red_flag' and not reason:
        blockers.append({'code': 'missing_waiver_reason', 'message': 'waive_red_flag requires a non-empty --waiver-reason.'})

    if tier in ('YELLOW', 'RED') and not review_rec.get('independentReviewCleared'):
        if not (reason and 'blind_review' in scopes):
            blockers.append({
                'code': 'blind_review_required',
                'message': f'{tier} contract requires blind review clearance (or explicit --waive blind_review --waiver-reason "...").',
            })

    presign_hash = ''
    if action == 'approve_signature':
        needs_red_waiver = tier == 'RED' or int(review_rec.get('redFindingCount', 0)) > 0
        if needs_red_waiver:
            waived_by_lock = _has_valid_red_waiver_lock(state, doc_id, review_rec)
            waived_inline = bool(reason and 'red_findings' in scopes)
            if not (waived_by_lock or waived_inline):
                blockers.append({
                    'code': 'unwaived_red_findings',
                    'message': 'RED contract/findings require prior waive_red_flag approval or explicit --waive red_findings --waiver-reason "...".',
                })

        open_tc = int(review_rec.get('openTrackedChangeCount', 0))
        open_cm = int(review_rec.get('openCommentCount', 0))
        if open_tc > 0 or open_cm > 0:
            blockers.append({
                'code': 'unresolved_redlines_or_comments',
                'message': f'Execution copy still contains {open_tc} open tracked change(s) and {open_cm} comment(s); clean the DOCX and re-extract/re-verify before signing (cannot be waived).',
            })

        if pre_sign_checklist is not None:
            raw_ps = read_json(pre_sign_checklist.expanduser().resolve())
            table = raw_ps.get('preSignChecklist', raw_ps)
            ps_ok, problems = evaluate_presign_checklist(table)
            if not ps_ok:
                blockers.append({'code': 'incomplete_pre_sign_checklist', 'message': f'Pre-sign checklist failed: {", ".join(problems)}'})
            else:
                presign_hash = canonical_json_hash(table)
        elif not bool(review_rec.get('preSignChecklistPassed')):
            blockers.append({
                'code': 'incomplete_pre_sign_checklist',
                'message': 'approve_signature requires all 6 preSignChecklist items passed (inline in review.json or via --pre-sign-checklist).',
            })

    outbound_sha = ''
    outbound_name = ''
    if action in OUTBOUND_ACTIONS and outbound_file is None:
        blockers.append({'code': 'missing_outbound_file', 'message': f'{action} requires --outbound-file to pin the exact approved draft.'})
    elif outbound_file is not None:
        ob = outbound_file.expanduser().resolve()
        if not ob.is_file():
            blockers.append({'code': 'missing_outbound_file', 'message': f'Outbound file not found: {ob}'})
        else:
            outbound_sha = sha256_bytes(ob.read_bytes())
            outbound_name = ob.name

    if blockers:
        return {'approved': False, 'code': blockers[0]['code'], 'error': blockers[0]['message'], 'blockers': blockers}

    key = f'{doc_id}:{action}'
    record = {
        'docId': doc_id, 'action': action, 'docSha256': review_rec.get('docSha256', ''),
        'reviewHash': review_rec.get('reviewHash', ''), 'outboundSha256': outbound_sha,
        'outboundFile': outbound_name, 'preSignChecklistHash': presign_hash,
        'counterparty': review_rec.get('counterparty', ''), 'approvedBy': approved_by.strip(),
        'approvedAt': utc_now(), 'waiverReason': reason, 'waivedScopes': sorted(scopes),
    }
    state.setdefault('approvals', {})[key] = record
    atomic_write_json(state_path, state)
    return {'approved': True, 'lockKey': key, 'record': record, 'blockers': []}


def verify_outbound_delivery(
    state_path: Path, doc_id: str, action: str, outbound_file: Path, target_counterparty: str,
    extracted_path: Path | None = None, review_path: Path | None = None, playbook_path: Path | None = None,
) -> dict:
    # Fail closed immediately if any explicitly supplied evidence file does not exist
    for opt_path in (extracted_path, review_path, playbook_path):
        if opt_path is not None and not opt_path.expanduser().resolve().is_file():
            raise FileNotFoundError(f'Explicitly specified verification file not found: {opt_path}')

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

    extracted_obj = read_json(extracted_path.expanduser().resolve()) if extracted_path is not None else None
    review_obj = read_json(review_path.expanduser().resolve()) if review_path is not None else None
    playbook_obj = read_json(playbook_path.expanduser().resolve()) if playbook_path is not None else None

    if isinstance(lock, dict):
        if not lock.get('outboundSha256'):
            blockers.append({'code': 'outbound_unpinned', 'message': 'Approval lock missing pinned --outbound-file SHA-256.'})
        elif lock['outboundSha256'] != ob_sha:
            blockers.append({'code': 'outbound_hash_mismatch', 'message': 'Outbound draft changed after human approval; re-approval mandatory.'})
        expected_cp, actual_cp = normalize_for_match(lock.get('counterparty', '')), normalize_for_match(target_counterparty)
        if not actual_cp or (expected_cp and expected_cp != actual_cp):
            blockers.append({'code': 'counterparty_mismatch', 'message': f'Counterparty {target_counterparty!r} mismatches approved {lock.get("counterparty")!r}.'})
        if extracted_obj is not None and extracted_obj.get('sha256') != lock.get('docSha256'):
            blockers.append({'code': 'source_doc_drifted', 'message': 'Source contract SHA-256 drifted since approval.'})
        if review_obj is not None and canonical_json_hash(review_obj) != lock.get('reviewHash'):
            blockers.append({'code': 'review_drifted', 'message': 'review.json changed since approval.'})

    for pattern, code, label in (
        (PLACEHOLDER_RE, 'placeholder_detected', 'Unreplaced placeholder'),
        (INTERNAL_LEAK_RE, 'internal_fallback_leak', 'Internal strategy/fallback marker'),
        (SECRET_OR_PATH_RE, 'secret_or_local_path_leak', 'Local path or secret pattern'),
        (UNTRUSTED_OUTBOUND_RE, 'untrusted_instruction_in_outbound', 'Untrusted prompt-injection or wire-fraud text'),
    ):
        if m := pattern.search(ob_text):
            blockers.append({'code': code, 'message': f'{label} detected in outbound draft: {m.group(0)!r}.'})

    norm_ob = normalize_for_match(ob_text)
    if playbook_obj is not None:
        for phrase in playbook_obj.get('internalFallbackPhrases', []) or []:
            np = normalize_for_match(str(phrase))
            if len(np) >= 8 and np in norm_ob:
                blockers.append({'code': 'internal_fallback_leak', 'message': f'Playbook internal fallback leaked: {phrase!r}.'})
    if review_obj is not None:
        for f in review_obj.get('findings', []) or []:
            if isinstance(f, dict) and str(f.get('severity') or '').upper() in ('RED', 'YELLOW'):
                fb = normalize_for_match(str(f.get('fallbackPosition') or ''))
                if len(fb) >= 12 and fb in norm_ob:
                    blockers.append({'code': 'internal_fallback_leak', 'message': f'Finding {f.get("id", "")} fallbackPosition leaked.'})

    approved_cp_norm = normalize_for_match(target_counterparty)
    for other_id, other_rec in (state.get('reviews') or {}).items():
        if other_id == doc_id or not isinstance(other_rec, dict):
            continue
        other_norm = normalize_for_match(str(other_rec.get('counterparty') or ''))
        if len(other_norm) < 4 or other_norm == approved_cp_norm:
            continue
        if other_norm in approved_cp_norm or approved_cp_norm in other_norm:
            continue
        if re.search(rf'(?<!\w){re.escape(other_norm)}(?!\w)', norm_ob):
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
    p_ap.add_argument('--waive', default='', help='Comma-separated explicit waiver scopes: blind_review,red_findings')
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
                Path(args.pre_sign_checklist) if args.pre_sign_checklist else None, args.waive,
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
