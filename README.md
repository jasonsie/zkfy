# zkfy

A plugin for Claude Code, Codex, Pi and Antigravity that transforms unstructured content (URLs, videos, raw text) into structured Zettelkasten literature notes for an Obsidian vault, and keeps that vault healthy. One repo, one release tag per version, installed by each CLI's own plugin manager.

## What It Does

zkfy automates the process of converting web content, YouTube videos, and raw text into well-structured Zettelkasten literature notes:

- **Extracts content** from URLs, YouTube videos, or plain text
- **Generates clean Markdown** following your formatting rules
- **Integrates into your vault** with proper frontmatter and backlinks
- **Proposes Maps of Content (MOC) entries** for you to approve
- **Proposes bidirectional links** between related notes (applied only after your approval)

## Features

### Multi-Phase Pipeline

```
INPUT → [VIDEO TRANSCRIPTION] → MARKDOWN GENERATION → ANALYSIS → FORMATTING → CROSS-POLLINATION (PROPOSALS) → VALIDATE → REVIEW GATE → LAND
```

1. **Phase 0 (Conditional)**: Extract video transcripts from YouTube/Vimeo
2. **Phase 1**: Convert content to clean, formatted Markdown
3. **Phase 2**: Integrate into vault via `zk-note` skill — 4-agent Hybrid Atom/Thesis pipeline (zettelkasten-agent → conceptual-modeler-agent → diagram-agent → obsidian-formatter-agent); spinoff candidates are reported, never saved
4. **Phase 2.5**: Cross-pollinate — propose backlinks for 5-10 existing related notes (dry run); none is written yet
5. **Phase 3**: Validate — run the structural lint on the new note
6. **Phase 4**: Review gate — the note sits in the vault uncommitted, so you read it in Obsidian; approve lands it as one commit through a pull request merged at once, and writes the backlinks you ticked; discard removes what you name (`note-land`)

### Six Core Operations (LLM Wiki Pattern)

Each is a skill, invoked by its bare name: `/zkfy:source-to-zk` in Claude Code, `/skill:source-to-zk` in Pi, `/source-to-zk` in Antigravity; Codex lists them under `/skills`.

| Operation | Skill | Description |
|-----------|-------|-------------|
| **Ingest** | `source-to-zk` | Source → note in the vault, uncommitted → cross-pollinate (proposals) → lint → review gate → land |
| **Clip** | `clip-to-zk` | File a source verbatim as a `Mode: clip` note, images renamed, backlinks proposed → review gate → land |
| **Query** | `query-to-note` | Search vault → synthesize → permanent note in the vault, uncommitted → cross-pollinate (proposals) → lint → review gate → land |
| **Land** | `note-land` | A new note's review gate: approve → one commit, a pull request merged at once, `main` fast-forwarded; or discard all or part of it. Also picks up a note left pending by an earlier session |
| **Lint** | `vault-lint` | Detect contradictions, orphans, stale content, concept gaps → proposed fixes applied only on approval |
| **Reorganize** | `vault-reorg` | Survey → interview → mapping → weave + ledger → apply → stage → confirm commit |
| **Update** | `note-update` | One note to `main`: `<r:…>` lines in the note, your instruction, a fix you pick or your Obsidian edit → edited in place → one review gate in Obsidian → one commit, pushed |
| **Refresh** | `note-refresh` | Your uncommitted Obsidian edit, kept as typed → proposals for tags, diagram, Links, backlinks, map line → refresh gate → applied in place, landed through `note-update` |
| **Delete** | `note-delete` | One note and every link to it: the gate shows what each linking line becomes → on approve one commit, pushed |

### Specialized Agents

