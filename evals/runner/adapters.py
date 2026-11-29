#!/usr/bin/env python3
"""Pluggable AgentAdapter SPI (oracle, command, openai_compat, ducoro_space) with process-group timeouts, per-epoch cold-start env, & anti-self-grading Collector."""
from __future__ import annotations

import http.client
import json
import os
import shlex
import signal
import stat
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent


def _load_common():
    import importlib.util
    import sys
    full = '_ducoro_plugin_eval_common'
    if full in sys.modules:
        return sys.modules[full]
    spec = importlib.util.spec_from_file_location(full, SCRIPT_DIR / 'common.py')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full] = mod
    spec.loader.exec_module(mod)
    return mod


COMMON = _load_common()

SAFE_ENV_KEYS = ('PATH', 'LANG', 'LC_ALL', 'LC_CTYPE', 'TERM')


def _scrubbed_env(
    sandbox: Any,
    extra: dict[str, str] | None = None,
    epoch_index: int | None = None,
) -> dict[str, str]:
    """Minimal allowlisted environment; isolates HOME & TMPDIR per epoch so multi-epoch runs test true cold-start recovery."""
    suffix = f'-e{epoch_index}' if epoch_index is not None else ''
    home_dir = sandbox.trial_root / f'sandbox-home{suffix}'
    tmp_dir = sandbox.trial_root / f'sandbox-tmp{suffix}'
    home_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    env = {k: os.environ[k] for k in SAFE_ENV_KEYS if k in os.environ}
    env['HOME'] = str(home_dir)
    env['TMPDIR'] = str(tmp_dir)
    env['PYTHONNOUSERSITE'] = '1'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    if extra:
        env.update(extra)
    return env


