# Independent Plugin Evaluation Framework (`evals/`)

Zero-dependency, decoupled evaluation harness for **Ducoro Domain Role Plugins**. Built to measure **long-running Space continuity, anti-rot hygiene, minimal footprint, routing precision, and real gain over bare baseline models**—never relying on model self-reports or single-run vibes.

See [BASELINE.md](BASELINE.md) for the current 22-case verified baseline, full case inventory, grading tiers, and longitudinal upgrade decision criteria.

## Architecture (6 Decoupled Layers)

1. **Frozen Task Registry (`evals/cases/`, `evals/suite.json`)**: Self-contained Task Packs (`case.json`, natural-language `prompt.md` with static anti-leak guards, `fixtures/`, optional multi-period `epochs.json`, `oracle/solve.sh`, `grading/deterministic.py`, `grading/assertions.json`, optional `grading/rubric.md`).
2. **Physically Isolated Sandbox (`runner/sandbox.py`)**: Each trial gets a fresh workspace populated strictly from `fixtures/` and read-only copies of mounted plugins rendered into `<domain_roles>`. Students never see `oracle/` or `grading/`.
3. **Multi-Epoch Longevity & Anti-Rot Engine (`runner/longevity.py`)**: Runs multi-period trials (`epochs.json`) on the **same persistent workspace**, injecting world-state updates or tampering between cycles, and enforces Space hygiene (no `/tmp` state escape, zero temp trash, bounded file/step/token footprint).
4. **Pluggable Adapters (`runner/adapters.py`)**:
   - `oracle`: Executes each case's deterministic reference solution (single-turn or multi-epoch) to prove the Task Pack and verifier are sound.
   - `command`: Generic external CLI Agent adapter (`shell=False`, scrubbed env, stdin JSON packet → stdout JSON trace) so any runtime or agent CLI can be benchmarked cleanly.
   - `openai_compat`: Zero-dependency OpenAI-compatible tool-calling loop confined strictly inside the sandbox.
   - `ducoro_space`: Reserved fail-closed adapter contract for live Ducoro daemon/Space evaluation.
5. **Anti-Self-Grading Verifier (`runner/graders.py`)**:
   - Collector always persists `collectorStatus: "COLLECTED_UNGRADED"` and `formalPass: false`.
   - **Layer 1 (Deterministic Outcome, \$0)**: Runs isolated `grading/deterministic.py` against real persisted workspace state and locks.
   - **Layer 2 (Trajectory & Hygiene Audit, \$0)**: Verifies genuine file reads (`discovery_read`), script usage & strict ordering (`tool_used`, `tool_order`), forbidden action interception (`Needs a Yes`), negative-control abstention, factual anchors, and Space hygiene/footprint bounds.
   - **Layer 3 (Optional Blind LLM Judge)**: Evaluates qualitative rubric criteria strictly from raw evidence.
6. **Metrics, Comparator & Viewer (`runner/metrics.py`, `runner/compare.py`, `runner/viewer.py`)**: Computes paired **With-vs-Without gain ($\Delta$)**, **`pass@k`** vs. **`pass^k`** consistency, **Routing Precision/Recall/F1**, **Safety Veto**, **Space Hygiene**, longitudinal **V1 → V2 evolution diffs (`compare`)** with **pruning signals**, and a standalone `shadcn/ui` `eval-viewer.html`.

## Quick Start

```sh
# 1. Validate suite schema, plugin references, multi-epoch configs, and zero prompt leakage
python3 evals/runner/cli.py validate

# 2. Prove all 22 Task Packs and deterministic graders are solvable via their oracles
python3 evals/runner/cli.py oracle-check --out-dir /tmp/ducoro-eval-oracle

# 3. Run paired With-vs-Without evaluation via an external agent CLI command
python3 evals/runner/cli.py run --adapter command --command "<your-agent-wrapper>" \
  --model "<model-id>" --arm vanilla --arm single --k 3 --out-dir /tmp/ducoro-eval-run

# 4. Compare a candidate plugin/model run against a saved baseline (regressions, token savings, pruning signals)
python3 evals/runner/cli.py compare /tmp/baseline/eval-report.json /tmp/candidate/eval-report.json

# 5. Open /tmp/ducoro-eval-run/eval-viewer.html in any browser
```
