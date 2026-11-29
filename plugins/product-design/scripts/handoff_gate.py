#!/usr/bin/env python3
"""Tamper-proof developer handoff, UX copy, design-parity QA, and sha256 lock gate."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_sibling(name: str):
    import importlib.util
    full_name = f'_product_design_{name}'
    if full_name in sys.modules:
        return sys.modules[full_name]
    spec = importlib.util.spec_from_file_location(full_name, SCRIPT_DIR / f'{name}.py')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full_name] = mod
    spec.loader.exec_module(mod)
    return mod


COMMON = _load_sibling('design_common')
CHECKS = _load_sibling('handoff_checks')

REQUIRED_STATES = CHECKS.REQUIRED_STATES
REQUIRED_PARITY_SURFACES = CHECKS.REQUIRED_PARITY_SURFACES
REQUIRED_CHECKLIST = CHECKS.REQUIRED_CHECKLIST
NON_WAIVABLE_CHECKLIST = CHECKS.NON_WAIVABLE_CHECKLIST


def _load_effective_glossary(data_dir: Path, extra_glossary_path: Path | None) -> tuple[list[dict[str, Any]], str]:
    """Always include <data-dir>/glossary.json (cannot be bypassed by passing an empty --glossary) + optional extra."""
    default_path = data_dir / 'glossary.json'
    paths: list[Path] = []
    if default_path.is_file():
        paths.append(default_path)
    if extra_glossary_path is not None:
        if not extra_glossary_path.is_file():
            raise ValueError(f'{extra_glossary_path}: glossary file not found')
        if not paths or extra_glossary_path.resolve() != default_path.resolve():
            paths.append(extra_glossary_path)

    merged_terms: list[dict[str, Any]] = []
    hashes: list[str] = []
    for p in paths:
        obj = COMMON.load_json(p)
        if not isinstance(obj, dict) or not isinstance(obj.get('terms', []), list):
            raise ValueError(f'{p}: glossary must be a JSON object with a "terms" list')
        merged_terms.extend(obj.get('terms', []))
        hashes.append(COMMON.sha256_file(p))
    combined_hash = COMMON.canonical_json_hash(hashes) if hashes else ''
    return merged_terms, combined_hash


def evaluate_handoff(
    data_dir: Path,
    spec_path: Path,
    token_audit_path: Path,
    a11y_audit_path: Path,
    glossary_path: Path | None = None,
) -> dict[str, Any]:
    cfg = COMMON.ensure_data_dir(data_dir)
    spec = COMMON.load_json(spec_path)
    token_audit = COMMON.load_json(token_audit_path)
    a11y_audit = COMMON.load_json(a11y_audit_path)
    glossary_terms, glossary_hash = _load_effective_glossary(data_dir, glossary_path)

    if not isinstance(spec, dict):
        raise ValueError(f'{spec_path}: expected JSON object')
    spec_id = COMMON.validate_slug(spec.get('specId'), 'specId')

    hard_blockers: list[dict[str, Any]] = []
    waivable_exceptions: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    # 1. Explicit 10-item checklist
    cl_hard, cl_waiv = COMMON.validate_checklist(spec.get('handoffChecklist'), REQUIRED_CHECKLIST, NON_WAIVABLE_CHECKLIST)
    hard_blockers.extend(cl_hard)
    waivable_exceptions.extend(cl_waiv)

    # 2. 8 interaction states coverage ("default" can never be marked N/A)
    states = spec.get('states') if isinstance(spec.get('states'), dict) else {}
    na_states = spec.get('notApplicableStates') if isinstance(spec.get('notApplicableStates'), dict) else {}
    if not (isinstance(states.get('default'), str) and states['default'].strip()):
        hard_blockers.append({'code': 'missing_default_state', 'detail': 'states.default must be explicitly documented (cannot be N/A)'})
    missing_states: list[str] = []
    for st in REQUIRED_STATES:
        if st == 'default':
            continue
        has_spec = isinstance(states.get(st), str) and bool(states[st].strip())
        has_na = isinstance(na_states.get(st), str) and bool(na_states[st].strip())
        if not has_spec and not has_na:
            missing_states.append(st)
    if missing_states:
        hard_blockers.append({
            'code': 'missing_interaction_states', 'missingStates': missing_states,
            'detail': f'Missing required interaction states (document or justify in notApplicableStates): {missing_states}',
        })

    # 3. Breakpoints coverage
    req_bp = list(cfg.get('requiredBreakpoints', ['desktop', 'tablet', 'mobile']))
    declared_bp = {str(b).strip().lower() for b in (spec.get('breakpoints') if isinstance(spec.get('breakpoints'), list) else []) if isinstance(b, str)}
    missing_bp = [b for b in req_bp if b.lower() not in declared_bp]
    if missing_bp:
        waivable_exceptions.append({'code': 'missing_breakpoints', 'scope': 'breakpoints', 'missingBreakpoints': missing_bp, 'detail': f'Missing responsive breakpoint specs: {missing_bp}'})

    # 4. Validate linked token-audit.json & a11y-audit.json fail-closed
    aud_hard, aud_waiv = CHECKS.validate_linked_audits(token_audit, a11y_audit)
    hard_blockers.extend(aud_hard)
    waivable_exceptions.extend(aud_waiv)

    # 5. Zero ghost tokens & non-empty tokensUsed
    known_tokens = set(token_audit.get('allTokens', [])) if isinstance(token_audit, dict) and isinstance(token_audit.get('allTokens'), list) else set()
    raw_used = spec.get('tokensUsed')
    used_tokens = [str(t).strip() for t in raw_used if isinstance(t, str) and t.strip()] if isinstance(raw_used, list) else []
    if not used_tokens:
        hard_blockers.append({'code': 'empty_tokens_used', 'detail': 'spec.tokensUsed must list at least one verified design token'})
    ghost_tokens = sorted(t for t in used_tokens if t not in known_tokens)
    if ghost_tokens:
        hard_blockers.append({'code': 'ghost_tokens', 'ghostTokens': ghost_tokens, 'detail': f'Spec references undefined ghost tokens not in token-audit.json: {ghost_tokens}'})

    # 6. UX copy & glossary checks
    c_hard, c_waiv, c_warn = CHECKS.audit_copy_and_glossary(spec, glossary_terms, float(cfg['l10nExpansionFactor']))
    hard_blockers.extend(c_hard)
    waivable_exceptions.extend(c_waiv)
    warnings.extend(c_warn)

    # 7. Design Parity QA gate
    hard_blockers.extend(CHECKS.audit_parity_qa(spec))

    spec_hash = COMMON.sha256_file(spec_path)
    token_hash = COMMON.sha256_file(token_audit_path)
    a11y_hash = COMMON.sha256_file(a11y_audit_path)
    hashes = {'specHash': spec_hash, 'tokenAuditHash': token_hash, 'a11yAuditHash': a11y_hash, 'glossaryHash': glossary_hash}
    eval_hash = COMMON.canonical_json_hash({
        'specId': spec_id, 'hashes': hashes, 'hardBlockers': hard_blockers, 'waivableExceptions': waivable_exceptions,
    })
    passed = len(hard_blockers) == 0 and len(waivable_exceptions) == 0
    return {
        'schemaVersion': '1.0.0', 'generatedAt': COMMON.now_iso(), 'asOf': str(spec.get('asOf') or COMMON.today_iso()),
        'specId': spec_id, 'title': str(spec.get('title', spec_id)), 'phase': str(spec.get('phase', 'pre_handoff')),
        'owner': str(spec.get('owner', '')), 'passed': passed,
        'requiresWaiver': len(hard_blockers) == 0 and len(waivable_exceptions) > 0,
        'evalHash': eval_hash, 'hashes': hashes,
        'summary': {
            'tokensUsedCount': len(used_tokens), 'ghostTokenCount': len(ghost_tokens),
            'missingStateCount': len(missing_states) + (0 if (isinstance(states.get('default'), str) and states['default'].strip()) else 1),
            'hardBlockerCount': len(hard_blockers), 'waivableExceptionCount': len(waivable_exceptions), 'warningCount': len(warnings),
        },
        'researchThemeIds': spec.get('researchThemeIds', []), 'handoffChecklist': spec.get('handoffChecklist', {}),
        'parityQa': spec.get('parityQa'), 'hardBlockers': hard_blockers,
        'waivableExceptions': waivable_exceptions, 'warnings': warnings,
    }


def approve_handoff(
    data_dir: Path,
    spec_path: Path,
    token_audit_path: Path,
    a11y_audit_path: Path,
    eval_path: Path,
    approved_by: str,
    glossary_path: Path | None = None,
    waiver_reason: str = '',
    waiver_scopes: list[str] | None = None,
) -> dict[str, Any]:
    """Recompute evaluate_handoff fresh to prevent forged/tampered eval.json bypasses, then write hash-pinned lock."""
    COMMON.ensure_data_dir(data_dir)
    if not approved_by.strip():
        raise ValueError('--approved-by must be non-empty')
    ev = COMMON.load_json(eval_path)
    if not isinstance(ev, dict) or not ev.get('specId') or not isinstance(ev.get('hashes'), dict):
        raise ValueError(f'{eval_path}: invalid handoff evaluation report')

    fresh = evaluate_handoff(data_dir, spec_path, token_audit_path, a11y_audit_path, glossary_path)
    if ev.get('hashes') != fresh['hashes'] or ev.get('specId') != fresh['specId']:
        return {'approved': False, 'code': 'eval_stale', 'detail': 'Source spec, token-audit, a11y-audit, or glossary changed after evaluation; re-run evaluate first'}
    if (
        ev.get('evalHash') != fresh['evalHash']
        or ev.get('hardBlockers') != fresh['hardBlockers']
        or ev.get('waivableExceptions') != fresh['waivableExceptions']
        or ev.get('passed') != fresh['passed']
    ):
        return {'approved': False, 'code': 'eval_tampered', 'detail': 'eval.json does not match recomputed evaluation result; re-run evaluate cleanly'}

    if fresh['hardBlockers']:
        return {'approved': False, 'code': 'hard_blockers_present', 'hardBlockers': fresh['hardBlockers']}

    needed_scopes = sorted({str(w.get('scope', '')) for w in fresh['waivableExceptions'] if w.get('scope')})
    provided_scopes = sorted({s.strip() for s in (waiver_scopes or []) if s.strip()})
    if needed_scopes:
        if not waiver_reason.strip():
            return {'approved': False, 'code': 'waiver_reason_required', 'requiredScopes': needed_scopes}
        missing_scopes = [s for s in needed_scopes if s not in provided_scopes]
        unknown_scopes = [s for s in provided_scopes if s not in needed_scopes]
        if missing_scopes or unknown_scopes:
            return {'approved': False, 'code': 'waiver_scope_mismatch', 'missingScopes': missing_scopes, 'unknownScopes': unknown_scopes}
    elif provided_scopes or waiver_reason.strip():
        return {'approved': False, 'code': 'unexpected_waiver', 'detail': 'Spec passed cleanly with zero waivable exceptions; omit --waiver-reason/--waiver-scope'}

    locks_path = data_dir / 'approvals/handoff-locks.json'
    store = COMMON.load_json(locks_path)
    lock_record = {
        'specId': fresh['specId'], 'title': fresh['title'],
        'approvedAt': COMMON.now_iso(), 'approvedBy': approved_by.strip(),
        'evalHash': fresh['evalHash'], 'hashes': fresh['hashes'],
        'waivedScopes': provided_scopes if needed_scopes else [],
        'waiverReason': waiver_reason.strip() if needed_scopes else '',
    }
    store.setdefault('locks', {})[fresh['specId']] = lock_record
    COMMON.atomic_write_json(locks_path, store)
    COMMON.append_jsonl(data_dir / 'approvals/handoff-lock-history.jsonl', lock_record)
    return {'approved': True, 'lock': lock_record}


def verify_handoff(
    data_dir: Path,
    spec_path: Path,
    token_audit_path: Path,
    a11y_audit_path: Path,
    glossary_path: Path | None = None,
) -> dict[str, Any]:
    COMMON.ensure_data_dir(data_dir)
    spec = COMMON.load_json(spec_path)
    if not isinstance(spec, dict):
        raise ValueError(f'{spec_path}: expected JSON object')
    spec_id = COMMON.validate_slug(spec.get('specId'), 'specId')
    store = COMMON.load_json(data_dir / 'approvals/handoff-locks.json')
    lock = store.get('locks', {}).get(spec_id)
    if not isinstance(lock, dict):
        return {'verified': False, 'code': 'no_approval_lock', 'specId': spec_id, 'detail': 'No human approval lock recorded for this specId'}

    _, glossary_hash = _load_effective_glossary(data_dir, glossary_path)
    cur = {
        'specHash': COMMON.sha256_file(spec_path),
        'tokenAuditHash': COMMON.sha256_file(token_audit_path),
        'a11yAuditHash': COMMON.sha256_file(a11y_audit_path),
        'glossaryHash': glossary_hash,
    }
    pinned = lock.get('hashes', {}) if isinstance(lock.get('hashes'), dict) else {}
    mismatches = [k for k, v in cur.items() if pinned.get(k) != v]
    if mismatches:
        return {
            'verified': False, 'code': 'hash_mismatch', 'specId': spec_id, 'tamperedArtifacts': mismatches,
            'detail': f'Approved handoff bundle drifted after lock ({", ".join(mismatches)}); re-evaluate and re-approve',
        }
    return {
        'verified': True, 'specId': spec_id, 'approvedBy': lock.get('approvedBy', ''),
        'approvedAt': lock.get('approvedAt', ''), 'evalHash': lock.get('evalHash', ''),
        'waivedScopes': lock.get('waivedScopes', []), 'waiverReason': lock.get('waiverReason', ''),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Developer handoff, UX copy, and parity QA gate for product-design.')
    sub = parser.add_subparsers(dest='cmd', required=True)

    p_ev = sub.add_parser('evaluate', help='Evaluate handoff spec against token audit, a11y audit, glossary, and parity QA.')
    p_ev.add_argument('data_dir')
    p_ev.add_argument('--spec', required=True)
    p_ev.add_argument('--token-audit', required=True)
    p_ev.add_argument('--a11y-audit', required=True)
    p_ev.add_argument('--glossary')
    p_ev.add_argument('--out')

    p_app = sub.add_parser('approve', help='Lock an approved handoff bundle with sha256 pins after human confirmation.')
    p_app.add_argument('data_dir')
    p_app.add_argument('--spec', required=True)
    p_app.add_argument('--token-audit', required=True)
    p_app.add_argument('--a11y-audit', required=True)
    p_app.add_argument('--eval', required=True)
    p_app.add_argument('--glossary')
    p_app.add_argument('--approved-by', required=True)
    p_app.add_argument('--waiver-reason', default='')
    p_app.add_argument('--waiver-scope', action='append', default=[])

    p_ver = sub.add_parser('verify-handoff', help='Verify zero tamper drift against the recorded approval lock.')
    p_ver.add_argument('data_dir')
    p_ver.add_argument('--spec', required=True)
    p_ver.add_argument('--token-audit', required=True)
    p_ver.add_argument('--a11y-audit', required=True)
    p_ver.add_argument('--glossary')

    args = parser.parse_args(argv)
    try:
        data_dir = Path(args.data_dir)
        g_path = Path(args.glossary) if args.glossary else None
        if args.cmd == 'evaluate':
            report = evaluate_handoff(data_dir, Path(args.spec), Path(args.token_audit), Path(args.a11y_audit), g_path)
            out_path = Path(args.out) if args.out else (data_dir / f'reports/handoff-{report["specId"]}.json')
            COMMON.atomic_write_json(out_path, report)
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return 0 if report['passed'] else 2
        if args.cmd == 'approve':
            res = approve_handoff(data_dir, Path(args.spec), Path(args.token_audit), Path(args.a11y_audit), Path(args.eval), args.approved_by, g_path, args.waiver_reason, args.waiver_scope)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return 0 if res['approved'] else 2
        res = verify_handoff(data_dir, Path(args.spec), Path(args.token_audit), Path(args.a11y_audit), g_path)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res['verified'] else 2
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