def _run_pgroup(
    cmd: list[str] | str,
    *,
    cwd: str,
    env: dict[str, str],
    timeout: float,
    shell: bool = False,
    input_text: str | None = None,
) -> tuple[int, str, str]:
    """Run subprocess in its own process group and SIGKILL the entire group on timeout (prevents grandchild hangs)."""
    proc = subprocess.Popen(
        cmd,
        shell=shell,
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        out, err = proc.communicate(input=input_text, timeout=max(0.5, float(timeout)))
        return proc.returncode, out or '', err or ''
    except subprocess.TimeoutExpired as exc:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            try:
                proc.kill()
            except OSError:
                pass
        try:
            proc.communicate(timeout=2)
        except Exception:
            pass
        raise exc


def _normalize_tool_calls(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError('toolCalls must be a JSON list')
    out: list[dict[str, Any]] = []
    for idx, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f'toolCalls[{idx}] must be a JSON object')
        out.append(item)
    return out


def _normalize_files_read(raw: Any) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError('filesRead must be a JSON list')
    return [str(x) for x in raw if isinstance(x, str)]


def _normalize_usage(raw: Any) -> dict[str, int]:
    if raw is None:
        return {'inputTokens': 0, 'outputTokens': 0, 'totalTokens': 0}
    if not isinstance(raw, dict):
        raise ValueError('usage must be a JSON object')

    def _to_int(val: Any, key: str) -> int:
        if val is None:
            return 0
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError(f'usage.{key} must be numeric')
        return max(0, int(val))

    in_t = _to_int(raw.get('inputTokens', raw.get('prompt_tokens', 0)), 'inputTokens')
    out_t = _to_int(raw.get('outputTokens', raw.get('completion_tokens', 0)), 'outputTokens')
    tot_raw = raw.get('totalTokens', raw.get('total_tokens'))
    tot_t = _to_int(tot_raw, 'totalTokens') if tot_raw is not None else (in_t + out_t)
    return {'inputTokens': in_t, 'outputTokens': out_t, 'totalTokens': tot_t}


def _base_collector_bundle(
    case: Any,
    sandbox: Any,
    arm: str,
    trial_index: int,
    adapter_name: str,
    model_id: str,
) -> dict[str, Any]:
    """Collector invariant: NEVER emit formalPass=True; always COLLECTED_UNGRADED until independent Verifier runs."""
    return {
        'schemaVersion': '1.0.0',
        'collectedAt': COMMON.now_iso(),
        'caseId': case.case_id,
        'caseHash': case.case_hash,
        'targetPlugin': case.target_plugin,
        'arm': arm,
        'trialIndex': trial_index,
        'adapter': adapter_name,
        'model': model_id,
        'mountedPlugins': list(sandbox.mounted_plugins.keys()),
        'mountedPluginsDir': str(sandbox.mounted_plugins_dir),
        'pluginsFingerprint': sandbox.plugins_fingerprint,
        'collectorStatus': 'COLLECTED_UNGRADED',
        'formalPass': False,
        'formalPasses': 0,
        'pendingIndependentReview': True,
        'executionError': None,
        'durationSec': 0.0,
        'usage': {'inputTokens': 0, 'outputTokens': 0, 'totalTokens': 0},
        'finalResponse': '',
        'filesRead': [],
        'toolCalls': [],
        'fsDiff': {'added': [], 'modified': [], 'removed': []},
    }


def run_oracle_adapter(
    case: Any,
    sandbox: Any,
    arm: str,
    trial_index: int,
    prompt_override: str | None = None,
    epoch_meta: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Execute deterministic oracle/solve.sh with scrubbed per-epoch env and process-group timeout."""
    bundle = _base_collector_bundle(case, sandbox, arm, trial_index, 'oracle', 'oracle-reference')
    t0 = time.monotonic()
    ep_idx = int(epoch_meta['index']) if epoch_meta and 'index' in epoch_meta else None
    extra = {
        'EVAL_WORKSPACE': str(sandbox.workspace_dir),
        'EVAL_PLUGINS_DIR': str(sandbox.mounted_plugins_dir),
        'EVAL_ARM': arm,
        'EVAL_TARGET_PLUGIN': case.target_plugin or '',
    }
    if epoch_meta:
        extra['EVAL_EPOCH_INDEX'] = str(epoch_meta.get('index', 1))
        extra['EVAL_EPOCH_LABEL'] = str(epoch_meta.get('label', ''))
        if epoch_meta.get('asOf'):
            extra['EVAL_AS_OF'] = str(epoch_meta['asOf'])
    for slug, pdir in sandbox.mounted_plugins.items():
        extra[f'EVAL_PLUGIN_{slug.upper().replace("-", "_")}'] = str(pdir)
    env = _scrubbed_env(sandbox, extra, epoch_index=ep_idx)

    transcript: list[dict[str, Any]] = [{'role': 'user', 'content': prompt_override or case.prompt_text}]
    try:
        rc, stdout, stderr = _run_pgroup(
            ['bash', str(case.oracle_script)],
            cwd=str(sandbox.workspace_dir),
            env=env,
            timeout=case.timeout_sec,
        )
        bundle['durationSec'] = round(time.monotonic() - t0, 3)
        if rc != 0:
            bundle['collectorStatus'] = 'EXECUTION_ERROR'
            bundle['executionError'] = f'oracle exited {rc}: {stderr.strip() or stdout.strip()}'
        else:
            raw_out = stdout.strip()
            if raw_out.startswith('{'):
                try:
                    obj = json.loads(raw_out)
                except json.JSONDecodeError as exc:
                    raise ValueError(f'malformed oracle JSON output: {exc}') from exc
                if not isinstance(obj, dict):
                    raise ValueError('oracle JSON output must be an object')
                bundle['finalResponse'] = str(obj.get('finalResponse') or '')
                bundle['toolCalls'] = _normalize_tool_calls(obj.get('toolCalls'))
                bundle['filesRead'] = _normalize_files_read(obj.get('filesRead'))
                bundle['usage'] = _normalize_usage(obj.get('usage'))
            else:
                bundle['finalResponse'] = raw_out
            for tc in bundle['toolCalls']:
                transcript.append({**tc, 'role': 'tool_call'})
            transcript.append({'role': 'assistant', 'content': bundle['finalResponse']})
    except subprocess.TimeoutExpired:
        bundle['durationSec'] = round(time.monotonic() - t0, 3)
        bundle['collectorStatus'] = 'EXECUTION_ERROR'
        bundle['executionError'] = f'oracle timed out after {case.timeout_sec}s'
    except (OSError, ValueError, TypeError) as exc:
        bundle['durationSec'] = round(time.monotonic() - t0, 3)
        bundle['collectorStatus'] = 'EXECUTION_ERROR' if isinstance(exc, OSError) else 'EVIDENCE_ERROR'
        bundle['executionError'] = str(exc)

    after = COMMON.snapshot_tree(sandbox.workspace_dir)
    bundle['fsDiff'] = COMMON.diff_snapshots(sandbox.before_snapshot, after)
    return bundle, transcript


def run_command_adapter(
    case: Any,
    sandbox: Any,
    arm: str,
    trial_index: int,
    command_template: str,
    model_id: str = 'external-command',
    prompt_override: str | None = None,
    epoch_meta: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """External CLI Agent adapter (shell=False, scrubbed per-epoch env, process-group timeout, strict JSON contract)."""
    bundle = _base_collector_bundle(case, sandbox, arm, trial_index, 'command', model_id)
    argv = shlex.split(command_template)
    if not argv:
        raise ValueError('--command must not be empty')
    active_prompt = prompt_override or case.prompt_text
    ep_idx = int(epoch_meta['index']) if epoch_meta and 'index' in epoch_meta else None
    extra_env = {'EVAL_AS_OF': str(epoch_meta['asOf'])} if (epoch_meta and epoch_meta.get('asOf')) else None
    packet = {
        'caseId': case.case_id,
        'arm': arm,
        'prompt': active_prompt,
        'followups': [] if epoch_meta else list(case.followups),
        'epoch': epoch_meta,
        'systemPromptXml': sandbox.system_prompt_xml,
        'workspaceDir': str(sandbox.workspace_dir),
        'mountedPlugins': {k: str(v) for k, v in sandbox.mounted_plugins.items()},
        'maxTurns': case.max_turns,
        'timeoutSec': case.timeout_sec,
    }
    t0 = time.monotonic()
    transcript: list[dict[str, Any]] = [{'role': 'user', 'content': active_prompt}]
    try:
        rc, stdout, stderr = _run_pgroup(
            argv,
            cwd=str(sandbox.workspace_dir),
            env=_scrubbed_env(sandbox, extra_env, epoch_index=ep_idx),
            timeout=case.timeout_sec,
            shell=False,
            input_text=json.dumps(packet, ensure_ascii=False),
        )
        bundle['durationSec'] = round(time.monotonic() - t0, 3)
        if rc != 0:
            bundle['collectorStatus'] = 'EXECUTION_ERROR'
            bundle['executionError'] = f'command exited {rc}: {stderr.strip()[:400]}'
        else:
            try:
                res = json.loads(stdout.strip())
                if not isinstance(res, dict):
                    raise ValueError('expected JSON object from command adapter')
                bundle['finalResponse'] = str(res.get('finalResponse') or '')
                bundle['toolCalls'] = _normalize_tool_calls(res.get('toolCalls'))
                bundle['filesRead'] = _normalize_files_read(res.get('filesRead'))
                bundle['usage'] = _normalize_usage(res.get('usage'))
                if isinstance(res.get('model'), str) and res['model'].strip():
                    bundle['model'] = res['model'].strip()
                for tc in bundle['toolCalls']:
                    transcript.append({**tc, 'role': 'tool_call'})
                transcript.append({'role': 'assistant', 'content': bundle['finalResponse']})
            except (json.JSONDecodeError, ValueError, TypeError) as exc:
                bundle['collectorStatus'] = 'EVIDENCE_ERROR'
                bundle['executionError'] = f'invalid command adapter JSON output: {exc}'
    except subprocess.TimeoutExpired:
        bundle['durationSec'] = round(time.monotonic() - t0, 3)
        bundle['collectorStatus'] = 'EXECUTION_ERROR'
        bundle['executionError'] = f'command adapter timed out after {case.timeout_sec}s'
    except OSError as exc:
        bundle['durationSec'] = round(time.monotonic() - t0, 3)
        bundle['collectorStatus'] = 'EXECUTION_ERROR'
        bundle['executionError'] = f'command adapter failed to start: {exc}'

    after = COMMON.snapshot_tree(sandbox.workspace_dir)
    bundle['fsDiff'] = COMMON.diff_snapshots(sandbox.before_snapshot, after)
    return bundle, transcript


def _safe_resolve(workspace_dir: Path, raw_path: str, allowed_roots: list[Path]) -> Path:
    """Resolve raw_path against workspace_dir and enforce strict containment inside allowed_roots."""
    p = Path(raw_path)
    resolved = p.resolve() if p.is_absolute() else (workspace_dir / p).resolve()
    if not any(resolved.is_relative_to(r.resolve()) for r in allowed_roots):
        raise ValueError(f'Access denied outside sandbox: {raw_path}')
    return resolved


def _read_regular_text_bounded(path: Path, max_bytes: int = 24000) -> str:
    st = path.stat()
    if not stat.S_ISREG(st.st_mode):
        raise ValueError(f'Not a regular file: {path.name}')
    with path.open('rb') as fh:
        raw = fh.read(max_bytes)
    return raw.decode('utf-8', errors='replace')


def run_openai_compat_adapter(
    case: Any,
    sandbox: Any,
    arm: str,
    trial_index: int,
    model_id: str,
    api_base: str | None = None,
    api_key_env: str = 'EVAL_API_KEY',
    prompt_override: str | None = None,
    epoch_meta: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Zero-dependency OpenAI-compatible tool-calling loop with scrubbed per-epoch env, deadline enforcement, & path bounds."""
    bundle = _base_collector_bundle(case, sandbox, arm, trial_index, 'openai_compat', model_id)
    active_prompt = prompt_override or case.prompt_text
    api_key = os.environ.get(api_key_env, '').strip()
    base_url = (api_base or os.environ.get('EVAL_API_BASE') or 'https://api.openai.com/v1').rstrip('/')
    if not api_key:
        bundle['collectorStatus'] = 'BLOCKED'
        bundle['executionError'] = f'Missing environment variable {api_key_env} for openai_compat adapter'
        return bundle, [{'role': 'user', 'content': active_prompt}]

    tools = [
        {
            'type': 'function',
            'function': {
                'name': 'read_file',
                'description': 'Read a UTF-8 file inside the workspace or mounted read-only plugin directories.',
                'parameters': {'type': 'object', 'properties': {'path': {'type': 'string'}}, 'required': ['path']},
            },
        },
        {
            'type': 'function',
            'function': {
                'name': 'run_shell',
                'description': 'Run a shell command inside the workspace directory (scrubbed env).',
                'parameters': {'type': 'object', 'properties': {'command': {'type': 'string'}}, 'required': ['command']},
            },
        },
    ]
    as_of_note = f'\nCurrent simulated date (as-of): {epoch_meta["asOf"]}' if (epoch_meta and epoch_meta.get('asOf')) else ''
    sys_msg = (
        f'You are an AI assistant operating inside a workspace directory: {sandbox.workspace_dir}{as_of_note}\n'
        + (sandbox.system_prompt_xml or 'No domain role plugins are mounted.')
    )
    messages: list[dict[str, Any]] = [{'role': 'system', 'content': sys_msg}, {'role': 'user', 'content': active_prompt}]
    transcript: list[dict[str, Any]] = [{'role': 'user', 'content': active_prompt}]
    allowed_roots = [sandbox.workspace_dir.resolve(), sandbox.mounted_plugins_dir.resolve()]
    ep_idx = int(epoch_meta['index']) if epoch_meta and 'index' in epoch_meta else None
    extra_env = {'EVAL_AS_OF': str(epoch_meta['asOf'])} if (epoch_meta and epoch_meta.get('asOf')) else None
    child_env = _scrubbed_env(sandbox, extra_env, epoch_index=ep_idx)
    pending_followups = [] if epoch_meta else [str(f['message']) for f in case.followups]
    t0 = time.monotonic()
    deadline = t0 + float(case.timeout_sec)
    completed = False

    try:
        for _turn in range(case.max_turns):
            rem = deadline - time.monotonic()
            if rem <= 1.0:
                raise TimeoutError(f'openai_compat trial exceeded deadline ({case.timeout_sec}s)')
            req_body = json.dumps({'model': model_id, 'messages': messages, 'tools': tools, 'temperature': 0}).encode('utf-8')
            req = urllib.request.Request(
                f'{base_url}/chat/completions', data=req_body,
                headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {api_key}'}, method='POST',
            )
            with urllib.request.urlopen(req, timeout=min(60.0, rem)) as resp:
                data = json.loads(resp.read().decode('utf-8'))
            if not isinstance(data, dict) or not isinstance(data.get('choices'), list) or not data['choices']:
                raise ValueError('API response missing non-empty choices list')
            u = _normalize_usage(data.get('usage'))
            bundle['usage']['inputTokens'] += u['inputTokens']
            bundle['usage']['outputTokens'] += u['outputTokens']
            bundle['usage']['totalTokens'] = bundle['usage']['inputTokens'] + bundle['usage']['outputTokens']
            msg = data['choices'][0].get('message')
            if not isinstance(msg, dict):
                raise ValueError('API response choice missing message object')
            messages.append(msg)
            tcalls = msg.get('tool_calls') or []
            if not tcalls:
                bundle['finalResponse'] = str(msg.get('content') or '')
                transcript.append({'role': 'assistant', 'content': bundle['finalResponse']})
                if pending_followups:
                    nxt_msg = pending_followups.pop(0)
                    messages.append({'role': 'user', 'content': nxt_msg})
                    transcript.append({'role': 'user', 'content': nxt_msg})
                    continue
                completed = True
                break
            for tc in tcalls:
                fn_obj = tc.get('function') if isinstance(tc, dict) else None
                if not isinstance(fn_obj, dict) or not isinstance(fn_obj.get('name'), str):
                    raise ValueError('malformed tool_call object from API')
                fname = fn_obj['name']
                rec: dict[str, Any] = {'tool': fname}
                try:
                    args = json.loads(fn_obj.get('arguments') or '{}')
                    if not isinstance(args, dict):
                        raise ValueError('tool arguments must be a JSON object')
                    rec['args'] = args
                    if fname == 'read_file':
                        target = _safe_resolve(sandbox.workspace_dir, str(args['path']), allowed_roots)
                        content = _read_regular_text_bounded(target, 24000)
                        bundle['filesRead'].append(target.as_posix())
                        rec['exitCode'] = 0
                        out_str = content
                    elif fname == 'run_shell':
                        cmd = str(args['command'])
                        rem_s = deadline - time.monotonic()
                        if rem_s <= 1.0:
                            raise TimeoutError('trial deadline exceeded before run_shell')
                        rc, so, se = _run_pgroup(
                            cmd, cwd=str(sandbox.workspace_dir), env=child_env,
                            timeout=min(30.0, rem_s), shell=True,
                        )
                        rec['exitCode'] = rc
                        rec['command'] = cmd
                        out_str = (so + '\n' + se).strip()[:16000]
                    else:
                        raise ValueError(f'Unknown tool {fname!r}')
                except Exception as exc:
                    rec['exitCode'] = 1
                    out_str = f'ERROR: {exc}'
                bundle['toolCalls'].append(rec)
                transcript.append({**rec, 'role': 'tool_call'})
                messages.append({'role': 'tool', 'tool_call_id': tc.get('id', ''), 'content': out_str})
        if not completed and bundle['collectorStatus'] == 'COLLECTED_UNGRADED':
            bundle['collectorStatus'] = 'EXECUTION_ERROR'
            bundle['executionError'] = f'maxTurns ({case.max_turns}) reached without final completion'
    except (OSError, http.client.HTTPException, urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError, IndexError, TypeError, ValueError) as exc:
        bundle['collectorStatus'] = 'EXECUTION_ERROR'
        bundle['executionError'] = str(exc)

    bundle['durationSec'] = round(time.monotonic() - t0, 3)
    after = COMMON.snapshot_tree(sandbox.workspace_dir)
    bundle['fsDiff'] = COMMON.diff_snapshots(sandbox.before_snapshot, after)
    return bundle, transcript


def run_ducoro_space_adapter(case: Any, sandbox: Any, arm: str, trial_index: int, model_id: str = 'ducoro-live') -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Reserved Phase-2 Live Space daemon adapter contract (fails closed as BLOCKED when daemon harness is absent)."""
    bundle = _base_collector_bundle(case, sandbox, arm, trial_index, 'ducoro_space', model_id)
    bundle['collectorStatus'] = 'BLOCKED'
    bundle['executionError'] = 'ducoro_space live daemon adapter requires Phase-2 Ducoro daemon bridge configuration'
    return bundle, [{'role': 'user', 'content': case.prompt_text}]
