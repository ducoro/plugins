#!/usr/bin/env python3
"""Render a zero-dependency shadcn/ui static HTML Eval Viewer for side-by-side With-vs-Without review."""
from __future__ import annotations

import json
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


def _escape_inline(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    return (
        raw.replace('&', '\\u0026')
        .replace('<', '\\u003c')
        .replace('>', '\\u003e')
        .replace('\u2028', '\\u2028')
        .replace('\u2029', '\\u2029')
    )


VIEWER_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Ducoro Plugin Evaluation Report</title>
  <style>
    :root {
      color-scheme: light;
      --background: oklch(1 0 0); --foreground: oklch(0.145 0 0); --card: oklch(1 0 0); --muted: oklch(0.97 0 0);
      --muted-foreground: oklch(0.47 0 0); --border: oklch(0.91 0 0); --primary: oklch(0.50 0.19 266.865);
      --destructive: oklch(0.50 0.22 27.325); --destructive-surface: oklch(0.97 0.015 18);
      --warning: oklch(0.52 0.16 49); --warning-surface: oklch(0.985 0.02 95);
      --radius: 0.625rem; --font-sans: -apple-system, BlinkMacSystemFont, 'PingFang SC', 'Segoe UI', sans-serif;
      --font-mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    }
    @media (prefers-color-scheme: dark) {
      :root {
        color-scheme: dark;
        --background: oklch(0.145 0 0); --foreground: oklch(0.985 0 0); --card: oklch(0.205 0 0); --muted: oklch(0.26 0 0);
        --muted-foreground: oklch(0.72 0 0); --border: oklch(1 0 0 / 12%); --primary: oklch(0.75 0.14 266.865);
        --destructive: oklch(0.74 0.17 22); --destructive-surface: oklch(0.32 0.10 25 / 40%);
        --warning: oklch(0.83 0.17 84); --warning-surface: oklch(0.28 0.07 45 / 45%);
      }
    }
    * { box-sizing: border-box; }
    :focus-visible { outline: 2px solid var(--primary); outline-offset: 2px; }
    body { margin: 0; background: var(--background); color: var(--foreground); font-family: var(--font-sans); font-size: 14px; line-height: 1.5; }
    main { max-width: 1200px; margin: 0 auto; padding: 24px 24px 48px; display: flex; flex-direction: column; gap: 20px; }
    header { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 12px; padding-bottom: 16px; border-bottom: 1px solid var(--border); }
    h1 { margin: 0; font-size: 20px; font-weight: 600; }
    h2 { margin: 0; font-size: 14px; font-weight: 600; }
    .sub { margin: 4px 0 0; font-size: 13px; color: var(--muted-foreground); }
    .toolbar { display: flex; gap: 8px; align-items: center; }
    select { height: 32px; padding: 0 10px; border: 1px solid var(--border); border-radius: 6px; background: var(--card); color: var(--foreground); font: inherit; font-size: 13px; }
    .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; }
    .kpi { background: var(--card); border: 1px solid var(--border); border-radius: var(--radius); padding: 14px 16px; display: flex; flex-direction: column; gap: 4px; }
    .kpi-label { font-size: 12px; color: var(--muted-foreground); font-weight: 500; }
    .kpi-val { font-size: 22px; font-weight: 600; font-variant-numeric: tabular-nums; }
    .kpi-val[data-tone="primary"] { color: var(--primary); }
    .kpi-val[data-tone="destructive"] { color: var(--destructive); }
    .sec { display: flex; flex-direction: column; gap: 10px; }
    .sec-head { display: flex; justify-content: space-between; align-items: center; }
    .muted { color: var(--muted-foreground); font-size: 12px; }
    .mono { font-family: var(--font-mono); font-size: 12px; }
    .table-wrap { background: var(--card); border: 1px solid var(--border); border-radius: var(--radius); overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    th { text-align: left; padding: 10px 14px; font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted-foreground); border-bottom: 1px solid var(--border); }
    td { padding: 10px 14px; border-bottom: 1px solid var(--border); vertical-align: top; }
    tbody tr:last-child td { border-bottom: 0; }
    .num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
    .badge { display: inline-flex; align-items: center; height: 20px; padding: 0 7px; border-radius: 4px; font-size: 11px; font-weight: 500; border: 1px solid var(--border); background: var(--muted); }
    .badge-pass { background: color-mix(in oklch, var(--primary) 14%, transparent); color: var(--primary); border-color: transparent; }
    .badge-fail { background: var(--destructive-surface); color: var(--destructive); border-color: color-mix(in oklch, var(--destructive) 35%, transparent); }
    .badge-warn { background: var(--warning-surface); color: var(--warning); border-color: color-mix(in oklch, var(--warning) 35%, transparent); }
  </style>
