# Roadmap, Capacity, Metrics, OKRs, ADRs & Stakeholder Comms

## 1. Roadmap, Prioritization & Sprint Capacity (`scripts/roadmap_engine.py`)

Never eyeball priority scores, capacity math, or dependency chains:
1. **Exact `Decimal` RICE & ICE scoring**:
   - `RICE = (reach * impact * confidence) / effort` (`effort > 0` required; `confidence` normalized to `0..1`, rejecting out-of-range values).
   - `ICE = impact * confidence * ease` (each in `1..10` for pure ICE items; if an item provides RICE `reach` with `confidence` in `0..1` and no separate `iceConfidence`, `confidence * 10` is scaled automatically).
   - Every item declares `horizon` (`now`/`next`/`later`), `status` (`not_started`/`in_progress`/`at_risk`/`blocked`/`completed`/`cut`), `category` (`feature`/`tech_health`/`unplanned`), `owner`, `effort`, and optional `needByDate` / `targetDate` / `dependencies[]`.
2. **Sprint / period capacity guard**:
   - Computes `netCapacity` from each team member's `availableDays * allocationFactor * pointsPerDay` (defaults: `allocationFactor=0.7`, `pointsPerDay=1`) or explicit `capacityPoints` shorthand, and compares `committedLoad` (all active `now` / sprint items) against `netCapacity * maxSprintLoadPct` (default `85%`, warning above `warnSprintLoadPct` `80%`; `0` capacity with `>0` load always hard-blocks).
   - Checks portfolio allocation against configurable targets (default `70%` feature / `20%` tech health / `10%` unplanned), surfacing `tech_health_underallocated` warnings when tech health drops below floor.
3. **Dependency DAG & deadline checks (hard blockers)**:
   - `circular_dependency`: DFS detects any cycle (`A -> B -> A`).
   - `dangling_dependency`: Referencing an unknown roadmap item ID.
   - `deadline_inversion`: Upstream dependency's `targetDate` is strictly later than downstream item's `needByDate` or `targetDate`.
   - `missing_owner` / `overdue_active_item`: Active `now` items with blank owners or past target dates.
4. **Snapshot diff (`--prev-snapshot`)**: Tracks added/removed/reprioritized/slipped items and emits `noMaterialChange` for quiet recurring sweeps.

## 2. Metrics Scorecard, OKRs & ADRs (`scripts/metrics_and_decisions.py`)

- **`scorecard`**: Computes exact `Decimal` period delta, percentage change, attainment vs. target, and honest health status (`ON_TRACK`, `AT_RISK`, `MISS`) for North Star and L1 metrics (supporting `higher_is_better` and `lower_is_better` polarity). Grades OKRs on `0.00–1.00` (`< 0.40 missed`, `0.40–0.69 progress`, `>= 0.70 achieved`) and flags output-only or baseline-less KRs.
- **`record-adr`**: Appends immutable Architecture/Product Decision Records (`ADR-###`) to `decisions/adr-log.jsonl` with `status` (`proposed`/`accepted`/`deprecated`/`superseded`), `context`, `decision`, `consequences`, `alternativesConsidered`, and optional `supersededBy`.

## 3. Anti-Watermelon Stakeholder Updates (`gate-update` / `approve-update` / `verify-update`)

Tailor length and altitude to the audience (`executive` <= 300 words, `engineering`, `cross_functional`, `customer`, `board`), while enforcing objective safety guards:
1. **Anti-watermelon guard (`watermelon_status`)**: If the update declares `statusColor: "GREEN"` while the linked `roadmap-audit.json` has blocked/overcommitted critical items OR `metrics-scorecard.json` has a `MISS` on a North Star / critical metric, the gate blocks `GREEN` (forces honest `YELLOW`/`RED` or explicit scoped waiver).
2. **Customer leak guard (`internal_leak_in_customer_update`)**: For `audience: "customer"`, blocks internal ticket IDs (`ENG-123`, `JIRA-45`, `LINEAR-9`), internal Slack/PR links, placeholder text (`TBD`/`[TODO]`), and unapproved internal jargon terms.
3. **Specific asks & risk mitigations**: Risks (`ROAM`: `resolved`/`owned`/`accepted`/`mitigated`) must name an owner or mitigation; executive/board asks must include a concrete deadline.
4. **Hash-pinned send lock**: `approve-update` recomputes `gate-update` fresh and pins `updateHash`, `roadmapAuditHash`, and `scorecardHash`; `verify-update` blocks sending if any byte changed after sign-off.
