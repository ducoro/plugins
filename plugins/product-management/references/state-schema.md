# Product Management State Schema & Exit Codes

## Directory Layout (`<data-dir>`)

```text
<data-dir>/
├── pm-config.json                        # Capacity caps, P0 ratio cap, OKR/metric thresholds
├── reports/
│   ├── roadmap-audit.json                # Latest RICE/ICE, capacity, DAG & diff report
│   ├── spec-<specId>.json                # Latest PRD evaluation report(s)
│   ├── metrics-scorecard.json            # Latest Decimal metrics & OKR grading report
│   └── update-<updateId>.json            # Latest stakeholder update gate report(s)
├── decisions/
│   └── adr-log.jsonl                     # Append-only Architecture/Product Decision Records
└── approvals/
    ├── spec-locks.json                   # Tamper-proof sha256 PRD approval locks
    ├── spec-lock-history.jsonl           # Append-only PRD approval & waiver history
    ├── update-locks.json                 # Tamper-proof sha256 stakeholder update send locks
    └── update-lock-history.jsonl         # Append-only update approval history
```

## 1. `pm-config.json`

```json
{
  "schemaVersion": "1.0.0",
  "maxSprintLoadPct": 85,
  "warnSprintLoadPct": 80,
  "minTechHealthPct": 10,
  "maxP0SharePct": 70,
  "minNonGoals": 2,
  "execUpdateMaxWords": 300,
  "metricAtRiskRatio": 0.9,
  "metricMissRatio": 0.75
}
```

## 2. `roadmap.json` (Input to `roadmap_engine.py audit`)

```json
{
  "roadmapId": "q4-product-roadmap",
  "asOf": "2026-11-29",
  "sprintName": "Sprint 24",
  "teamCapacity": [
    { "member": "Alice", "availableDays": 8, "allocationFactor": 0.7, "pointsPerDay": 2, "notes": "2d PTO" },
    { "member": "Bob", "capacityPoints": 14, "notes": "Direct point shorthand" }
  ],
  "items": [
    {
      "id": "RM-01",
      "title": "Workspace SSO SAML",
      "horizon": "now",
      "status": "in_progress",
      "category": "feature",
      "owner": "Alice",
      "effort": 12,
      "reach": 800,
      "impact": 2,
      "confidence": 0.8,
      "ease": 6,
      "targetDate": "2026-12-12",
      "needByDate": "2026-12-15",
      "dependencies": []
    }
  ]
}
```

## 3. `prd-spec.json` (Input to `spec_gate.py`)

```json
{
  "specId": "sso-saml-v1",
  "title": "Enterprise SSO (SAML 2.0) v1",
  "owner": "Product Lead",
  "asOf": "2026-11-29",
  "roadmapItemId": "RM-01",
  "problemStatement": "Enterprise admins require centralized SAML SSO; 14 enterprise deals stalled in Q3 without it.",
  "evidenceSources": ["Q3 enterprise win/loss notes", "14 blocked CRM opportunities"],
  "goals": [
    { "id": "G-1", "type": "business", "statement": "Unblock 80% of SSO-gated enterprise evaluations within 60 days" }
  ],
  "nonGoals": [
    { "item": "SCIM automated deprovisioning", "rationale": "Deferred to v2 after SAML adoption reaches 10 orgs" },
    { "item": "Self-hosted LDAP bridge", "rationale": "Low enterprise demand (<5% of pipeline)" }
  ],
  "requirements": [
    {
      "id": "REQ-1",
      "priority": "P0",
      "summary": "Org admin configures IdP metadata XML and tests login before enforcing SSO",
      "acceptanceCriteria": [
        "Given valid SAML 2.0 XML, when admin clicks Test SSO, then test succeeds within 5 seconds and logs actor/timestamp.",
        "Given malformed XML, when admin submits, then inline validation names the missing entityID without saving."
      ]
    },
    {
      "id": "REQ-2",
      "priority": "P1",
      "summary": "Fallback break-glass owner login when IdP is unreachable",
      "acceptanceCriteria": [
        "Given IdP returns HTTP 5xx, when org owner uses recovery token, then owner signs in and receives audit email."
      ]
    }
  ],
  "successMetrics": [
    { "name": "SSO setup completion rate", "kind": "leading", "baseline": 0, "target": 80, "unit": "%", "evalWindow": "14d post-launch" },
    { "name": "Enterprise trial-to-paid conversion", "kind": "lagging", "baseline": 18, "target": 30, "unit": "%", "evalWindow": "60d post-launch" }
  ],
  "openQuestions": [
    { "id": "Q-1", "question": "Confirm session TTL cap with Security", "owner": "Security", "blocking": false, "status": "open" }
  ],
  "prdChecklist": {
    "problem_grounded": { "status": "pass" },
    "explicit_non_goals": { "status": "pass" },
    "p0_ruthless_cap": { "status": "pass" },
    "testable_acceptance_criteria": { "status": "pass" },
    "success_metrics_quantified": { "status": "pass" },
    "user_stories_persona_scoped": { "status": "pass" },
    "edge_and_error_cases": { "status": "pass" },
    "dependencies_mapped": { "status": "pass" },
    "rollout_and_rollback_plan": { "status": "pass" },
    "open_questions_triaged": { "status": "pass" }
  }
}
```

## 4. `metrics.json` & `update.json` (Inputs to `metrics_and_decisions.py`)

`metrics.json`:
```json
{
  "asOf": "2026-11-29",
  "period": "2026-W48",
  "metrics": [
    { "id": "NSM-1", "name": "Weekly Active Teams (3+ contributors)", "tier": "north_star", "polarity": "higher_is_better", "current": 420, "previous": 380, "target": 450, "unit": "teams" },
    { "id": "L1-ERR", "name": "Checkout Error Rate", "tier": "l1", "polarity": "lower_is_better", "current": 0.8, "previous": 1.2, "target": 1.0, "unit": "%" }
  ],
  "okrs": [
    {
      "objectiveId": "OBJ-1",
      "objective": "Make daily collaboration indispensable",
      "keyResults": [
        { "id": "KR-1", "title": "Lift D30 retention from 40% to 55%", "baseline": 40, "current": 51, "target": 55, "unit": "%", "outcomeBased": true }
      ]
    }
  ]
}
```

`update.json`:
```json
{
  "updateId": "w48-exec-update",
  "audience": "executive",
  "cadence": "weekly",
  "asOf": "2026-11-29",
  "statusColor": "YELLOW",
  "tldr": "SSO SAML on track for Dec 12; onboarding activation missed target by 4pp due to mobile signup bug.",
  "body": "Shipped workspace audit logs. Mitigation underway for mobile signup fix by Dec 3.",
  "risks": [
    { "summary": "Mobile signup regression reduces activation", "roam": "owned", "owner": "Eng Lead", "mitigation": "Hotfix PR #412 queued for Dec 3" }
  ],
  "asks": [
    { "ask": "Approve deferring SCIM to Q1", "needByDate": "2026-12-04" }
  ]
}
```

## 5. Exit Codes (Uniform Across All Scripts)

- `0`: Gate/audit passed with zero hard blockers.
- `2`: Deterministic gate blocked (`passed: false`, capacity overcommitted, circular/inverted dependency, PRD checklist/blocker failure, North Star metric `MISS` on `scorecard`, watermelon status, internal leak in customer update, or tampered hash).
- `1`: Usage error, missing file, invalid slug/schema, or malformed JSON/JSONL (JSON error written to stderr).
