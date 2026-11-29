# Pre-Study User Research Planning & Unbiased Interview Guides

Design the study **before** recruiting users or writing questions so findings can later survive `scripts/research_ledger.py` quote grounding without selection or leading-question bias.

## 1. Choose the Right Method for the Question

| Decision Question | Recommended Method | Typical Sample | Avoid |
| --- | --- | --- | --- |
| **Why do users struggle or what workaround exists today?** | Semi-structured discovery interviews / contextual inquiry | 5–8 per distinct segment | Asking *"Would you buy feature X?"* |
| **Can users complete a critical workflow without getting stuck?** | Moderated task-based usability testing (think-aloud) | 5–7 per persona / flow | Demoing the prototype first and asking *"Do you like it?"* |
| **Where should items live in navigation / IA?** | Card sorting (open or closed) + tree testing | 15–30 participants | Guessing menu structure from internal org chart |
| **How prevalent is a known pain across segments?** | Targeted short survey (<= 8 questions, behavioral anchors) | 30+ (100+ for multi-segment cuts) | Mixing 30 unfocused Likert questions with leading stems |
| **How do habits unfold over days/weeks?** | Diary study (lightweight daily prompts) | 10–15 over 1–2 weeks | Relying on 6-month retrospective recall |

## 2. Anti-Leading Interview & Usability Rules

Rewrite every draft question that violates these rules before running a single session:

1. **Anchor in past behavior, never hypotheticals**:
   - Bad: *"Would you use an automated weekly digest?"*
   - Good: *"Walk me through the last time you checked project status on Monday morning—what did you open first?"*
2. **Never bake the solution or praise into the stem**:
   - Bad: *"How helpful is this cleaner new checkout screen?"*
   - Good: *"What do you notice first on this screen, and what would you click next to finish?"*
3. **Avoid double-barreled questions**: Split *"Was onboarding fast and clear?"* into concrete observations per step.
4. **Usability tasks must state a realistic goal without echoing UI labels**:
   - Bad: *"Click Settings -> Team Permissions -> Invite Member."*
   - Good: *"Your colleague Sam joined today and needs read-only access to the Q3 folder. Show me how you would set that up."*
5. **Embrace silence & neutral follow-ups**: Use *"Tell me more about that"*, *"What did you expect to happen there?"*, *"What made you pause?"*—never defend the design or rescue the participant prematurely.

## 3. Research Plan Skeleton & Ethics Gate

Every study brief should specify:
- **Decision to inform**: What concrete product/design choice changes based on the outcome?
- **Primary research questions** (max 3–4) + **explicit hypotheses to falsify**.
- **Recruitment screener**: Behavioral inclusion/exclusion criteria (avoid recruiting only internal colleagues or power users unless explicitly scoped).
- **Consent & privacy**: Confirm recording/transcript consent and anonymization (`P1`, `P2`, ...) before saving transcripts for `scripts/research_ledger.py`.
- **Tool-agnostic connectors**: Check `ducoro-cli mcp catalog list --json` for design tools (Figma), feedback hubs (Intercom, Dovetail), knowledge bases (Notion, Confluence), or trackers (Linear, Jira); local Markdown/CSV transcripts and Figma exports are always first-class fallback inputs.
