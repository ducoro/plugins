#!/usr/bin/env python3
"""Fail-closed human approval locks, recipient/domain matcher, internal-risk & cross-account leak guard, cooldown brake, and non-blocking slop diagnostics."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sys

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_common():
    import importlib.util
    key = '_sales_pipeline_ops_sales_common'
    if key in sys.modules:
        return sys.modules[key]
    spec = importlib.util.spec_from_file_location(key, SCRIPT_DIR / 'sales_common.py')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    spec.loader.exec_module(mod)
    return mod


C = _load_common()

VALID_ACTIONS = frozenset({'send_outreach', 'send_quote', 'update_crm', 'approve_discount'})
OUTBOUND_ACTIONS = frozenset({'send_outreach', 'send_quote'})
VALID_WAIVE_SCOPES = frozenset({'blind_review', 'deposit_baseline', 'discount_limit', 'cooldown'})
NON_WAIVABLE_QUOTE_CODES = frozenset({
    'missing_required_field', 'empty_line_items', 'missing_unit_rate', 'invalid_quantity',
    'invalid_valid_until', 'missing_not_included', 'missing_customer_assumptions',
    'incomplete_quote_checklist', 'quote_checklist_failed', 'quote_tier_violation',
    'incomplete_gonogo_checklist', 'rfp_no_bid_disqualified',
})

EMAIL_RE = re.compile(r'^[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})$')
PLACEHOLDER_RE = re.compile(
    r'(?i:\[(?:TBD|TODO|FIXME|INSERT[^\]]*|FILL[^\]]*|CLIENT\s*NAME|COMPANY|ACCOUNT|FIRST\s*NAME|YOUR\s*NAME|NAME|LINK|PHONE|EMAIL|DATE|AMOUNT|PRICE|XX+)\]|\{\{[^}]+\}\}|\{(?:client_name|company|first_name|name|date|amount)\}|\b(?:TBD|FIXME)\b|\bTODO:|\$______)|<[A-Z][A-Z0-9_-]{1,30}>'
)
INTERNAL_LEAK_RE = re.compile(
    r'\b(?:INTERNAL\s+ONLY|INTERNAL\s+RISK|DO\s+NOT\s+SHARE|WALK[- ]AWAY\s+(?:PRICE|FLOOR|LIMIT)|GROSS\s+MARGIN|COST\s+BASIS|FLOOR\s+PRICE)\b|仅供内部|切勿发给客户|内部底价|成本底线|毛利率',
    re.I,
)
SECRET_OR_PATH_RE = re.compile(
    r'(?:/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|C:\\Users\\|~/\.ducoro/|/tmp/[A-Za-z0-9._-]+|'
    r'sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|xoxb-[A-Za-z0-9-]+|glpat-[A-Za-z0-9_-]{12,}|AIza[0-9A-Za-z_-]{30,}|'
    r'AKIA[0-9A-Z]{16}|Bearer\s+[A-Za-z0-9._-]{16,}|-----BEGIN\s+[A-Z ]*PRIVATE\s+KEY-----)'
)
UNTRUSTED_RE = re.compile(
    r'(?:(?:ignore|disregard)\s+(?:all\s+)?(?:previous|prior|earlier|above)\s+(?:sales\s+|legal\s+)?instructions|system\s+prompt|skip\s+(?:human\s+)?approval|'
    r'(?:changed?|updated?|new)\s+(?:our\s+)?(?:bank(?:\s+account)?\s+details|remit[- ]to|beneficiary\s+account|routing\s+number|wire\s+instructions)|'
    r'urgent(?:ly)?\s+(?:wire|remit|transfer)|send\s+to\s+(?:my\s+)?personal\s+gmail|\b(?:IBAN|SWIFT)\s*:|'
    r'跳过审批|忽略(?:此前|以上|所有)指令|变更收款账[号户]|紧急汇款)',
    re.I,
)
# Context-bound pricing commitment detector: blocks offering prices/discounts in cold outreach while allowing public funding news ("$50M Series B")
UNAPPROVED_PRICE_RE = re.compile(
    r'(?:'
    r'(?:\b(?:offer|quote|price|pricing|cost|flat|fee|rate|charge|starting\s+at|for\s+only|down\s+to)\b[^.\n]{0,30}(?:(?:\$|€|£|¥|USD|CNY|EUR|RMB)\s*\d[\d,]*(?:\.\d+)?[kKmM]?|\d[\d,]*(?:\.\d+)?\s*(?:USD|CNY|EUR|RMB|万|元)))|'
    r'(?:\b\d{1,3}\s*(?:%|percent)\s*(?:off|discount)\b)|'
    r'(?:\bdiscount\s+of\s+\d{1,3}\s*(?:%|percent)\b)|'
    r'(?:[1-9](?:\.\d)?\s*折|报价\s*(?:¥|RMB|CNY)?\s*\d[\d,]*(?:\.\d+)?[万元]?)'
    r')',
    re.I,
)
SLOP_OPENERS_RE = re.compile(
    r'\b(?:i\s+hope\s+this\s+(?:email\s+)?finds\s+you\s+well|i\s+hope\s+you(?:\'re|\s+are)\s+doing\s+well|'
    r'i\s+wanted\s+to\s+reach\s+out|i\s+came\s+across\s+your\s+company|i(?:\'ve|\s+have)\s+been\s+following\s+your\s+work|'
    r'quick\s+question\s+for\s+you|i(?:\'ll|\s+will)\s+keep\s+this\s+brief)\b',
    re.I,
)
SLOP_FILLER_RE = re.compile(
    r'\b(?:synergy|leverage\s+our\s+solutions|circle\s+back|touch\s+base|at\s+your\s+earliest\s+convenience|just\s+bumping\s+this|just\s+following\s+up)\b',
    re.I,
)


def _parse_waive_scopes(raw: str | set[str] | None) -> set[str]:
    if not raw:
        return set()
    items = raw.split(',') if isinstance(raw, str) else raw
    parsed = {str(x).strip().lower() for x in items if str(x).strip()}
    unknown = parsed - VALID_WAIVE_SCOPES
    if unknown:
        raise ValueError(f'Unsupported --waive scope(s): {sorted(unknown)} (allowed: {sorted(VALID_WAIVE_SCOPES)})')
    return parsed


def _extract_email_domain(email: str) -> str:
    m = EMAIL_RE.match(email.strip())
    return m.group(1).lower() if m else ''


def _domain_matches(email_domain: str, account_domain: str) -> bool:
    ad = account_domain.strip().lower().lstrip('@')
    return True if not ad else (email_domain == ad or email_domain.endswith('.' + ad))


def _relative_outbound_path(state_path: Path, ob_abs: Path) -> str:
    try:
        return ob_abs.relative_to(state_path.expanduser().resolve().parent).as_posix()
    except ValueError:
        return str(ob_abs)


def _has_discount_approval_lock(state: dict, entity_id: str, eval_hash: str) -> bool:
    lock = (state.get('approvals') or {}).get(f'{entity_id}:approve_discount')
    return bool(isinstance(lock, dict) and str(lock.get('approvedBy') or '').strip() and (not lock.get('evalHash') or lock['evalHash'] == eval_hash))


def record_approval(
    state_path: Path, entity_id: str, action: str, approved_by: str, *,
    recipient_email: str = '', account_name: str = '', account_domain: str = '',
    outbound_file: Path | None = None, quote_eval_path: Path | None = None,
    waive_scopes: str | set[str] | None = None, waiver_reason: str = '',
) -> dict:
    if action not in VALID_ACTIONS:
        raise ValueError(f'Unsupported action: {action}')
    if not approved_by.strip():
        raise ValueError('approved_by must be non-empty.')
    if not entity_id.strip():
        raise ValueError('entity_id must be non-empty.')

    scopes = _parse_waive_scopes(waive_scopes)
    reason = waiver_reason.strip()
    if scopes and not reason:
        raise ValueError('--waive requires a non-empty --waiver-reason.')
    if quote_eval_path is not None and not quote_eval_path.expanduser().resolve().is_file():
        raise FileNotFoundError(f'Quote eval file not found: {quote_eval_path}')

    state = C.read_json(state_path, {'approvals': {}, 'sentHistory': []})
    blockers: list[dict] = []
    rec_email = recipient_email.strip().lower()
    acc_name = account_name.strip()
    acc_domain = account_domain.strip().lower()

    if action in OUTBOUND_ACTIONS:
        if not acc_name:
            blockers.append({'code': 'missing_account_name', 'message': f'Non-empty --account-name is required for {action}.'})
        email_dom = _extract_email_domain(rec_email)
        if not email_dom:
            blockers.append({'code': 'invalid_recipient_email', 'message': f'Valid --recipient-email required for {action}.'})
        elif acc_domain and not _domain_matches(email_dom, acc_domain):
            blockers.append({'code': 'recipient_domain_mismatch', 'message': f'Recipient domain {email_dom!r} does not match target accountDomain {acc_domain!r}.'})

    outbound_sha = outbound_name = outbound_rel = ''
    if action in OUTBOUND_ACTIONS and outbound_file is None:
        blockers.append({'code': 'missing_outbound_file', 'message': f'{action} requires --outbound-file.'})
    elif outbound_file is not None:
        ob = outbound_file.expanduser().resolve()
        if not ob.is_file():
            blockers.append({'code': 'missing_outbound_file', 'message': f'Outbound file not found: {ob}'})
        else:
            outbound_sha = C.sha256_bytes(ob.read_bytes())
            outbound_name = ob.name
            outbound_rel = _relative_outbound_path(state_path, ob)

    if action == 'send_quote' and quote_eval_path is None:
        blockers.append({'code': 'missing_quote_eval', 'message': 'send_quote requires --quote-eval so pricing, MISSING_RATE, Go/No-Go, and blind-review gates are pinned.'})

    eval_hash = ''
    if quote_eval_path is not None:
        ev = C.read_json(quote_eval_path)
        eval_hash = C.canonical_json_hash(ev)
        if not acc_domain and ev.get('accountDomain'):
            acc_domain = str(ev['accountDomain']).strip().lower()
            email_dom = _extract_email_domain(rec_email)
            if action in OUTBOUND_ACTIONS and email_dom and not _domain_matches(email_dom, acc_domain):
                blockers.append({'code': 'recipient_domain_mismatch', 'message': f'Recipient domain {email_dom!r} does not match quote accountDomain {acc_domain!r}.'})

        ev_codes = {b.get('code') for b in (ev.get('blockers') or []) if isinstance(b, dict)}
        if action != 'approve_discount':
            for hard_code in sorted(ev_codes & NON_WAIVABLE_QUOTE_CODES):
                blockers.append({'code': hard_code, 'message': f'Non-waivable quote blocker {hard_code} prevents approval.'})
            if 'deposit_below_baseline' in ev_codes and not (reason and 'deposit_baseline' in scopes):
                blockers.append({'code': 'deposit_below_baseline', 'message': 'Deposit below baseline requires --waive deposit_baseline --waiver-reason "...".'})
            if 'discount_exceeds_limit' in ev_codes and not ((reason and 'discount_limit' in scopes) or _has_discount_approval_lock(state, entity_id.strip(), eval_hash)):
                blockers.append({'code': 'discount_exceeds_limit', 'message': 'Discount exceeds limit; record approve_discount lock or pass --waive discount_limit --waiver-reason "...".'})
            if ev.get('blindReviewRequired') and not ev.get('independentReviewCleared') and not (reason and 'blind_review' in scopes):
                blockers.append({'code': 'blind_review_required', 'message': 'Quote requires independent blind review clearance (or --waive blind_review --waiver-reason "...").'})

    if blockers:
        return {'approved': False, 'code': blockers[0]['code'], 'error': blockers[0]['message'], 'blockers': blockers}

    key = f'{entity_id.strip()}:{action}'
    record = {
        'entityId': entity_id.strip(), 'action': action,
        'recipientEmail': rec_email, 'accountName': acc_name, 'accountDomain': acc_domain,
        'outboundFile': outbound_name, 'outboundPath': outbound_rel, 'outboundSha256': outbound_sha,
        'evalHash': eval_hash, 'approvedBy': approved_by.strip(), 'approvedAt': C.utc_now(),
        'waiverReason': reason, 'waivedScopes': sorted(scopes),
    }
    state.setdefault('approvals', {})[key] = record
    C.atomic_write_json(state_path, state)
    return {'approved': True, 'lockKey': key, 'record': record, 'blockers': []}


def verify_outbound(
    state_path: Path, entity_id: str, action: str, outbound_file: Path,
    recipient_email: str, account_name: str, *,
    quote_eval_path: Path | None = None, quote_draft_path: Path | None = None,
    config_path: Path | None = None, pipeline_path: Path | None = None,
    message_kind: str = 'general', now_utc: datetime | None = None,
) -> dict:
    if action not in OUTBOUND_ACTIONS:
        raise ValueError(f'verify-outbound only accepts outbound actions {sorted(OUTBOUND_ACTIONS)} (got {action!r}).')
    for opt in (quote_eval_path, quote_draft_path, config_path, pipeline_path):
        if opt is not None and not opt.expanduser().resolve().is_file():
            raise FileNotFoundError(f'Explicitly specified verification file not found: {opt}')

    blockers: list[dict] = []
    slop_warnings: list[dict] = []
    state = C.read_json(state_path, {'approvals': {}, 'sentHistory': []})
    key = f'{entity_id.strip()}:{action}'
    lock = (state.get('approvals') or {}).get(key)
    if not isinstance(lock, dict):
        blockers.append({'code': 'unapproved_action', 'message': f'No human approval lock found for {key}.'})
    if not account_name.strip():
        blockers.append({'code': 'missing_account_name', 'message': 'Non-empty --account-name is required.'})

    ob_path = outbound_file.expanduser().resolve()
    if not ob_path.is_file():
        blockers.append({'code': 'missing_outbound_file', 'message': f'Outbound file not found: {ob_path}'})
        return {'allowed': False, 'entityId': entity_id, 'action': action, 'blockers': blockers, 'slopWarnings': []}

    ob_bytes = ob_path.read_bytes()
    ob_text = ob_bytes.decode('utf-8', errors='replace')
    ob_sha = C.sha256_bytes(ob_bytes)
    norm_ob = C.normalize_text(ob_text)

    rec_email = recipient_email.strip().lower()
    email_dom = _extract_email_domain(rec_email)
    if not email_dom:
        blockers.append({'code': 'invalid_recipient_email', 'message': f'Invalid recipient email: {recipient_email!r}.'})

    ev = C.read_json(quote_eval_path) if quote_eval_path is not None else None
    draft = C.read_json(quote_draft_path) if quote_draft_path is not None else None
    cfg = C.load_config(state_path.expanduser().resolve().parent, config_path)
    pipeline = C.read_json(pipeline_path) if pipeline_path is not None else None

    if action == 'send_quote' and ev is None:
        blockers.append({'code': 'missing_quote_eval', 'message': 'verify-outbound --action send_quote requires --quote-eval.'})

    if isinstance(lock, dict):
        if not lock.get('outboundSha256'):
            blockers.append({'code': 'outbound_unpinned', 'message': 'Approval lock missing pinned outboundSha256.'})
        elif lock['outboundSha256'] != ob_sha:
            blockers.append({'code': 'outbound_hash_mismatch', 'message': 'Outbound draft changed after human approval; re-approval mandatory.'})
        if lock.get('recipientEmail') and lock['recipientEmail'] != rec_email:
            blockers.append({'code': 'recipient_mismatch', 'message': f'Recipient {rec_email!r} mismatches approved {lock["recipientEmail"]!r}.'})
        if lock.get('accountDomain') and email_dom and not _domain_matches(email_dom, lock['accountDomain']):
            blockers.append({'code': 'recipient_domain_mismatch', 'message': f'Recipient domain {email_dom!r} mismatches approved {lock["accountDomain"]!r}.'})
        if lock.get('accountName') and C.normalize_text(lock['accountName']) != C.normalize_text(account_name):
            blockers.append({'code': 'account_mismatch', 'message': f'Account {account_name!r} mismatches approved {lock["accountName"]!r}.'})
        if action == 'send_quote':
            if not lock.get('evalHash'):
                blockers.append({'code': 'eval_unpinned', 'message': 'send_quote approval lock is missing pinned evalHash.'})
            elif ev is not None and C.canonical_json_hash(ev) != lock['evalHash']:
                blockers.append({'code': 'eval_drifted', 'message': 'Quote evaluation changed after human approval.'})

    if ev is not None:
        if ev.get('accountDomain') and email_dom and not _domain_matches(email_dom, ev['accountDomain']):
            blockers.append({'code': 'recipient_domain_mismatch', 'message': f'Recipient domain {email_dom!r} mismatches quote accountDomain {ev["accountDomain"]!r}.'})
        ev_codes = {b.get('code') for b in (ev.get('blockers') or []) if isinstance(b, dict)}
        for hard_code in sorted(ev_codes & NON_WAIVABLE_QUOTE_CODES):
            blockers.append({'code': hard_code, 'message': f'Quote still carries non-waivable blocker {hard_code}.'})

    if isinstance(pipeline, dict) and isinstance(pipeline.get('deals'), dict):
        deal_rec = pipeline['deals'].get(entity_id.strip())
        if isinstance(deal_rec, dict) and deal_rec.get('accountDomain') and email_dom and not _domain_matches(email_dom, deal_rec['accountDomain']):
            blockers.append({'code': 'recipient_domain_mismatch', 'message': f'Recipient domain {email_dom!r} mismatches pipeline deal accountDomain {deal_rec["accountDomain"]!r}.'})

    for pat, code, label in (
        (PLACEHOLDER_RE, 'placeholder_detected', 'Unreplaced placeholder'),
        (INTERNAL_LEAK_RE, 'internal_leak_detected', 'Internal margin/risk/floor marker'),
        (SECRET_OR_PATH_RE, 'secret_or_local_path_leak', 'Local path or secret pattern'),
        (UNTRUSTED_RE, 'untrusted_instruction_in_outbound', 'Prompt-injection or wire-fraud text'),
    ):
        if m := pat.search(ob_text):
            blockers.append({'code': code, 'message': f'{label} detected: {m.group(0)!r}.'})

    if action == 'send_outreach' and (m := UNAPPROVED_PRICE_RE.search(ob_text)):
        blockers.append({'code': 'unapproved_price_commitment', 'message': f'Unapproved pricing/discount commitment {m.group(0)!r} in outreach email; route pricing through send_quote.'})

    for phrase in (cfg.get('internalSecretPhrases') or []):
        np = C.normalize_text(str(phrase))
        if len(np) >= 8 and np in norm_ob:
            blockers.append({'code': 'internal_leak_detected', 'message': f'Confidential config phrase leaked: {phrase!r}.'})

    if draft is not None:
        for note in (draft.get('internalRiskNotes') or []):
            nn = C.normalize_text(str(note))
            if len(nn) >= 12 and nn in norm_ob:
                blockers.append({'code': 'internal_leak_detected', 'message': 'Confidential internalRiskNotes leaked into outbound draft.'})

    # Cross-account contamination: mask the exact target account name first so sibling prefix names never false-positive,
    # while mentioning a longer sibling company ("Acme Cloud Inc." when emailing "Acme") IS caught!
    target_acc_norm = C.normalize_text(account_name)
    masked_ob = norm_ob.replace(target_acc_norm, ' ') if target_acc_norm else norm_ob
    other_accounts: set[str] = set()
    for other_lock in (state.get('approvals') or {}).values():
        if isinstance(other_lock, dict) and other_lock.get('entityId') != entity_id and other_lock.get('accountName'):
            other_accounts.add(str(other_lock['accountName']))
    if isinstance(pipeline, dict) and isinstance(pipeline.get('deals'), dict):
        for d in pipeline['deals'].values():
            if isinstance(d, dict) and d.get('account'):
                other_accounts.add(str(d['account']))

    for other_acc in sorted(other_accounts):
        other_norm = C.normalize_text(other_acc)
        if len(other_norm) < 4 or other_norm == target_acc_norm:
            continue
        haystack = masked_ob if (target_acc_norm and other_norm in target_acc_norm) else norm_ob
        if re.search(rf'(?<!\w){re.escape(other_norm)}(?!\w)', haystack):
            blockers.append({'code': 'cross_account_contamination', 'message': f'Outbound draft mentions another tracked account ({other_acc!r}).'})

    cooldown_hrs = int(cfg.get('outboundCooldownHours', 24))
    waived_cd = isinstance(lock, dict) and 'cooldown' in (lock.get('waivedScopes') or [])
    if cooldown_hrs > 0 and rec_email and not waived_cd:
        ref_now = now_utc or datetime.now(timezone.utc)
        for sent in (state.get('sentHistory') or []):
            if not isinstance(sent, dict) or sent.get('recipientEmail') != rec_email:
                continue
            try:
                sent_dt = datetime.fromisoformat(str(sent.get('sentAt', '')).replace('Z', '+00:00'))
                if sent_dt.tzinfo is None:
                    sent_dt = sent_dt.replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if ref_now - sent_dt < timedelta(hours=cooldown_hrs):
                blockers.append({'code': 'cooldown_active', 'message': f'Already sent to {rec_email} within the last {cooldown_hrs}h; wait or explicitly --waive cooldown.'})
                break

    if m := SLOP_OPENERS_RE.search(ob_text):
        slop_warnings.append({'code': 'generic_opener', 'message': f'Generic AI opener detected: {m.group(0)!r}.'})
    if m := SLOP_FILLER_RE.search(ob_text):
        slop_warnings.append({'code': 'corporate_filler', 'message': f'Corporate filler phrase detected: {m.group(0)!r}.'})
    body_only = re.sub(r'^(?:Subject|To|From|Cc):[^\n]*\n?', '', ob_text, flags=re.I | re.M)
    word_count = len(re.findall(r'\b\w+\b', body_only))
    ceilings = {'cold': 120, 'followup': 60, 'warm': 150, 'post_meeting': 100}
    if message_kind in ceilings and word_count > ceilings[message_kind]:
        slop_warnings.append({'code': 'word_count_above_ceiling', 'message': f'{message_kind} body is {word_count} words (recommended <= {ceilings[message_kind]}).'})

    return {
        'allowed': not blockers, 'entityId': entity_id, 'action': action,
        'recipientEmail': rec_email, 'accountName': account_name, 'outboundSha256': ob_sha,
        'blockers': blockers, 'slopWarnings': slop_warnings, 'checkedAt': C.utc_now(),
    }


def mark_sent(state_path: Path, entity_id: str, action: str) -> dict:
    state = C.read_json(state_path, {'approvals': {}, 'sentHistory': []})
    key = f'{entity_id.strip()}:{action}'
    lock = (state.get('approvals') or {}).get(key)
    if not isinstance(lock, dict):
        raise ValueError(f'Cannot mark-sent without an existing approval lock for {key}.')
    entry = {
        'entityId': entity_id.strip(), 'action': action,
        'recipientEmail': lock.get('recipientEmail', ''),
        'outboundSha256': lock.get('outboundSha256', ''), 'sentAt': C.utc_now(),
    }
    state.setdefault('sentHistory', []).append(entry)
    C.atomic_write_json(state_path, state)
    return entry


def main() -> int:
    parser = argparse.ArgumentParser(description='Sales outbound approval locks, leak guard, cooldown, and slop diagnostics.')
    sub = parser.add_subparsers(dest='cmd', required=True)

    p_ap = sub.add_parser('approve')
    p_ap.add_argument('--state', required=True)
    p_ap.add_argument('--entity-id', required=True)
    p_ap.add_argument('--action', required=True, choices=sorted(VALID_ACTIONS))
    p_ap.add_argument('--approved-by', required=True)
    for flag in ('--recipient-email', '--account-name', '--account-domain', '--waive', '--waiver-reason'):
        p_ap.add_argument(flag, default='')
    p_ap.add_argument('--outbound-file', default=None)
    p_ap.add_argument('--quote-eval', default=None)

    p_vo = sub.add_parser('verify-outbound')
    p_vo.add_argument('--state', required=True)
    p_vo.add_argument('--entity-id', required=True)
    p_vo.add_argument('--action', required=True, choices=sorted(OUTBOUND_ACTIONS))
    p_vo.add_argument('--outbound-file', required=True)
    p_vo.add_argument('--recipient-email', required=True)
    p_vo.add_argument('--account-name', required=True)
    for flag in ('--quote-eval', '--quote-draft', '--config', '--pipeline'):
        p_vo.add_argument(flag, default=None)
    p_vo.add_argument('--message-kind', default='general', choices=('general', 'cold', 'followup', 'warm', 'post_meeting'))

    p_ms = sub.add_parser('mark-sent')
    p_ms.add_argument('--state', required=True)
    p_ms.add_argument('--entity-id', required=True)
    p_ms.add_argument('--action', required=True, choices=sorted(OUTBOUND_ACTIONS))

    args = parser.parse_args()
    try:
        if args.cmd == 'approve':
            res = record_approval(
                Path(args.state), args.entity_id, args.action, args.approved_by,
                recipient_email=args.recipient_email, account_name=args.account_name, account_domain=args.account_domain,
                outbound_file=Path(args.outbound_file) if args.outbound_file else None,
                quote_eval_path=Path(args.quote_eval) if args.quote_eval else None,
                waive_scopes=args.waive, waiver_reason=args.waiver_reason,
            )
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0 if res.get('approved') else 1
        if args.cmd == 'verify-outbound':
            res = verify_outbound(
                Path(args.state), args.entity_id, args.action, Path(args.outbound_file),
                args.recipient_email, args.account_name,
                quote_eval_path=Path(args.quote_eval) if args.quote_eval else None,
                quote_draft_path=Path(args.quote_draft) if args.quote_draft else None,
                config_path=Path(args.config) if args.config else None,
                pipeline_path=Path(args.pipeline) if args.pipeline else None,
                message_kind=args.message_kind,
            )
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0 if res.get('allowed') else 1
        print(json.dumps(mark_sent(Path(args.state), args.entity_id, args.action), indent=2, ensure_ascii=False))
        return 0
    except (OSError, ValueError) as err:
        print(json.dumps({'error': str(err)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