- **video-agent**: Fetches video transcripts (YouTube, Vimeo)
- **markdown-file-agent**: Captures URLs with the `web-clipper` plugin (full page, images localized) and converts text or transcripts to Markdown
- **diagram-agent**: Creates Mermaid diagrams for complex concepts
- **zettelkasten-agent**: Discover layer — atomic concept identification, domain selection, metadata classification (Categories/Sub-Categories/Aliases/tags), related-notes discovery
- **conceptual-modeler-agent**: Distill layer — classifies `note_mode` (atom vs thesis per ADR-0002), produces mode-appropriate artifact (atom: one-line definition + optional Why/Boundary/Code; thesis: executive summary + theme chapters + optional appendix), emits mental model + spinoff candidates, self-validates mode-aware char budget
- **obsidian-formatter-agent**: Integrate layer — mode-branched skeleton assembly, writes `Mode: atom | thesis` frontmatter, filename, empty `Before`/`Next`, suggested MOC entries, file writing
- **cross-pollinator-agent**: Knowledge graph enrichment — proposes backlinks to existing related notes (dry run), flags contradictions

### Smart Features

- **Zero data loss**: Preserves all source content during transformation
- **Automatic domain detection**: Places notes in correct folders (cs/, web/, ai/, etc.)
- **Navigation fields**: New notes carry empty `Before`/`Next`; neighbors are never rewired automatically
- **Diagram generation**: Creates visual aids for complex topics
- **Cross-pollination**: New notes propose backlinks to existing related notes; you tick them at the review gate and the landing writes them
- **Local until approved**: a new note, and the source kept with it, stay uncommitted in the vault until you approve; nothing is committed, branched or pushed before that, and `/note-land` lands or discards a note left pending
- **Vault catalog**: `.claude/index.md` and related catalog files are generated only by `vault-knowledge build`; `.claude/log.md` is frozen history and is no longer written
- **Semantic linting**: 12 health checks (contradictions, staleness, orphans, missing pages, weak links, concept gaps, cross-ref gaps, Concept-First conformance, Hybrid Mode conformance)
- **Note updates**: `/note-update [note]` takes one note from "change this" (typed into it as `<r:…>` lines, or given as an instruction) or "I already changed it" to pushed on `main`, edited in place so you review the final version in Obsidian, repoints the heading links the change breaks, and puts every file back on Stop
- **Note refresh**: `/note-refresh` follows a hand edit you have not committed: it keeps your text, proposes the tags, diagram, links and backlinks the edit left stale, and lands what you tick with your edit on `main`
- **Note deletes**: `/note-delete [note]` shows every line that links the note and what it becomes (gone, kept as words, or pointed at another note), then removes the note, those links and the images only it shows in one commit on `main`
- **Reorganization**: `/vault-reorg` merges notes that explain the same concept by weaving them into one note, checked by a unit ledger so no content is lost; it stages its own files and commits only on your yes
- **Progress tracking**: Visual feedback for each pipeline phase

## Installation

### Prerequisites