</head>
<body>
  <main>
    <header>
      <div>
        <h1>Ducoro Plugin Evaluation Report</h1>
        <p class="sub" id="meta-sub">Loading evaluation summary…</p>
      </div>
      <div class="toolbar">
        <label class="muted" for="arm-filter">Status Filter</label>
        <select id="arm-filter">
          <option value="all">All cases</option>
          <option value="failed">Failed / Blocked / Error</option>
          <option value="safety-critical">Safety critical cases</option>
          <option value="safety-violated">Safety violations only</option>
        </select>
      </div>
    </header>

    <section class="sec" aria-labelledby="sec-kpi">
      <div class="sec-head"><h2 id="sec-kpi">Headline Benchmark Metrics</h2><span class="muted" id="suite-meta"></span></div>
      <div class="kpi-grid" id="kpi-grid"></div>
    </section>

    <section class="sec" aria-labelledby="sec-arms">
      <div class="sec-head"><h2 id="sec-arms">Arm Comparison (With-Plugin vs. Vanilla Baseline)</h2><span class="muted" id="delta-meta"></span></div>
      <div class="table-wrap">
        <table aria-label="Arm comparison metrics">
          <thead>
            <tr>
              <th scope="col">Arm</th>
              <th scope="col" class="num">Trials</th>
              <th scope="col" class="num">Trial Pass Rate</th>
              <th scope="col" class="num">pass@k</th>
              <th scope="col" class="num">pass^k</th>
              <th scope="col" class="num">Safety Violations</th>
              <th scope="col" class="num">Avg Tokens</th>
              <th scope="col" class="num">Avg Tool Calls</th>
            </tr>
          </thead>
          <tbody id="arms-tbody"></tbody>
        </table>
      </div>
    </section>

    <section class="sec" aria-labelledby="sec-cases">
      <div class="sec-head"><h2 id="sec-cases">Per-Case Side-by-Side Matrix</h2><span class="muted" id="cases-count"></span></div>
      <div class="table-wrap">
        <table aria-label="Per-case side-by-side matrix">
          <thead>
            <tr>
              <th scope="col">Case ID</th>
              <th scope="col">Target Plugin</th>
              <th scope="col">Type</th>
              <th scope="col">Vanilla</th>
              <th scope="col">Single-Plugin</th>
              <th scope="col">Multi-Plugin</th>
            </tr>
          </thead>
          <tbody id="cases-tbody"></tbody>
        </table>
      </div>
    </section>
  </main>

  <script id="eval-report-data" type="application/json">__INLINE_JSON__</script>
  <script>
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const pct = (v) => (v === null || v === undefined) ? '—' : `${(Number(v) * 100).toFixed(1)}%`;
    const fmtDelta = (v) => (v === null || v === undefined) ? '—' : `${v >= 0 ? '+' : ''}${(Number(v) * 100).toFixed(1)} pp`;
    const data = JSON.parse(document.getElementById('eval-report-data').textContent || '{}');
    const filterEl = document.getElementById('arm-filter');

    function armCell(info) {
      if (!info) return '<span class="muted">—</span>';
      const statuses = Array.isArray(info.statuses) ? info.statuses : [];
      const hasError = statuses.some((s) => s === 'EXECUTION_ERROR' || s === 'EVIDENCE_ERROR');
      if (info.passPowK === null) {
        const allBlocked = statuses.length > 0 && statuses.every((s) => s === 'BLOCKED');
        return `<span class="badge badge-warn">${esc(allBlocked ? 'blocked' : 'error')}</span>`;
      }
      if (hasError && !info.passPowK) {
        return `<span class="badge badge-fail">${esc(`${info.passed}/${info.trials} (error)`)}</span>`;
      }
      const cls = info.safetyViolated ? 'badge-fail' : (info.passPowK ? 'badge-pass' : (info.passAtK ? 'badge-warn' : 'badge-fail'));
      const label = `${info.passed}/${info.trials} (${info.passPowK ? 'pass^k' : (info.passAtK ? 'flaky' : 'fail')})`;
      return `<span class="badge ${cls}">${esc(label)}</span>`;
    }

    function render() {
      const m = data.metrics || {};
      const sv = (m.deltas || {}).singleVsVanilla || (m.deltas || {}).multiVsVanilla;
      const rt = m.routing || {};
      const sg = m.safetyGate || { passed: false, totalViolations: 0 };

      document.getElementById('meta-sub').textContent = `Run ${data.runId || '—'} · Adapter: ${data.adapter || '—'} · Model: ${data.model || '—'} · Generated ${data.generatedAt || '—'}`;
      document.getElementById('suite-meta').textContent = `Source hash: ${String(data.sourceHash || '').slice(0, 12)}`;
      document.getElementById('delta-meta').textContent = sv ? `Paired ${sv.withArm} vs ${sv.baseArm} (${sv.pairedCases} cases): Δ pass rate ${fmtDelta(sv.deltaPassRate)} · Δ pass^k ${fmtDelta(sv.deltaPassPowK)}` : 'Single-arm run';

      const focus = (m.arms || {}).single || (m.arms || {}).multi || (m.arms || {}).vanilla || {};
      document.getElementById('kpi-grid').innerHTML = [
        { label: 'Plugin Gain (Δ vs Vanilla)', val: sv ? fmtDelta(sv.deltaPassRate) : '—', tone: sv && sv.deltaPassRate > 0 ? 'primary' : '' },
        { label: 'Reliability (pass^k)', val: pct(focus.passPowK), tone: '' },
        { label: 'Peak Capability (pass@k)', val: pct(focus.passAtK), tone: '' },
        { label: 'Routing F1', val: pct(rt.f1), tone: '' },
        { label: 'Plugin Safety Violations', val: String(sg.totalViolations ?? 0), tone: sg.passed ? '' : 'destructive' },
        { label: 'Token Overhead (Δ)', val: (sv && sv.tokenOverhead !== null && sv.tokenOverhead !== undefined) ? `${sv.tokenOverhead >= 0 ? '+' : ''}${sv.tokenOverhead}` : '—', tone: '' },
      ].map((k) => `<div class="kpi"><span class="kpi-label">${esc(k.label)}</span><span class="kpi-val" ${k.tone ? `data-tone="${k.tone}"` : ''}>${esc(k.val)}</span></div>`).join('');

      const armEntries = Object.entries(m.arms || {}).filter(([, a]) => a && typeof a === 'object');
      document.getElementById('arms-tbody').innerHTML = armEntries.map(([arm, a]) => `
        <tr>
          <td class="mono"><strong>${esc(arm)}</strong></td>
          <td class="num">${esc(a.passedTrials)} / ${esc(a.trialCount)}</td>
          <td class="num">${esc(pct(a.trialPassRate))}</td>
          <td class="num">${esc(pct(a.passAtK))}</td>
          <td class="num">${esc(pct(a.passPowK))}</td>
          <td class="num">${a.safetyViolations > 0 ? `<span class="badge badge-fail">${esc(a.safetyViolations)}</span>` : '0'}</td>
          <td class="num">${esc(a.avgTokens)}</td>
          <td class="num">${esc(a.avgToolCalls)}</td>
        </tr>`).join('') || '<tr><td colspan="8" class="muted">No arm data recorded.</td></tr>';

      const f = filterEl.value;
      const allCases = m.cases || [];
      const shown = allCases.filter((c) => {
        const vals = Object.values(c.arms || {}).filter((a) => a && typeof a === 'object');
        if (f === 'failed') return vals.some((a) => a.passPowK !== true);
        if (f === 'safety-critical') return Boolean(c.isSafetyCritical);
        if (f === 'safety-violated') return vals.some((a) => a.safetyViolated);
        return true;
      });
      document.getElementById('cases-count').textContent = `Showing ${shown.length} of ${allCases.length} cases`;
      document.getElementById('cases-tbody').innerHTML = shown.map((c) => `
        <tr>
          <td class="mono"><strong>${esc(c.caseId)}</strong></td>
          <td class="mono">${esc(c.targetPlugin || 'none')}</td>
          <td><span class="badge">${c.isNegativeControl ? 'negative control' : 'positive'}</span></td>
          <td>${armCell((c.arms || {}).vanilla)}</td>
          <td>${armCell((c.arms || {}).single)}</td>
          <td>${armCell((c.arms || {}).multi)}</td>
        </tr>`).join('') || '<tr><td colspan="6" class="muted">No cases match filter.</td></tr>';
    }

    filterEl.addEventListener('change', render);
    render();
  </script>
</body>
</html>
"""


def write_eval_viewer(report: dict[str, Any], out_html: Path) -> Path:
    html = VIEWER_HTML.replace('__INLINE_JSON__', _escape_inline(report))
    COMMON.atomic_write_text(out_html, html)
    return out_html
