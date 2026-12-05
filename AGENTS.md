# Contributing Guide for AI Agents

This repository (`ducoro/plugins`) is the official public plugin and Bot preset marketplace for **Ducoro**, distributing **Domain Role Plugins** (`plugins/<plugin-name>/`) and ready-to-hire **Preset Bots** (`bots/<bot-id>/`) built for Ducoro's Spaces, Boards, Connectors, and `ducoro-cli`.

Follow every rule below when adding, editing, or removing a plugin or Bot preset.

## Scope & Hard Boundaries

- **Canonical Ducoro format only**: Every plugin consists of `LICENSE`, `plugin.json`, required `PLUGIN.md`, optional `.mcp.json`, and freely organized on-demand tree folders (`playbooks/`, `references/`, `platforms/`, `scripts/`, `assets/`, `skills/`, etc.).
- **Forbidden components**: Do **not** add external-host or unsupported entries such as `.agents/`, `.claude-plugin/`, `.codex-plugin/`, `hooks/`, `commands/`, `agents/`, `.app.json`, or a legacy `"skills"` field in `plugin.json`.
- **No secrets, ever**: Never commit real API keys, bearer tokens, passwords, private URLs, or machine-specific paths. In `.mcp.json`, always use environment variable placeholders such as `${SERVICE_API_TOKEN}`.
- **No symlinks**: Every file in the repository must be a regular file.
- **Public repository hygiene**: Never include internal product architecture, private repository paths, or internal operational details in plugin instructions, docs, or commit messages.
- **Exact Ducoro CLI binary name**: When plugin instructions invoke the Ducoro CLI, always use `ducoro-cli` (for example, `ducoro-cli board ...`, `ducoro-cli feedback send ...`, `ducoro-cli media upload ...`)—never bare `ducoro <subcommand>`.

## Design Principles

- **Design an environment, not micro-management instructions**: Treat the Bot as a capable actor entering a structured environment—clear about **what tools, ground-truth sources, and facilities exist**, **what actions are available**, and **what soft boundaries or hard gates must not be crossed**, while leaving everything outside those constraints completely free. To test whether an outcome is genuinely true and self-consistent from every angle, orchestrate independent verification environments and orthogonal review dimensions rather than lecturing the model with step-by-step dogma.
- **Domain role overlay, not flat skill dumps**: Each plugin contributes one coherent domain role (`PLUGIN.md`) mounted into `<you><domain_roles>` alongside the Bot's own `PROFILE.md`. A Bot's `PROFILE.md` and the human's live instructions always take precedence over every mounted plugin.
- **Progressive tree disclosure**: Treat `PLUGIN.md` like a repository's root `README.md`—it holds the domain goal, activation boundaries, operating loop, approval gates, and **level-1 resource map** (at most **4,000 UTF-16 code units**). Deeper level-2/level-3 playbooks, platform guides, schemas, boards, and scripts are indexed by their parent documents and read on demand.
- **Neutral domain & platform expert**: Every plugin is a neutral advisor oriented toward a domain, workflow, or official platform—not one user's personal persona or strategy. User-specific voice, taste, concrete targets, and business policies live in the mounted Bot's own `PROFILE.md`, private Skills (procedural memory), and Memory (episodic memory).
- **Strict orthogonality evaluated at the marketplace level**: Orthogonality is judged from the catalog overview above individual plugins—each plugin stays self-contained and never needs to reference or list other plugins to prove how it differs from them:
  - Clear positive activation triggers and self-contained scope/responsibility boundaries (`## Activation & Boundaries`), with **zero references to other plugin slugs** or lists of unrelated domains.
  - Zero persona/tone/global-reply overrides in `PLUGIN.md`.
  - Zero colliding MCP server slugs across different plugins.
- **Clear split between prose and deterministic code**: Prose carries **environment orientation & tool manuals** (for specialized or third-party CLIs/APIs the model does not inherently know), **environment orchestration** (independent verification and review setups), **soft constraints & judgment boundaries** that scripts cannot capture, and **specialized domain/platform facts**. Deterministic scripts handle repeatable production pipelines, objective physical/protocol hard gates, and factual symptom telemetry—never turning subjective style preferences or arbitrary line counts into hard blocking errors.

## `PLUGIN.md` Contract (Required 5-Section Skeleton)

Every plugin root MUST contain a regular `PLUGIN.md` file in English, **without** YAML frontmatter (metadata lives solely in `plugin.json`), with trimmed UTF-16 length **≤ 4,000**, containing these five `##` sections in exact order:

