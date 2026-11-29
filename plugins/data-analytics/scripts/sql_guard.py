#!/usr/bin/env python3
"""Dialect-aware read-only SQL static auditor blocking DDL/DML writes and analytical traps."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_common():
    import importlib.util
    full = '_data_analytics_da_common'
    if full in sys.modules:
        return sys.modules[full]
    spec = importlib.util.spec_from_file_location(full, SCRIPT_DIR / 'da_common.py')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full] = mod
    spec.loader.exec_module(mod)
    return mod


COMMON = _load_common()

VALID_DIALECTS = {'postgres', 'snowflake', 'bigquery', 'redshift', 'databricks', 'duckdb', 'sqlite'}
BACKSLASH_ESCAPE_DIALECTS = {'bigquery', 'databricks', 'snowflake', 'redshift'}
DOLLAR_QUOTE_DIALECTS = {'postgres', 'duckdb'}
MUTATING_KEYWORDS = (
    'DROP', 'DELETE', 'TRUNCATE', 'ALTER', 'UPDATE', 'INSERT', 'MERGE',
    'GRANT', 'REVOKE', 'CREATE', 'COPY', 'CALL', 'EXEC', 'EXECUTE',
    'DO', 'ATTACH', 'DETACH', 'PRAGMA', 'VACUUM', 'INSTALL', 'LOAD',
    'EXPORT', 'IMPORT', 'UNLOAD', 'RENAME',
)
REPLACE_INTO_RE = re.compile(r'\bREPLACE\s+INTO\b', re.I)
TABLE_REF_RE = re.compile(r'\b(?:FROM|JOIN)\s+([A-Za-z0-9_."`]+)', re.I)
SELECT_STAR_RE = re.compile(r'\bSELECT\b[^;]*?(?:^|[,\s])(?:[A-Za-z0-9_]+\.)?\*(?!\s*\))', re.I)
AVG_OF_AVG_RE = re.compile(r'\bAVG\s*\(\s*[A-Za-z0-9_.]*(?:rate|ratio|pct|percent|avg|mean|conversion|ctr|cvr|margin)[A-Za-z0-9_]*\s*\)', re.I)
COUNT_STAR_RE = re.compile(r'\bCOUNT\s*\(\s*\*\s*\)', re.I)
SUM_AGG_RE = re.compile(r'\bSUM\s*\(', re.I)
COUNT_DISTINCT_RE = re.compile(r'\bCOUNT\s*\(\s*DISTINCT\b', re.I)
CTE_GROUP_BY_RE = re.compile(r'\bWITH\b[\s\S]*?\bGROUP\s+BY\b', re.I)
JOIN_RE = re.compile(r'\bJOIN\b', re.I)
CASE_ZERO_GUARD_RE = re.compile(r'\bCASE\s+WHEN\b[^;]*?(?:=\s*0|!=\s*0|<>\s*0|>\s*0)\s+THEN\b', re.I)
WHERE_CLAUSE_RE = re.compile(r'\bWHERE\b([\s\S]*?)(?:\b(?:GROUP\s+BY|ORDER\s+BY|HAVING|QUALIFY|LIMIT|UNION|INTERSECT|EXCEPT)\b|;|$)', re.I)
DATE_TOKEN_RE = re.compile(r'\b(?:[a-z0-9_]*_)?(?:date|time|day|month|year|created_at|updated_at|event_ts|timestamp|dt|partition_date|event_date)\b', re.I)
DOLLAR_TAG_RE = re.compile(r'\$([A-Za-z_][A-Za-z0-9_]*)?\$')


def lex_sql(sql: str, dialect: str) -> tuple[str, str, list[dict[str, Any]]]:
    """Return (cleaned_no_strings_or_comments, no_comments_only, lex_blockers). Fail-closed on unclosed tokens."""
    cleaned: list[str] = []
    no_comments: list[str] = []
    blockers: list[dict[str, Any]] = []
    i, n = 0, len(sql)
    allow_bs = dialect in BACKSLASH_ESCAPE_DIALECTS
    allow_dq = dialect in DOLLAR_QUOTE_DIALECTS

    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ''
        # Line comment --
        if ch == '-' and nxt == '-':
            i += 2
            while i < n and sql[i] != '\n':
                i += 1
            cleaned.append(' ')
            no_comments.append(' ')
            continue
        # Block comment /* ... */
        if ch == '/' and nxt == '*':
            i += 2
            closed = False
            while i + 1 < n:
                if sql[i] == '*' and sql[i + 1] == '/':
                    i += 2
                    closed = True
                    break
                i += 1
            if not closed:
                blockers.append({'code': 'unclosed_sql_comment', 'detail': 'Unclosed /* block comment in SQL'})
                break
            cleaned.append(' ')
            no_comments.append(' ')
            continue
        # Postgres/DuckDB dollar-quoted string $tag$...$tag$
        if allow_dq and ch == '$':
            m = DOLLAR_TAG_RE.match(sql, i)
            if m:
                tag = m.group(0)
                end = sql.find(tag, i + len(tag))
                if end == -1:
                    blockers.append({'code': 'unclosed_sql_quote', 'detail': f'Unclosed dollar-quoted string {tag}'})
                    break
                no_comments.append(sql[i:end + len(tag)])
                cleaned.append("''")
                i = end + len(tag)
                continue
        # Single-quoted string (with Postgres E'...' or dialect backslash escapes)
        if ch == "'":
            is_e_str = i > 0 and sql[i - 1] in {'e', 'E'} and (i == 1 or not (sql[i - 2].isalnum() or sql[i - 2] == '_'))
            use_bs = allow_bs or (dialect == 'postgres' and is_e_str)
            start = i
            i += 1
            closed = False
            while i < n:
                if use_bs and sql[i] == '\\' and i + 1 < n:
                    i += 2
                    continue
                if sql[i] == "'" and i + 1 < n and sql[i + 1] == "'":
                    i += 2
                    continue
                if sql[i] == "'":
                    i += 1
                    closed = True
                    break
                i += 1
            if not closed:
                blockers.append({'code': 'unclosed_sql_quote', 'detail': 'Unclosed single-quoted SQL string'})
                break
            no_comments.append(sql[start:i])
            cleaned.append("''")
            continue
        # Double-quoted identifier or string (BigQuery/Databricks/SQLite allow string literals in "...")
        if ch == '"':
            start = i
            i += 1
            closed = False
            while i < n:
                if allow_bs and sql[i] == '\\' and i + 1 < n:
                    i += 2
                    continue
                if sql[i] == '"' and i + 1 < n and sql[i + 1] == '"':
                    i += 2
                    continue
                if sql[i] == '"':
                    i += 1
                    closed = True
                    break
                i += 1
            if not closed:
                blockers.append({'code': 'unclosed_sql_quote', 'detail': 'Unclosed double-quoted SQL literal/identifier'})
                break
            tok = sql[start:i]
            no_comments.append(tok)
            cleaned.append('""' if dialect in {'bigquery', 'databricks', 'sqlite'} else tok)
            continue
        # Backtick identifier (BigQuery / Databricks / SQLite)
        if ch == '`':
            start = i
            i += 1
            closed = False
            while i < n:
                if allow_bs and sql[i] == '\\' and i + 1 < n:
                    i += 2
                    continue
                if sql[i] == '`':
                    i += 1
                    closed = True
                    break
                i += 1
            if not closed:
                blockers.append({'code': 'unclosed_sql_quote', 'detail': 'Unclosed backtick SQL identifier'})
                break
            tok = sql[start:i]
            no_comments.append(tok)
            cleaned.append(tok)
            continue
        cleaned.append(ch)
        no_comments.append(ch)
        i += 1

    return ''.join(cleaned), ''.join(no_comments), blockers


def _split_statements(cleaned_sql: str) -> list[str]:
    return [stmt.strip() for stmt in cleaned_sql.split(';') if stmt.strip()]


def _has_unguarded_division(cleaned_sql: str) -> bool:
    for m in re.finditer(r'/\s*([A-Za-z_(][A-Za-z0-9_.\s(]*)', cleaned_sql):
        rhs = m.group(1).strip().upper()
        if rhs.startswith('NULLIF') or rhs.startswith('SAFE_DIVIDE') or rhs.startswith('CASE'):
            continue
        # Check if wrapped inside CASE WHEN ... (> 0 | != 0 | <> 0 | = 0) THEN ... END
        prefix = cleaned_sql[max(0, m.start() - 120):m.start()]
        if CASE_ZERO_GUARD_RE.search(prefix) and not re.search(r'\bEND\b', prefix.split('CASE')[-1], re.I):
            continue
        return True
    return False


def _has_where_date_filter(cleaned_sql: str) -> bool:
    for m in WHERE_CLAUSE_RE.finditer(cleaned_sql):
        clause = m.group(1)
        if DATE_TOKEN_RE.search(clause):
            return True
    return False


def _normalize_filter_expr(text: str) -> str:
    s = re.sub(r'\s+', ' ', text.lower()).strip()
    s = re.sub(r'\s*(=|!=|<>|>=|<=|>|<)\s*', r'\1', s)
    return s


def _check_dialect(cleaned_sql: str, dialect: str) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    if dialect == 'bigquery':
        if re.search(r'\bILIKE\b', cleaned_sql, re.I):
            issues.append({'code': 'dialect_mismatch', 'dialect': dialect, 'detail': 'BigQuery does not support ILIKE; use LOWER(col) LIKE ...'})
        if re.search(r"\bDATE_TRUNC\s*\(\s*''\s*,", cleaned_sql, re.I):
            issues.append({'code': 'dialect_mismatch', 'dialect': dialect, 'detail': 'BigQuery DATE_TRUNC takes (date_expr, PART), not (\'part\', date_expr)'})
    if dialect in {'postgres', 'sqlite', 'redshift'}:
        if re.search(r'\bSAFE_DIVIDE\s*\(', cleaned_sql, re.I):
            issues.append({'code': 'dialect_mismatch', 'dialect': dialect, 'detail': f'{dialect} does not support BigQuery SAFE_DIVIDE(); use x / NULLIF(y, 0)'})
    if dialect in {'postgres', 'sqlite'}:
        if re.search(r'\bQUALIFY\b', cleaned_sql, re.I):
            issues.append({'code': 'dialect_mismatch', 'dialect': dialect, 'detail': f'{dialect} does not support QUALIFY; wrap window filter in a CTE'})
    if dialect == 'sqlite':
        if re.search(r'\bDATE_TRUNC\s*\(', cleaned_sql, re.I):
            issues.append({'code': 'dialect_mismatch', 'dialect': dialect, 'detail': 'SQLite does not support DATE_TRUNC(); use strftime()'})
    return issues


def audit_sql(
    data_dir: Path,
    sql_path: Path,
    dialect: str,
    require_date_filter: bool = False,
) -> dict[str, Any]:
    COMMON.ensure_data_dir(data_dir)
    d = dialect.strip().lower()
    if d not in VALID_DIALECTS:
        raise ValueError(f'Invalid dialect {dialect!r}; expected one of {sorted(VALID_DIALECTS)}')
    if not sql_path.is_file():
        raise ValueError(f'{sql_path}: SQL file not found')

    raw_sql = sql_path.read_text(encoding='utf-8')
    cleaned, no_comments, lex_blockers = lex_sql(raw_sql, d)
    stmts = _split_statements(cleaned)

    hard: list[dict[str, Any]] = list(lex_blockers)
    warnings: list[dict[str, Any]] = []

    if not stmts and not hard:
        hard.append({'code': 'empty_sql', 'detail': 'SQL file contains no executable statements'})

    for idx, stmt in enumerate(stmts, start=1):
        if REPLACE_INTO_RE.search(stmt):
            hard.append({'code': 'mutating_sql_statement', 'statementIndex': idx, 'keyword': 'REPLACE INTO',
                         'detail': f'Statement {idx} contains mutating SQL REPLACE INTO; read-only queries only'})
            continue
        for kw in MUTATING_KEYWORDS:
            if re.search(rf'\b{kw}\b', stmt, re.I):
                hard.append({
                    'code': 'mutating_sql_statement', 'statementIndex': idx, 'keyword': kw,
                    'detail': f'Statement {idx} contains mutating/write SQL keyword {kw!r}; read-only queries only',
                })
                break

    if len(stmts) > 1:
        warnings.append({'code': 'multi_statement_sql', 'statementCount': len(stmts),
                         'detail': f'SQL file has {len(stmts)} statements; prefer single read-only query per artifact'})

    hard.extend(_check_dialect(cleaned, d))

    if SELECT_STAR_RE.search(cleaned):
        warnings.append({'code': 'select_star_usage', 'detail': 'Avoid SELECT * in analytical queries; enumerate columns explicitly'})
    if _has_unguarded_division(cleaned):
        warnings.append({'code': 'unguarded_division', 'detail': 'Division operator "/" detected without NULLIF/SAFE_DIVIDE/CASE zero guard'})
    if AVG_OF_AVG_RE.search(cleaned):
        warnings.append({'code': 'avg_of_averages_risk', 'detail': 'AVG() applied to a rate/ratio/pct column; recompute SUM(num)/NULLIF(SUM(den),0) instead'})
    if JOIN_RE.search(cleaned) and (COUNT_STAR_RE.search(cleaned) or SUM_AGG_RE.search(cleaned)) and not COUNT_DISTINCT_RE.search(cleaned) and not CTE_GROUP_BY_RE.search(cleaned):
        warnings.append({'code': 'join_explosion_risk', 'detail': 'JOIN combined with COUNT(*)/SUM(...) without COUNT(DISTINCT ...) or pre-aggregated CTE; verify cardinality'})

    if require_date_filter and not _has_where_date_filter(cleaned):
        warnings.append({'code': 'missing_date_partition_filter', 'detail': 'Query missing explicit date/partition filter in WHERE clause'})

    sem_path = data_dir / 'semantic-context.json'
    sem = COMMON.load_json(sem_path) if sem_path.is_file() else {}
    raw_tables = sem.get('tables', {}) if isinstance(sem, dict) and isinstance(sem.get('tables'), dict) else {}
    tables_cfg = {str(k).strip().lower(): v for k, v in raw_tables.items() if isinstance(v, dict)}
    referenced_tables = sorted({
        m.group(1).strip('"`').split('.')[-1].lower()
        for m in TABLE_REF_RE.finditer(cleaned)
    })
    norm_sql = _normalize_filter_expr(no_comments)
    for tbl in referenced_tables:
        tinfo = tables_cfg.get(tbl)
        if not tinfo:
            continue
        for filt in tinfo.get('standardFilters', []) if isinstance(tinfo.get('standardFilters'), list) else []:
            norm_f = _normalize_filter_expr(str(filt))
            if norm_f and norm_f not in norm_sql:
                warnings.append({
                    'code': 'missing_standard_filters', 'table': tbl, 'missingFilter': str(filt),
                    'detail': f'Query references "{tbl}" without mandatory semantic-context filter: {filt}',
                })

    return {
        'schemaVersion': '1.0.0', 'generatedAt': COMMON.now_iso(), 'dialect': d,
        'sqlFile': sql_path.name, 'sourceHash': COMMON.sha256_file(sql_path),
        'referencedTables': referenced_tables, 'statementCount': len(stmts),
        'passed': len(hard) == 0,
        'summary': {'hardBlockerCount': len(hard), 'warningCount': len(warnings)},
        'hardBlockers': hard, 'warnings': warnings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Read-only dialect-aware SQL static auditor.')
    sub = parser.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('audit')
    p.add_argument('data_dir')
    p.add_argument('--sql', required=True)
    p.add_argument('--dialect', required=True, choices=sorted(VALID_DIALECTS))
    p.add_argument('--require-date-filter', action='store_true')
    p.add_argument('--out')
    args = parser.parse_args(argv)
    try:
        dd = Path(args.data_dir)
        rep = audit_sql(dd, Path(args.sql), args.dialect, args.require_date_filter)
        out_p = Path(args.out) if args.out else (dd / 'reports/sql-audit.json')
        COMMON.atomic_write_json(out_p, rep)
        print(json.dumps(rep, indent=2, ensure_ascii=False))
        return 0 if rep['passed'] else 2
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