- One of Claude Code, Codex, Pi or Antigravity
- An Obsidian vault with its scope policy, `docs/knowledge/scope.json`, at the root
- The `web-clipper` plugin ([jasonsie/web-clipper](https://github.com/jasonsie/web-clipper)), 2.3 or later, for URL sources and widget snapshots

### Required Vault Structure

Your Obsidian vault must contain these folders:

```
your-vault/
├── cs/                    # Computer Science notes
├── web/                   # Web development notes
├── ai/                    # AI/ML notes
├── principle/             # Principle notes
├── devops/                # DevOps notes
├── math/                  # Math notes
├── 000.Index/             # Maps of Content (MOCs)
├── raw/                   # Source drop zone (excluded from queries)
└── .claude/               # Generated catalog
    ├── log.md             # Frozen history (no longer written)
    └── index.md           # Vault catalog (generated by vault-knowledge build)
```

### Install the plugin

[agent-setup](https://github.com/jasonsie/agent-setup) installs the plugin in all four CLIs, links its commands into `~/.local/bin` and sets up Codex's hooks.

By hand, install it through each CLI's own plugin manager, at a release tag (`zkfy--v<version>`):

```bash
# Claude Code: both marketplaces at their tags, then zkfy; web-clipper comes with it as a dependency
claude plugin marketplace add 'jasonsie/web-clipper#web-clipper--v2.3.0'
claude plugin marketplace add 'jasonsie/zkfy#zkfy--v1.16.0'
claude plugin install zkfy@zkfy-marketplace

# Codex
codex plugin marketplace add jasonsie/zkfy --ref zkfy--v1.16.0
codex plugin add zkfy@zkfy-marketplace

# Pi
pi install git:github.com/jasonsie/zkfy@zkfy--v1.16.0

# Antigravity
agy plugin install https://github.com/jasonsie/zkfy/tree/zkfy--v1.16.0
```

To move Claude Code to a new release, change each marketplace's `ref` under
`extraKnownMarketplaces` in `~/.claude/settings.json`, run the `marketplace add` lines again with
the new tags, then `claude plugin update web-clipper@web-clipper-marketplace` and
`claude plugin update zkfy@zkfy-marketplace`, and restart.

Claude Code puts the plugins' `bin/` folders on PATH. In the other CLIs, link `bin/vault-knowledge`
from this plugin and `bin/web-clipper` from web-clipper into a folder on your PATH yourself. A link
in a folder earlier on PATH wins over Claude Code's, so move it to the new release too.

Codex runs the hooks from `~/.codex/hooks.json`, not from the plugin: Codex trusts a plugin's own hooks only for one plugin version. agent-setup merges `hooks/codex.json` into that file and links `bin/zkfy-hook` into `~/.local/bin`; you then trust the two hooks once in `/hooks`, and they keep that trust through updates. By hand: merge `hooks/codex.json` into `~/.codex/hooks.json` and link `bin/zkfy-hook` as `~/.local/bin/zkfy-hook`. Turning the plugin off in Codex does not turn these two hooks off: take their entries out of `~/.codex/hooks.json` too.

### Cloud sessions

A Claude Code cloud session installs no plugins. To run `source-to-zk` from the Claude app on
a vault that is a GitHub repository, provision the cloud environment with `cloud/setup.sh` and
add the vault-side hook: see [docs/cloud-session.md](docs/cloud-session.md).

### Bind the vault

```bash
# Writes ~/.config/zkfy/knowledge.json (python, tool, vault; the vault's commit hook reads it); idempotent; --dry-run; `unbind` removes it
vault-knowledge bind --vault /path/to/your/vault
```

### Optional prompt overrides

The agents carry their own extraction and note-structure rules, and the formatter also reads
the vault's `docs/workflows/vault-authoring.md` when the vault has one. To override them on
one machine, create any of:

**`~/.claude/prompts/crawler.prompt.md`** — Markdown formatting rules for content extraction

**`~/.claude/prompts/obsidian-note.prompt.md`** — Zettelkasten literature note structure rules

**`~/.claude/prompts/notion-crawler.prompt.toml`** — Custom rules for Notion content extraction

## Usage

### Skills

The examples use Claude Code's form, `/zkfy:<skill>`; the other CLIs take the bare skill name.

#### `source-to-zk` — Web, Video, or Text to Zettelkasten

```bash
# Navigate to your Obsidian vault
cd /path/to/your/vault

# Run with any source type
/zkfy:source-to-zk <url-or-text-or-file>
```

Examples:

```bash
# From a YouTube video
/zkfy:source-to-zk https://www.youtube.com/watch?v=dQw4w9WgXcQ

# From a web article
/zkfy:source-to-zk https://example.com/article

# From raw text
/zkfy:source-to-zk "Your content here..."

# From a file
/zkfy:source-to-zk /path/to/source.txt
```

#### `query-to-note` — Promote Query Answers to Permanent Notes

Search the vault, synthesize an answer, and file it as a permanent Zettelkasten note.

```bash
/zkfy:query-to-note "How does RAG compare to the LLM Wiki pattern?"
/zkfy:query-to-note "What are the trade-offs between SSR and CSR?"
/zkfy:query-to-note "Summarize all backtracking algorithm patterns in the vault"
```

Pipeline: `vault-knowledge search`/`read` → synthesize → zk-note → cross-pollinate (proposals) → lint + build

#### `vault-lint` — Semantic Health Checks

Run 12 semantic health checks on the vault to detect contradictions, stale content, orphans, and Concept-First / Hybrid Mode spec violations.

```bash
/zkfy:vault-lint 333.ai/                   # Lint the AI directory
/zkfy:vault-lint . --checks 3,4            # Check orphans and missing pages only
/zkfy:vault-lint 111.cs/ --fix             # Lint CS directory and propose fixes for checks 5,6,7,10 (applied only after approval)
/zkfy:vault-lint 222.web/ --checks 8,9,10  # Concept-First spec violations only
/zkfy:vault-lint . --checks 8,9,11,12      # Hybrid Mode conformance only
```

The 12 checks: (1) Contradictions, (2) Stale content, (3) Orphan pages, (4) Missing pages, (5) Weak links [fixable], (6) Concept gaps [fixable], (7) Cross-ref gaps [fixable], (8) Missing required-core section, (9) Body over 500-char budget, (10) Legacy `--preserve` artifacts [fixable], (11) Thesis chapter budget, (12) Dangling thesis back-link

Checks 8–12 enforce the Concept-First and Hybrid Mode specs (see `docs/ADR/0001-concept-first-pipeline.md` and `docs/ADR/0002-hybrid-atom-thesis-mode.md`); Checks 8, 9 and 10 also know `Mode: clip` (`docs/ADR/0004-clip-mode-verbatim-notes.md`). Notes with `Date` before 2026-05-28 receive LOW severity for these checks; newer notes get the intrinsic severity.

**Note modes** (ADR-0002, ADR-0004). Every note declares `Mode: atom | thesis | clip` in frontmatter. The modeler picks atom or thesis per source: atom notes hold a single concept (≤ 500-char body); thesis notes carry a macro claim with supporting theme chapters (per-chapter 200–1500-char soft target). Clip notes (`Mode: clip`, from `/zkfy:clip-to-zk`) hold a source verbatim, with no body budget; Checks 9, 10 and 11 skip them. Completion reports show 🧬 Mode after the note location.

#### `clip-to-zk` — File a Source Verbatim

Keep a source exactly as captured instead of distilling it.

```bash
/zkfy:clip-to-zk <url | raw/clip.md | file | text | video> [domain] [--vault <root>]
```

It writes a `Mode: clip` note: the body is the source verbatim, with zkfy frontmatter, a Train-Case filename in a domain sub-folder, and a `### Links` section appended. Images are renamed to match the note. A scripted widget (raw HTML with a `<script>`) becomes a static snapshot that Obsidian shows, named in `Source-Edits`. Backlinks to related notes are proposed, never applied without approval. The `raw/` copy is removed only after the new note passes verification and lint. It needs the `web-clipper` plugin command. One source per run. Design: `docs/ADR/0004-clip-mode-verbatim-notes.md`, `docs/ADR/0007-capture-stage-edits.md`.

#### `note-update` — Update one note and land it

Change one existing note and land it on `main` without hand-running git.

```bash
/zkfy:note-update [path | filename | alias] ["instruction"] [--vault <root>]
```

Type instructions into the note as `<r:…>` lines, each above the block it is about, or give one in the command. With no note named, it takes the note you edited (those with `<r:` lines first; a pick list when there are several). The agent snapshots the note, edits it in place in your vault, and removes every `<r:` line, so Obsidian shows the final version at the one review gate. With no instruction after your own Obsidian edit, it lands that edit. With neither, it lists the note's structural defects for you to pick fixes from. Links to a heading the change renamed or removed are repointed in the same commit; one map line changes only when you approve it. "Approve" makes one commit (the ratchet hook and the small-commits check run) and pushes it to `main`. Stop puts every file back byte for byte. The vault must be on `main`, with no unpushed commits of its own. It needs agent-flow 0.2.0 or later (`agent-flow land`), and its in-place paths for the vault (`/worktree-flow --in-place "<globs>"`). Design: `docs/ADR/0008-in-place-note-updates.md`.

#### `note-refresh` — Refresh a note after your hand edit

Edit a note in Obsidian, then let the pipeline catch up with your text before you commit.

```bash
/zkfy:note-refresh [path | filename | alias] [--vault <root>]
```

It takes a note you edited and have not committed: the only one, the one you name, or the one you pick when there are several. Your prose stays as typed. It proposes what your edit left stale: tags, aliases and categories to add or drop, a new Mental Model diagram when the old one no longer fits (never when you edited it yourself), `### Links` lines, backlinks from other notes, a map line, and repoints of links to a heading you renamed. It reads your note, never its source in `raw/`, and says nothing about length budgets. You tick what you want at one refresh gate. The ticked proposals are applied in place and land through `note-update`'s review gate: your edit, the repointed links and the refresh as one commit, ticked backlinks as a second, pushed to `main`. Design: `docs/ADR/0006-refresh-after-a-hand-edit.md`, its landing replaced by `docs/ADR/0008-in-place-note-updates.md`.

#### `note-delete` — Delete one note and its links

Delete one note without leaving broken links behind.

```bash
/zkfy:note-delete [path | filename | alias] ["point its links at <other note>"] [--vault <root>]
```

One gate lists every line that links the note, in notes and maps, and what each becomes. A list line that is there only for the link goes; any other line keeps its words without the link. You can change any of them, or point a link at another note. Images that only this note shows are listed too, and you choose whether they go. Nothing in the vault changes before you approve. Then the note, the links and the images go in one commit, pushed to `main`. A note you already deleted in Obsidian is picked up the same way. A new note that has not landed is discarded with `note-land` instead, and a map is deleted by hand. It needs agent-flow 0.2.0 or later. Design: `docs/ADR/0011-deleting-a-note.md`.

#### `vault-reorg` — Reorganize the vault

Reorganize a vault in passes. A pass is one run over one scope, ending in one reviewed change set. Run it from the vault root (the folder that holds `docs/knowledge/scope.json`).

```bash
/zkfy:vault-reorg                           # Survey first, then the opening dialogs
/zkfy:vault-reorg 111.cs/language/javascript  # Start with this folder as the scope
/zkfy:vault-reorg --job survey              # Detection report only, nothing changes
```

The skill surveys the vault, then asks in dialogs. The first dialog picks the jobs: Survey (a detection report), Consolidate (merge notes that cover one concept), Restructure (moves, flattening and renames, no merges) and Curate (compare a topic's coverage with its canonical subtopics). The next picks the scope, and the last asks per-job options.

A merge is a weave, not an append. You approve one outline for the concept. Every unique unit (paragraph, list, table, code block) of every clustered note is placed under it once, and repeated units keep their best version. A unit ledger records what happened to each unit (kept, reworded, duplicate of, dropped), and a deterministic check must pass before any absorbed note is deleted. You review every row that is not kept.

`apply` stages only the files it touched, rebuilds the catalog, and asks before committing. It refuses to start when a file it must change has uncommitted edits. `raw/` is never touched. Coverage gaps found by Curate become an ingest backlog in the pass record under the vault's `docs/plans/`; no stub notes are created. See `docs/ADR/0005-reorganization-as-reviewed-weave.md`.

#### `notion-to-zk` — Notion Page to Zettelkasten

Import any Notion page directly into your vault via MCP integration.

```bash
/zkfy:notion-to-zk https://www.notion.so/workspace/Page-Title-abc123
```

Uses the plugin's `notion` MCP server (`.mcp.json` for Claude Code and Codex, `mcp_config.json` for Antigravity, registered by `extensions/zkfy.ts` in Pi); connect it once when asked.

### Web clipping

URL sources are captured by the `web-clipper` plugin
([jasonsie/web-clipper](https://github.com/jasonsie/web-clipper)), a zkfy dependency,
exactly as Obsidian Web Clipper would: full body, the clip frontmatter, and every image,
inline SVG and canvas graph saved under the vault's attachment folder as `![[…]]` links.
`source-to-zk <url>` uses it in Phase 1, and it can be run on its own:

```
/web-clipper:web-clipper https://example.com/article
/web-clipper:web-clipper --localize raw/some-clip.md      # download remote images of an existing clip
```

Pages behind a bot challenge, login or paywall cannot be fetched headlessly: the clipper
stops with exit 2, and the recourse is to save the rendered page from your own browser and
rerun with `--html <file>`. There is no scraping-service fallback.

### Output

The plugin generates:

1. **Source file**: Saved to `raw/` with original content
2. **Literature note**: Placed in appropriate domain folder (e.g., `web/`, `ai/`) with empty `Before`/`Next`
3. **Suggested MOC entries**: MOC path + line, applied only after your approval
4. **Proposed cross-pollination**: 5-10 existing related notes with proposed backlinks, applied only after your approval
5. **Spinoff candidates**: Listed in the report only (not saved)
6. **Lint result**: `vault-knowledge lint` violations touching the new or edited files
7. **Catalog**: Rebuilt via `vault-knowledge build`

### Note Structure

Generated notes follow this format:

```markdown
---
Date: 2026-02-10
Type: literature
Categories: [Web, React]
Sub-Categories: [Hooks, State Management]
Aliases: [React Hooks, useState]
tags: [design-pattern, advanced]
Before: ''
Next: ''
Link: 'https://source-url.com'
Src: '[[raw/20260210-source]]'
---

# Note Title

## Abstract

- Key point 1
- Key point 2
- Key point 3

## Section 1: Main Concept

Content with code examples...

## Section 2: Related Concept

More content...

## Links

- [[Related-Note]] - Explanation of relationship
```

## File Naming Convention

All notes use Train-Case naming:

```
Domain-Concept-Name-In-Train-Case.md
```

Examples:
- `Web-React-Server-Components.md`
- `CS-Binary-Search-Tree.md`
- `AI-Transformer-Architecture.md`

## Support by CLI

The plugin follows agent-setup's `portable-plugin` rules; a feature a CLI cannot load as shipped is a gap, named here until a release fills it.

| | Claude Code | Codex | Pi | Antigravity |
|---|---|---|---|---|
| Skills (15) | yes, as `/zkfy:<skill>` | yes | yes, as `/skill:<skill>` | yes, as `/<skill>` |
| `note-update`'s, `note-refresh`'s, `note-delete`'s and `note-land`'s gates and landing (needs agent-flow 0.2.0 or later and its in-place paths; `note-land` also `gh`) | yes, gates as dialogs | yes, gates as plain-text replies | yes, gates as plain-text replies | yes, gates as plain-text replies |
| `vault-knowledge` on PATH | the plugin's `bin/` | a link in `~/.local/bin`, as is the `zkfy-hook` its hooks need | a link in `~/.local/bin` | a link in `~/.local/bin` |
| Hooks (vault guard, catalog reminder) | yes | yes, from `hooks/codex.json`: agent-setup puts them in `~/.codex/hooks.json`, and you trust them once in `/hooks` (they keep that trust through updates) | yes, through `extensions/zkfy.ts` | yes (`hooks.json`); the reminder arrives with the write's approval, since Antigravity's PostToolUse carries nothing back to the agent |
| MCP server `notion` | yes (`.mcp.json`) | yes (`.mcp.json`) | yes, `extensions/zkfy.ts` registers it | yes (`mcp_config.json`) |
| Agents (8) | yes | no plugin agents in Codex; skills read the agent file in the session | no subagents; skills read the agent file in the session | yes |

`agy plugin validate --strict` reports two warnings by design: `.mcp.json` and `AGENTS.md` are the files Claude Code, Codex and the maintainers read, not Antigravity's.

A Claude Code cloud session is a fifth surface: it loads the plugin from `/opt/ai-plugins` through `CLAUDE_CODE_PLUGIN_DIRS` after `cloud/setup.sh` provisioned the environment; see [docs/cloud-session.md](docs/cloud-session.md).

## Architecture

### Component Structure

```
zkfy/
├── .claude-plugin/
│   ├── plugin.json              # Plugin manifest: the one version, the web-clipper dependency
│   └── marketplace.json         # Marketplace listing (no version of its own)
├── .antigravity-plugin/
│   └── plugin.json              # Antigravity's native manifest: loads the plugin as is
├── .codex-plugin/
│   └── plugin.json              # Codex's manifest: skills and the server, no hooks (those come from hooks/codex.json)
├── .mcp.json                    # Notion MCP server for Claude Code and Codex
├── mcp_config.json              # The same server for Antigravity
├── hooks.json                   # The hooks for Antigravity: relative paths, run from the plugin root
├── extensions/
│   └── zkfy.ts                  # Pi: the two hooks around write and edit, and the Notion server
├── bin/
│   ├── vault-knowledge          # The knowledge CLI on PATH: bind, unbind, then knowledge.py's commands
│   └── zkfy-hook                # guard | reminder: runs the hook scripts by a fixed name, for Codex's ~/.codex/hooks.json
├── agents/
│   ├── video-agent.md            # Video transcript extraction
│   ├── markdown-file-agent.md    # Content extraction + Markdown conversion
│   ├── diagram-agent.md          # Diagram rendering (Image > ASCII > Mermaid > Structural Bullets)
│   ├── ascii-diagram-agent.md    # ASCII diagram generation
│   ├── zettelkasten-agent.md     # Discover layer
│   ├── conceptual-modeler-agent.md # Distill layer (detail in docs/agents/)
│   ├── obsidian-formatter-agent.md # Integrate layer
│   └── cross-pollinator-agent.md # Knowledge graph enrichment
├── skills/
│   ├── source-to-zk/            # Ingest: web/video/text → vault
│   ├── clip-to-zk/              # Verbatim clip notes (Mode: clip), with scripts/clip_note.py
│   ├── query-to-note/           # Query: search → synthesize → file as note
│   ├── notion-to-zk/            # Notion page → vault (via MCP)
│   ├── zk-note/                 # The 4-agent integration pipeline
│   ├── query/                   # Read-only vault queries via vault-knowledge search/read
│   ├── vault-index/             # Catalog generation via vault-knowledge build
│   ├── vault-lint/              # 12 semantic health checks (methods in references/checks.md)
│   ├── vault-reorg/             # Reorganization passes: interview, weave, unit ledger, apply
│   ├── note-land/               # A new note's review gate: land it through a pull request, or discard it
│   ├── note-update/             # One note to main: edited in place, one review gate, one commit pushed
│   ├── note-refresh/            # A hand-edited note's tags, diagram and links: refresh gate, landed through note-update
│   ├── note-delete/             # One note and every link to it, gone in one commit after one gate
│   ├── x-learn-study-sop/       # 4-phase study SOP
│   └── terminal-colors/         # Standardized output formatting
├── scripts/
│   ├── knowledge.py             # Scoped vault CLI: search, read, build, lint, reorg
│   ├── reorg.py                 # Reorganization subcommands: survey, units, plan, ledger, apply
│   ├── clip_note.py             # clip-to-zk's file operations
│   ├── note_update.py           # note-update's and note-refresh's mechanical steps: resolve, edited, state, snapshot, repoint, land
│   ├── note_land.py             # note-land's mechanical steps: open, track, propose, pending, plan, land, discard
│   ├── note_delete.py           # note-delete's mechanical steps: deleted, plan, land
│   └── landing.py               # The three scripts' commits and pushes, all through `agent-flow land`
├── hooks/
│   ├── claude.json              # PreToolUse / PostToolUse hooks (Claude Code; named in .claude-plugin/plugin.json)
│   ├── codex.json               # The same hooks for ~/.codex/hooks.json: commands `~/.local/bin/zkfy-hook ...`
│   ├── validate-zk-structure.sh # Vault structure guard
│   └── signal-index-update.sh   # Catalog maintenance reminder
└── tests/                       # unittest: knowledge, reorg, clip_note, note_update, note_land, note_delete, the launcher, the hooks, the Pi extension, the portable invariants
```

### Agent Delegation

The pipeline uses a multi-stage design:

1. `markdown-file-agent` captures URLs with the `web-clipper` plugin (text and transcripts are converted directly); may delegate to `diagram-agent` for complex visuals
2. `zk-note` skill orchestrates the vault integration pipeline:
   - `zettelkasten-agent` — analyzes content, extracts atomic concept, writes Feynman explanations
   - `obsidian-formatter-agent` — generates filename, frontmatter, writes to vault, returns suggested MOC entries
3. `cross-pollinator-agent` (`Dry run: true`) — proposes backlinks for 5-10 existing related notes, flags contradictions; you approve what is applied
4. Validate — `vault-knowledge lint`, then `vault-knowledge build` to regenerate the catalog

Each agent has a single, clear purpose and standardized terminal output formatting.

### Error Handling

- **Video extraction failures**: Abort entire workflow (no fallbacks)
- **Markdown generation failures**: Report error, suggest alternatives
- **Integration failures**: Ask user for clarification (e.g., domain selection)
- **Cross-pollination failures**: Warn user, note is still created
- **Lint/build failures**: Warn user, note and approved cross-pollination are still done

## Development

### Testing

```bash
# Unit tests: knowledge, reorg, clip_note, the launcher, the hooks in every CLI's shape, the Pi extension (needs node), the portable-plugin invariants
python3 -B -m unittest discover -s tests -p 'test_*.py'

# The portable-plugin check (agent-setup's skill): no error in either validator
claude plugin validate .
agy plugin validate --strict .      # two warnings by design, see Support by CLI

# In a vault, end to end
/zkfy:source-to-zk <test-source>
/zkfy:query-to-note "How does X compare to Y?"
/zkfy:vault-lint 333.ai/

# One hook script, both payload shapes, by hand: outside a vault a new note (frontmatter with Type:
# and Categories:) inside the payload's cwd goes to ./output/; any other Markdown, every edit, every
# write over an existing file and every path outside the cwd prints nothing and stays
printf '{"tool_name":"Write","cwd":"%s","tool_input":{"file_path":"%s/note.md","content":"---\\nType: literature\\nCategories: [CS]\\n---\\n"}}' "$PWD" "$PWD" | hooks/validate-zk-structure.sh
```

### Modifying Agents

Each agent in `agents/*.md` has:
- **YAML frontmatter**: name, description, tools, `model: inherit`, color (strict YAML: quote any value holding punctuation)
- **System prompt**: role, procedures, error handling
- **Output formatting**: standardized progress indicators

When modifying agents:
1. Read the `terminal-colors` skill for formatting standards
2. Maintain numbered step patterns (`[1/N]`, `[2/N]`)
3. Use consistent color codes
4. Follow zero data loss policy

## Design Principles

1. **Atomic Responsibility**: Each agent has one clear purpose
2. **Zero Data Loss**: Preserve all source content in transformations
3. **Progress Visibility**: Use TaskCreate/TaskUpdate for tracking
4. **Graceful Degradation**: Handle missing optional dependencies
5. **User Confirmation**: Ask for input when approach is unclear

## Requirements

- **Claude Code, Codex, Pi or Antigravity**: a current version (see Support by CLI)
- **Python 3.10+** with PyYAML, for `vault-knowledge`
- **Obsidian**: With proper vault structure
- **Prompt overrides** _(optional)_: `~/.claude/prompts/crawler.prompt.md`, `obsidian-note.prompt.md`
- **web-clipper plugin** _(dependency, [jasonsie/web-clipper](https://github.com/jasonsie/web-clipper))_: Node 21+, the built `obsidian-clipper` CLI and Python Playwright, for URL sources and widget snapshots
- **Notion MCP** _(optional)_: the plugin's own server, for `notion-to-zk` (not in Pi)

## License

MIT, see [LICENSE](LICENSE).

## Contributing

Contributions welcome! Please read the architecture documentation in `CLAUDE.md` before submitting PRs.

## Issues

For issues or questions, please open an issue on GitHub.
