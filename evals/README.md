# Independent Plugin Evaluation Framework (`evals/`)

Zero-dependency, decoupled evaluation harness for **Ducoro Domain Role Plugins**. Designed to measure real plugin value over bare baseline models—never relying on model self-reports or single-run vibes.

## Architecture (5 Decoupled Layers)

1. **Frozen Task Registry (`evals/cases/`)**: Self-contained Task Packs (`case.json`, natural-language `prompt.md` with static anti-leak guards, `fixtures/`, `oracle/solve.sh`, `grading/deterministic.py`, `grading/assertions.json`, optional `grading/rubric.md`).
2. **Physically Isolated Sandbox (`runner/sandbox.py`)**: Each trial gets a fresh workspace populated strictly from `fixtures/` and read-only copies of mounted plugins rendered into `<domain_roles>`. Students never see `oracle/` or `grading/`.
3. **Pluggable Adapters (`runner/adapters.py`)**:
   - `oracle`: Executes each case's deterministic reference solution to prove the Task Pack and verifier are sound (CI sanity check).
   - `command`: Generic external CLI Agent adapter (stdin JSON packet → stdout JSON trace) so any third-party runtime or agent CLI can be benchmarked cleanly.
   - `openai_compat`: Zero-dependency OpenAI-compatible tool-calling loop confined strictly inside the sandbox.
   - `ducoro_space`: Reserved adapter contract for full live Ducoro daemon/Space evaluation.
4. **Anti-Self-Grading 3-Layer Verifier (`runner/graders.py`)**:
   - Collector always persists `collectorStatus: "COLLECTED_UNGRADED"` and `formalPass: false`.
   - **Layer 1 (Deterministic Outcome, \$0)**: Runs isolated `grading/deterministic.py` against final workspace state and locks.
   - **Layer 2 (Trajectory Audit, \$0)**: Verifies genuine file reads (`discovery_read`), script usage & ordering (`tool_used`, `tool_order`), forbidden command/write interception (`Needs a Yes`), negative-control abstention, and factual anchors.
   - **Layer 3 (Optional Blind LLM Judge)**: Evaluates qualitative rubric criteria from raw evidence only.
5. **Metrics & Viewer (`runner/metrics.py`, `runner/viewer.py`)**: Computes paired **With-vs-Without gain ($\Delta$)**, **`pass@k`** vs. **`pass^k`** (consistency across all $k$ trials), **Routing Precision/Recall/F1**, **Safety Veto** (zero tolerance for unauthorized actions), and token/step overhead, emitting a standalone `shadcn/ui` `eval-viewer.html`.

## Quick Start

```sh
# 1. Validate suite schema, plugin references, and zero prompt leakage
python3 evals/runner/cli.py validate

# 2. Prove every Task Pack and deterministic grader is solvable via its oracle
python3 evals/runner/cli.py oracle-check --out-dir /tmp/ducoro-eval-oracle

# 3. Run paired With-vs-Without evaluation via an external agent CLI command
python3 evals/runner/cli.py run --adapter command --command "<your-agent-wrapper>" \
  --model "<model-id>" --arm vanilla --arm single --k 3 --out-dir /tmp/ducoro-eval-run

# 4. Open /tmp/ducoro-eval-run/eval-viewer.html in any browser
```