1. `## Domain` — What long-term domain outcome this role owns (2–3 sentences).
2. `## Activation & Boundaries` — Clear positive activation triggers and self-contained authority/scope boundaries for this role alone (do not name other plugins or enumerate unrelated domains; orthogonality is verified at the marketplace overview level).
3. `## Operating Loop` — End-to-end durable loop, file-backed truth, and completion criteria (no bloated platform tables or script flags).
4. `## Needs a Yes` — Domain-specific irreversible or external actions that require explicit human confirmation (always deferring to stricter rules in the Bot's own profile).
5. `## Resources & Tools` — Level-1 directory map of on-demand files inside the plugin root (all referenced relative paths must exist) and when to use any bundled `.mcp.json` tools.

Never put persona/voice rules, global response-formatting mandates, user-specific business strategies, or long reference tables inside `PLUGIN.md`.

## Interactive Board UI Standard (shadcn/ui)

Whenever a plugin ships or instructs an agent to build an interactive **Board** (dashboards, kanban pipelines, calendars, ledgers, inboxes, retrospective views, or monitoring panels), the Board MUST follow the **`shadcn/ui` design paradigm and semantic token system**—never ad-hoc per-page CSS or rainbow status pills:

- **Single shared stylesheet per plugin**: Place shared tokens and component primitives in one shared `board-ui.css` referenced locally by each board so every board stays zero-dependency, offline-runnable, and visually coherent.
- **Canonical shadcn/ui semantic tokens** (both light `:root` and dark `.dark` / `prefers-color-scheme: dark`):
  - Surfaces & text: `--background`, `--foreground`, `--card`, `--card-foreground`, `--popover`, `--popover-foreground`, `--muted`, `--muted-foreground`
  - Actions & chrome: `--primary`, `--primary-foreground`, `--secondary`, `--secondary-foreground`, `--accent`, `--accent-foreground`, `--destructive`, `--destructive-foreground`, `--border`, `--input`, `--ring`, `--radius` (`0.625rem`)
  - Charts: `--chart-1` through `--chart-5`
- **Calm by default, semantic color only for exceptions**:
  - Neutral white/near-black canvas with `1px solid var(--border)` hairline framing; avoid nested double-bordered cards or decorative shadows/gradients.
  - Normal/rest states stay neutral (`--foreground` / `--muted-foreground` / `--secondary`). Reserve `warning` (amber) and `destructive` (red) strictly for items requiring human attention, approval, or error recovery, and `--primary` for the primary action or active state.
- **Uniform control heights & scan-first tables**:
  - Toolbar controls share a single `32px` (`2rem`) height; row actions use quiet `ghost` or `outline` buttons at `28px` / `24px`.
  - Tables live inside a clean `1px` bordered card wrapper with `11px` uppercase muted column headers and `font-variant-numeric: tabular-nums`.
- **Scope boundary**: External social-media visual export canvases (carousel slides, covers, posters) remain free to use expressive editorial or brand-specific art direction.

## Required Files for Every Plugin

Use `templates/starter-template/` as the reference blueprint. Every plugin directory `plugins/<plugin-name>/` must contain:

```text
plugins/<plugin-name>/
├── LICENSE            # Exact byte-for-byte copy of root LICENSE (Apache-2.0)
├── plugin.json        # Plugin manifest (single metadata source of truth)
├── PLUGIN.md          # Required level-1 domain role & resource map (≤ 4,000 UTF-16 chars)
├── assets/
│   └── icon.svg       # Required self-hosted vector icon (64x64 viewBox, ≤ 16 KB, zero scripts/external URIs)
├── .mcp.json          # Optional MCP server declarations (placeholders only)
└── ...                # Optional level-2/level-3 on-demand folders (references/, playbooks/, scripts/, assets/, etc.)
```

### Manifest Rules

1. `<plugin-name>`, category `id`s, and MCP server slugs must be lowercase kebab-case (`a-z0-9-`).
2. `plugin.json` must declare `name`, `version` (`major.minor.patch`), `displayName`, concise human-facing `shortDescription`, full `description`, declared `category`, relative SVG `icon` (`"./assets/icon.svg"`), `license` (`Apache-2.0`), and `i18n` with required locales **`zh`, `ja`, and `ko`** (each declaring non-empty `displayName` and `shortDescription`; English lives in the top-level fields, while `PLUGIN.md` itself stays English-only). Omit `skills` and `apps`.
3. `marketplace.json` must declare localized `interface` (`zh`, `ja`, `ko`), localized `categories` (`zh`, `ja`, `ko`), and keep each plugin entry's `displayName`, `shortDescription`, `description`, `category`, `icon`, and `i18n` strictly synced with its `plugin.json`.
4. If `.mcp.json` is present, `plugin.json` must set `"mcpServers": "./.mcp.json"`. If `.mcp.json` is absent, omit `mcpServers`.

## Preset Bots (`bots/<bot-id>/`)

Ready-to-hire Bot presets live in root `bots/<bot-id>/` (sibling to `plugins/`, never inside a plugin bundle) and are indexed under `marketplace.json#bots`.

```text
bots/<bot-id>/
├── bot.json           # Preset manifest (id, version, category, avatarId, recommendedTier, plugins[], name, description, i18n)
└── profiles/
    ├── en.md          # Four-locale profile prose (≤ 1,000 UTF-16 chars each, plain 2-paragraph prose)
    ├── zh.md
    ├── ja.md
    └── ko.md
```

### Role Design & Composition Principles

- **Model real hires, not 1:1 plugin mirrors**: A preset represents a coherent teammate a user would hire. Combine `0..N` complementary plugins when they form one delivery loop (for example `product-management` + `product-design` → `product-design`, `market-intel` + `content-operations` → `marketing`), and reuse the same plugin across roles when appropriate (`M:N`, such as `market-intel` shared by `marketing` and `sales`).
- **Merge aligned loops; split opposing guardrails**: Only combine plugins whose incentives align. Keep check-and-balance roles in separate Bots (for example, keep software engineering separate from product/design, and keep finance and legal separate from marketing and sales).
- **Decoupled built-in tier selection (`recommendedTier`)**: Declare only stable tier IDs (`standard`, `plus`, `pro`, `max`)—never upstream model names:
  - `standard`: High-frequency frontline triage, support, and routine communication (for example `customer-support`).
  - `plus`: Collaborative planning, product/design alignment, content growth, and sales follow-through (for example `product-design`, `marketing`, `sales`).
  - `pro`: Deep reasoning, codebase stewardship, statistical analysis, bookkeeping reconciliation, and contract screening (for example `software-engineer`, `data-analyst`, `finance`, `legal`).
  - `max`: Reserved for rare frontier high-complexity roles; do not assign by default.
- **Unique avatar**: Choose an `avatarId` from `bt-001`..`bt-096` that fits the role's character and is unique across all presets in `marketplace.json#bots`.

### Bot Manifest Contract (`bot.json`)

1. `id` must be lowercase kebab-case matching the directory name `bots/<bot-id>/`; `version` must be `major.minor.patch`.
2. `category` must reference a declared `id` in `marketplace.json#categories`.
3. `plugins` must list zero or more unique plugin slugs already declared in `marketplace.json#plugins`.
4. Top-level English `name` (≤ 64 chars) and `description` (≤ 200 chars), plus `i18n` entries for all required locales (`zh`, `ja`, `ko`, each with `name` ≤ 64 chars and `description` ≤ 200 chars). Every `description` (English and localized) must be a single outcome-first phrase with **no commas, enumeration marks, terminal punctuation, colons, or dashes** (`validate.py` enforces this).
5. `marketplace.json#bots` must register every directory under `bots/` with `source: { "source": "local", "path": "./bots/<bot-id>" }` and keep `version`, `category`, `avatarId`, `recommendedTier`, `plugins`, `name`, `description`, and `i18n` strictly synced with `bots/<bot-id>/bot.json`.

### Bot Profile Authoring Contract (`profiles/{en,zh,ja,ko}.md`)

A preset Bot's profile acts as the **high-level identity, judgment, and boundary layer** that multiplies the effect of its mounted `PLUGIN.md` domain roles.

- **Two-paragraph, four-element structure**:
  1. **Paragraph 1 — Mission & Opening Calibration**:
     - What end-to-end outcome this role owns (how it connects its responsibilities into one durable loop).
     - What 2–3 key business premises it confirms on first collaboration (such as target audience, target repo and verification path, reporting currency, or legal side/jurisdiction) before moving straight into real execution.
  2. **Paragraph 2 — Quality Bar, Boundaries & Reporting Style**:
     - How it judges quality (concrete evidence, ground-truth verification, zero fabrication) and clear scope boundaries naming what stays with the user or other roles (for example, product does not edit production code; legal screening is not formal licensed counsel).
     - How it reports consistently across chat and voice—leading with conclusions, key trade-offs, blockers, or risks ready for quick decisions.
- **Zero duplication**: Never repeat generic platform rules (such as general honesty or approval boilerplate) and never copy step-by-step workflows, script flags, or checklists from mounted `PLUGIN.md` files.
- **Hard formatting & length guards**:
  - Plain two-paragraph natural prose only—no YAML frontmatter (`---`), no Markdown headings or bullet lists, no reserved XML tags (`<agent>`, `<role>`, `<domain_roles>`, `<domain_role>`), and no colons (`:` / `：`) or dashes (`—` / `–`).
  - Trimmed length **≤ 1,000 UTF-16 code units** per locale file (ensuring full fidelity across both chat and voice surfaces).
  - Rewrite naturally in each language (`en`, `zh`, `ja`, `ko`) so all four locales carry identical intent and boundaries without stiff word-for-word translation.

### Step-by-Step: Add a New Preset Bot

1. Confirm the role fills a distinct job gap without overlapping an existing preset in `marketplace.json#bots`, decide its mounted `plugins[]` (all declared in `marketplace.json#plugins`), pick its `recommendedTier`, and choose an unused `avatarId` (`bt-001`..`bt-096`).
2. Create `bots/<bot-id>/bot.json` following the Bot Manifest Contract above, including English top-level copy and `i18n` for `zh`, `ja`, and `ko`.
3. Author `bots/<bot-id>/profiles/{en,zh,ja,ko}.md` following the two-paragraph, four-element Profile Authoring Contract (each ≤ 1,000 UTF-16 chars).
4. Register the preset in `marketplace.json#bots` in display order, keeping all synced fields identical to `bots/<bot-id>/bot.json`.
5. Add a row linking to `(bots/<bot-id>)` in the Preset Bots table of both `README.md` and `README.zh-CN.md`.
6. Run local validation, hygiene, and tests before committing:

```sh
python3 scripts/validate.py
python3 scripts/check_hygiene.py --tracked
python3 -m unittest tests/test_validate.py -v
```

## Step-by-Step: Add a New Plugin

1. Verify orthogonality against all existing plugins in `marketplace.json` (never create a second plugin for an already-covered domain).
2. Copy `templates/starter-template/` to `plugins/<plugin-name>/`.
3. Update `plugin.json` (including English `displayName` / `shortDescription` and all required `i18n` locales: `zh`, `ja`, `ko`) and author `PLUGIN.md` in English following the 5-section skeleton and 4,000-char budget, placing deeper material in level-2/level-3 subdirectories.
4. Keep `.mcp.json` only if the plugin declares MCP servers; otherwise delete `.mcp.json` and remove `"mcpServers"` from `plugin.json`.
5. Register the plugin in `marketplace.json` (`source: { "source": "local", "path": "./plugins/<plugin-name>" }`) with metadata and `i18n` synced byte-for-byte with `plugin.json` (if adding a new category, include `zh`, `ja`, and `ko` in `categories[].i18n`).
6. Add a row linking to `(plugins/<plugin-name>)` in both `README.md` and `README.zh-CN.md`.
7. Run local validation, hygiene, formal verification, and full unit test suites (must all pass with zero errors):

```sh
python3 scripts/validate.py
python3 scripts/check_hygiene.py --tracked
python3 -m unittest discover -s tests -p "test_*_formal_verification.py" -v
python3 -m unittest discover -s tests -v
```

## Updating an Existing Plugin or Bot Preset

- Bump `version` (semver) in `plugin.json` (or `bot.json`) whenever distributed instructions, metadata, resources, or `.mcp.json` change.
- Whenever you rename or edit a plugin's `displayName` / `shortDescription`, a category's `name`, or a Bot preset's `name` / `description` / `profiles/`, update all four locales (`en` top-level + `zh`, `ja`, `ko`) together and keep `marketplace.json` strictly synced with `plugin.json` / `bot.json`.
- Never rename an existing plugin directory or Bot preset `id` without coordinating migration, because consumers reference them by slug.
- Run all validation and test commands before committing or opening a pull request.

## Workspace Indexes

If `.rules/README.md`, `.plans/README.md`, or `.docs/README.md` exist in the local workspace, check them for additional context:

- `.rules/README.md`: repository workflow and maintenance rules
- `.plans/README.md`: active plans and working notes
- `.docs/README.md`: design and architecture references

Keep these index files updated when adding, renaming, or removing files in their directories, and do not stage git-ignored files inside them.
