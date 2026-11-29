# Explicit Product Management Checklists & Rubrics

Every implicit PM obligation is codified here and enforced across `roadmap_engine.py`, `spec_gate.py`, `metrics_and_decisions.py`, and both `shadcn/ui` boards.

---

## 1. 10-Item PRD Specification Gate (`prdChecklist`)

Enforced deterministically by `scripts/spec_gate.py`. Every key must be `"pass"` (or `"waive"` with non-empty `waiverReason` **only** where waivable).

| # | Key | Waivable? | Requirement |
|---|---|---|---|
| 1 | `problem_grounded` | **No** | Problem statement cites concrete evidence sources (research, tickets, or metrics) |
| 2 | `explicit_non_goals` | **No** | At least 2 explicit `nonGoals` with rationale to block scope creep |
| 3 | `p0_ruthless_cap` | **No** | P0 scope stripped to true MVP (non-empty P0s, realistic P0 share) |
| 4 | `testable_acceptance_criteria` | **No** | Every P0/P1 requirement has unambiguous, testable Given/When/Then or checklist criteria |
| 5 | `success_metrics_quantified` | **No** | Both `leading` and `lagging` metrics declare numeric baselines, targets, and eval windows |
| 6 | `user_stories_persona_scoped` | Yes (scoped) | User stories target concrete personas (not generic "user") with clear outcome |
| 7 | `edge_and_error_cases` | Yes (scoped) | Empty, error, permission, and boundary behaviors explicitly specified |
| 8 | `dependencies_mapped` | Yes (scoped) | Cross-team, technical, and external dependencies listed with owners |
| 9 | `rollout_and_rollback_plan` | Yes (scoped) | Phasing, feature flags, and rollback trigger documented |
| 10 | `open_questions_triaged` | Yes (scoped) | Non-blocking questions have owners and target resolution dates (blocking questions must be resolved) |

---

## 2. Roadmap Capacity & Health Thresholds

| Metric | Healthy Band | Warning / Blocker Rule |
|---|---|---|
| Sprint / `Now` Load Ratio (`committed / netCapacity`) | `<= 80%` | `80–85%` warning (`thin_capacity_buffer`); `> 85%` hard blocker (`capacity_overcommitted`) |
| Portfolio Allocation (`feature / tech_health / unplanned`) | `~70% / 20% / 10%` | `tech_health < 10%` emits `tech_health_underallocated` warning |
| PRD P0 Ratio (when total requirements `>= 4`) | `<= 70%` | `> 70%` flags `p0_inflation` (requires scope cut or scoped waiver) |
| Dependency Graph | Acyclic DAG, `dep.targetDate <= item.needByDate` | Cycles (`circular_dependency`), missing refs (`dangling_dependency`), and `deadline_inversion` are hard blockers |

---

## 3. G/Y/R Status & ROAM Risk Rubrics

| Status | Honest Criteria | Watermelon Anti-Pattern (Blocked / requires `status_color` waiver) |
|---|---|---|
| **GREEN** | On track to hit targets; zero blocked critical items; zero North Star `MISS` | Declaring `GREEN` when a `now` item is `blocked` or a North Star metric is `MISS` |
| **YELLOW** | Risk materialized or pace lagging; mitigation owned and active | Hiding behind `GREEN` until a deadline is already missed |
| **RED** | Off track; unmitigated blocker or missed commitment needing escalation/scope cut | Presenting `RED` without explicit ask and options |

**ROAM Risk Categories**: `resolved` (closed with evidence), `owned` (active owner + mitigation plan), `accepted` (explicit rationale to proceed without mitigation), `mitigated` (residual risk lowered to acceptable band).

---

## 4. OKR Grading Scale

- **`0.70 – 1.00` (`achieved`)**: Target met or strong stretch outcome delivered.
- **`0.40 – 0.69` (`progress`)**: Meaningful progress, short of target—inspect bottlenecks.
- **`0.00 – 0.39` (`missed`)**: Did not move the needle—re-evaluate hypothesis or resourcing.

---

## 5. ADR Required Fields

Every entry recorded via `metrics_and_decisions.py record-adr` must include: `adrId` (`ADR-###`), `title`, `status` (`proposed` | `accepted` | `deprecated` | `superseded`), `owner`, `context`, `decision`, `consequences`, and at least one `alternativesConsidered` entry.
