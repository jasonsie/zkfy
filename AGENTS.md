# CLAUDE.md

zkfy is a plugin for Claude Code, Codex, Pi and Antigravity that turns URLs, videos, and raw text into Zettelkasten literature notes for an Obsidian vault. The skills drive everything, and Claude Code shows them as `/zkfy:<name>`:

| Type | Skills |
|---|---|
| create (not in its folder yet) | `source-to-zk` (ingest), `clip-to-zk` (file a source verbatim), `notion-to-zk`, `query-to-note` (synthesize from existing notes), `zk-note` (the pipeline the others call), `note-land` (a new note's review gate: land it or discard it) |
| read | `query` (answer from the vault) |
| update | `mv` (change one note in place, with the tools the user names, and land it on main) |
| delete | `rm` (delete one note and every link to it, landed on main) |
| vault | `lint` (semantic health check), `index` (the catalog), `vault-reorg` (reorganize; not in its folder yet) |

**Skills sit in a folder per type** (`docs/ADR/0014-four-layers-and-short-names.md`). Claude Code and Antigravity find a type folder only because `.claude-plugin/plugin.json` and `.antigravity-plugin/plugin.json` list it under `skills`. A new skill goes into a type folder, never directly into `skills/`. Its name is short and does not repeat the type. Write "the `rm` skill" in text, never a bare `rm` or `mv`, which are shell commands too.

**The other layers have their own folders.** `tools/<tool>/` holds what a run does to a note after its text, with the prompts and code that serve it. `git/` holds the plug into agent-flow. A script sits beside its skill, and `scripts/` keeps what every layer uses (`note_land.py`, `clip_note.py` and `reorg.py` still wait there for their skills to move). A script that needs another folder's module puts `git/`, `tools/links/` and `scripts/` on its search path, as the others do; a skill's script never imports another skill's.

Agent definitions live in `agents/` — read those files and the skills for specifics rather than relying on this document. The rules that keep the plugin loading in all four CLIs are agent-setup's `portable-plugin` skill; `tests/test_portable.py` checks them, and `agy plugin validate --strict` warns by design about `.mcp.json` and this file, which the other CLIs read.

## Scope clarification

CLAUDE.md is the **developer memory for maintaining the zkfy plugin codebase**. It is _not_ end-user documentation about "how to use zkfy in your vault" — that surface lives in `README.md` and the individual skill/agent files. The rules below are cross-cutting invariants future contributors must preserve. Authoritative single-component specs (modeler output schema, formatter assembly logic, etc.) live in the relevant agent/skill files; CLAUDE.md does not duplicate them.

See `docs/ADR/0001-concept-first-pipeline.md` and `docs/ADR/0002-hybrid-atom-thesis-mode.md` for rationale.

## Verify

`agent-flow ship-pr` runs these from the worktree's top before it pushes. The suite needs Python 3.9 or later.

```bash
python3 -B -m unittest discover -s tests
```

## Pipeline shape (3-stage)

Note synthesis runs through three agents in order: **Discover → Distill → Integrate**.

```
zettelkasten-agent (Discover)
  → conceptual-modeler-agent (Distill)
    → obsidian-formatter-agent (Integrate)
```

- **zettelkasten-agent** (`tools/metadata/discover.md`) identifies the atomic concept, picks the domain, classifies metadata (Categories / Sub-Categories / Aliases / tags), and discovers related notes. No distillation.
- **conceptual-modeler-agent** classifies `note_mode` (atom vs thesis) at the start of Distill, then branches its output skeleton accordingly: atom-mode produces `one_line_definition` + optional `why_it_matters` / `boundary` / `code_example`; thesis-mode produces `executive_summary` + a list of `themes` + optional `appendix`. Both modes emit `mental_model` (with `modality_hint` for `diagram-agent`), `spinoff_candidates`, and a mode-aware char-budget self-check.
- **obsidian-formatter-agent** branches skeleton assembly on `note_mode`, writes the file with `Mode:` frontmatter (minimal set, no `Before`/`Next`), and returns suggested MOC entries. It never edits neighbors or MOCs.

The 3-stage architecture itself is unchanged from ADR-0001 — only the modeler's internal branching and the formatter's assembly logic are mode-aware.

`--preserve` mode is **removed**. Preserve semantics is incompatible with the 500-char budget; if raw-content storage is needed it belongs in a separate command, not in `zk-note`.

## Non-obvious dependencies

The agents carry their own extraction and note-structure rules. Outside this repo, zkfy needs web-clipper to fetch web pages and agent-flow for every landing. `scripts/needs.py` is the only list of the two, each with the oldest version that works. A run asks it where it starts: `landing.require_agent_flow()` in the scripts, `needs.py web-clipper` in the skills. Dropping, restoring or listing a run never asks, so a missing tool cannot trap one. Never declare a tool under `dependencies` in `plugin.json`: Claude Code then loads none of zkfy when that tool is absent (`docs/ADR/0013-tools-checked-at-the-start.md`). `tests/test_web_clipper.py` tries what zkfy relies on in web-clipper on the installed one, or on `WEB_CLIPPER_CHECKOUT=<checkout>`. What agent-flow is needed for:

- `mv`: its in-place edits need agent-flow's worktree-guard in-place paths for the vault (`docs/ADR/0008-in-place-note-updates.md`), and `skills/update/mv/mv.py` commits and pushes through `agent-flow land`, straight to the base branch.
- `rm`: its writes come only from `skills/delete/rm/rm.py`, after the user's approve, and land the same way; `agent-flow land` checks that the note, the files that link it and its images are inside the in-place paths (`docs/ADR/0011-deleting-a-note.md`).
- Every skill that makes a new note (`zk-note`, `source-to-zk`, `clip-to-zk`, `notion-to-zk`, `query-to-note`) ends at `note-land`: the note stays uncommitted in the vault's primary checkout, which needs agent-flow's in-place paths to cover the note folders and `raw/*` when the vault's worktree flow is on; on the user's approve `scripts/note_land.py` commits them and lands them as a merged pull request through `agent-flow land` (`docs/ADR/0009-in-place-new-notes.md`). No worktree is made.

**Git belongs to agent-flow.** A script here never commits, pushes, opens a pull request or moves a branch itself: `git/landing.py` calls `agent-flow land` for that, and zkfy keeps what only it knows (which files belong to a run, the proposals, the catalog check). Reading git, and keeping run records under `refs/note-land`, `refs/note-update` and `refs/note-delete`, stay here (`docs/ADR/0010-landing-through-agent-flow.md`). `vault-reorg` still commits by hand and is not moved yet. The tests use a stand-in for `agent-flow land`; when either side of that contract changes, run them against the real one too: `(cd tests && AGENT_FLOW_CHECKOUT=<checkout> python3 -B -m unittest test_note_land test_mv test_rm)`.

Two files are read as overrides when they exist, never required:

- `~/.claude/prompts/crawler.prompt.md` — markdown extraction rules (markdown-file-agent)
- `~/.claude/prompts/obsidian-note.prompt.md` — note structure rules (obsidian-formatter-agent, after the vault's own `docs/workflows/vault-authoring.md` when the vault has one)

Skills name bundled files from the plugin root as `<zkfy-root>/<path>`, where `<zkfy-root>` is three levels above the folder of a skill in a type folder and two levels above any other's; the skill resolves it before delegating. Only Claude Code would fill in `${CLAUDE_PLUGIN_ROOT}` in skill text (Codex only in hook commands, Pi and Antigravity never), so skill text never uses it. `hooks/claude.json` keeps `"${CLAUDE_PLUGIN_ROOT}"`, quoted: Claude fills it for hook commands, and Codex would too, but Codex gets its hooks from `hooks/codex.json` (see below). Antigravity reads the root `hooks.json` instead (relative paths, run from the plugin root) and Pi `extensions/zkfy.ts`, which runs the same two scripts around its write and edit tools and registers the Notion MCP server; the scripts tell the two payload shapes apart by the `toolCall` key, and `tests/test_portable.py` keeps the three entry points in step. A delegated subagent reads an agent file with the Read tool, where nothing is substituted, so an agent file names a sibling agent as `agents/<name>.md` in this plugin (the folder it was read from), and a tool's prompt as `tools/<tool>/<name>.md` in this plugin (one level above its own folder). A prompt under `tools/` names a file of its own folder as `<name>.md` beside it. During development, read the in-repo `agents/` path directly.

Codex ties its trust in a plugin's hooks to the plugin version, so every update would silence them until the person trusts them again. The plugin therefore gives Codex no hooks of its own: never add `hooks/hooks.json`, which Codex loads even when `.codex-plugin/plugin.json` sets `"hooks": []` (Claude Code's file is `hooks/claude.json`, named in `.claude-plugin/plugin.json`). `hooks/codex.json` holds the same events and matchers with the fixed commands `~/.local/bin/zkfy-hook guard` and `~/.local/bin/zkfy-hook reminder` (`bin/zkfy-hook` runs the two scripts from its own checkout, found through its symlinks, once per file of the `apply_patch` patch Codex sends in place of a `file_path`). agent-setup merges that file into `~/.codex/hooks.json`, where Codex trusts each entry by its own hash; both scripts refuse only through JSON on stdout with exit 0, so the commands end `|| true` and a missing link cannot disturb a session. `tests/test_portable.py` keeps `hooks/codex.json` in step with `hooks/claude.json`.

## Vault contract

Scoped knowledge retrieval and maintenance use `scripts/knowledge.py` and require an explicit `--vault` plus `docs/knowledge/scope.json`. The `query` skill is read-only; `query-to-note` is a separate explicitly requested write workflow. The shared CLI runs in Pi or Claude Code without Claude-only APIs. See `docs/ADR/0003-scoped-knowledge-record.md`.

Do not infer a knowledge vault from the current project directory. The `vault-knowledge` command (`bin/vault-knowledge`, on PATH through Claude Code's plugin bin/, and in the other CLIs through a link the person makes) runs `scripts/knowledge.py` from its own checkout against the vault in the machine-local binding, `~/.config/zkfy/knowledge.json`; `vault-knowledge bind --vault <vault>` writes it. All scoped reads, link expansion, indexing, and health reports share the allowlist, exclude `raw/` completely, and reject symlink/traversal paths. Do not add per-skill exclusion lists or whole-vault fallback scans. MOCs are optional navigation, not coverage gates.

`.claude/index.md` and related catalog files (`.claude/index/`, `.claude/QUALITY.md`, manifest) are generated only by `scripts/knowledge.py --vault <target> build` (or its `vault-knowledge build` wrapper for the primary checkout, or the ratchet pre-commit hook). Never hand-edit them, and never run bare `vault-knowledge build` during a linked-worktree ingest — its launcher hardcodes the primary checkout and dirties `main`. `.claude/log.md` is frozen history and is no longer written. Existing notes, MOCs, and neighbor navigation are never edited automatically; ingest prompts return proposals (including `cross-pollinator-agent` with `Dry run: true`) that the user approves. The `mv` skill adds a line to another note only as a proposal the user ticked at its review gate (`docs/ADR/0012-one-stop-updates-with-named-tools.md`).

**Raw lifecycle exception.** `/source-to-zk` raw clips stay durable: its distilled notes need the raw clip beside them. `clip-to-zk` instead deletes the `raw/` capture it created, only after the new note passes verification and lint (ADR-0004). It touches only that run's files.

## Reorganization (vault-reorg)

- One concept, one note: merge only notes that explain the same concept; related notes get links, series stay.
- A merge is a weave gated by a unit ledger (the preservation check), never append mode or pipeline re-synthesis.
- Woven notes use the legacy profile (`### Abstract` / `### Content` / `### Links`, no `Mode`).
- The survivor keeps the best-linked filename unless it misleads.
- `apply` stages its own files and never commits without the user's yes.
- The survey runs only inside the skill, never from `build`.
- `raw/` is excluded.
- The pass record lives in the vault's `docs/plans/`.

See `docs/ADR/0005-reorganization-as-reviewed-weave.md`; the authoritative procedure is `skills/vault-reorg/SKILL.md`.

## Spinoff candidates

When `conceptual-modeler-agent` detects atomic concepts in source material beyond the primary one, it emits them as `spinoff_candidates`. No file is written: the orchestrator lists them in the final report under "🪴 Spinoff candidates (not saved)" (`<concept-name> — <rationale>`) for the user to decide on.

**Thesis chapter overflow uses the same list.** Per ADR-0002 D7, when a thesis-mode `### <Theme>` chapter has its own thesis-worthy internal structure, the modeler keeps the chapter inline (with a `完整討論見 [[Deep-Note]]` back-link) AND emits a spinoff candidate with `rationale: "thesis chapter overflow — sub-concept has its own thesis-worthy structure"`.

## Shared tools

What a run does to a note after its text (links, lint, diagram, metadata) is defined once per tool, in `tools/<name>/<name>.md`. The prompts it hands to a subagent stand beside it: `links/backlinks.md`, `diagram/draw.md`, `diagram/ascii.md`, `metadata/discover.md`. They carry no agent header, so no CLI lists them as agents. The form of a landing's commit message is defined once too, in `git/message.md`. A skill points to the file and adds only its order and limits: never copy a tool's brief into a skill, and never add a command per tool (`docs/ADR/0012-one-stop-updates-with-named-tools.md`). The skills that make a new note still carry older briefs of their own; they move to `tools/` when the create doors are built.

## Verbatim notes

`/zkfy:clip-to-zk` files a source verbatim as a `Mode: clip` note, through `skills/clip-to-zk/SKILL.md` and `scripts/clip_note.py`. It is not part of the 3-stage pipeline: no modeler, diagram or formatter. The `web-clipper` plugin owns the clip files (fetching, images, moving an adopted clip); zkfy owns the frontmatter, filename, folder and `### Links`. See `docs/ADR/0004-clip-mode-verbatim-notes.md` and `docs/plans/clip-to-zk.md`. A capture differs from its source only by capture-stage edits: a tool makes them and `Source-Edits` names them. The one so far is `web-clipper --widgets`, which turns a scripted block into its snapshot (`docs/ADR/0007-capture-stage-edits.md`).

## Note modes

Every note declares `Mode: atom | thesis | clip` in frontmatter (per ADR-0002 D8, extended by ADR-0004). The modeler picks atom or thesis; the formatter writes it; `clip-to-zk` sets `clip` itself; the `lint` skill reads it to apply the right required-core check and the right budget rule. ADR-0002 D2 lists the signal tables (atom: defines one concept, ≤ ~15 min / ~2000 words, sub-concepts are vocabulary; thesis: multiple supporting themes, metaphor / argument / multi-authority, ≥ ~15 min / ~2000 words). Edge case: a long deep-dive defining one concept stays atom — content wins over duration.

Authoritative skeleton definitions live in `agents/conceptual-modeler-agent.md` (output) and `agents/obsidian-formatter-agent.md` (assembly). Do not duplicate them here.

| Mode | Required core sections | Body budget rule |
|---|---|---|
| atom | `### Definition` / `### Map` / `### Links` | 500-char hard ceiling across body prose |
| thesis | `### Abstract` / `### Map` / ≥ 1 `### <Theme>` chapter / `### Links` | Per-chapter soft target 200–1500 chars; no flat ceiling |
| clip | `### Links` | None — the body is the source verbatim |

Existing notes using `### Mental Model` (for `### Map`) or `### 執行摘要` / `### Executive Summary` (for `### Abstract`) remain valid.

A clip note is a source captured as is, with `### Links` appended (ADR-0004); capture-stage edits are the one exception (ADR-0007).

Atom-mode optional sections: `### Why It Matters`, `### Boundary`, `### Code`. Thesis-mode optional section: `### 附錄`. Thesis mode does **not** carry `### Boundary` or `### Code` — the thesis bounds the argument structurally, and code-heavy sources should classify as atom.

## Note conventions (enforced, will fail validation if violated)

Filename: `Domain-Concept-Name-In-Train-Case.md` (e.g. `Web-React-Server-Components.md`).

Frontmatter schema:

```yaml
Date: YYYY-MM-DD
Type: literature
Mode: atom        # REQUIRED: atom | thesis — written by obsidian-formatter-agent from modeler's note_mode
Categories: []
Aliases: []
tags: []          # controlled vocabulary — see tools/metadata/discover.md for the list
Src: '<source-url or citation>'
```

This is the minimal set `obsidian-formatter-agent` writes (video sources add `Link: '<video-url>'`). New notes get no `Sub-Categories`, `Before` or `Next`: the folder and the generated catalog carry that, and the vault's authoring rules forbid them on new notes. Existing notes keep their fields; never strip or backfill them. Neighbor navigation is not rewired automatically; any change to it is a proposal the user approves.

Clip notes (`Mode: clip`) do not follow this block. They carry the vault's minimal set plus `Link` (see ADR-0004).

## Agent delegation pattern

<important if="writing or modifying an agent">
Agents do not call each other directly. They use the Task tool with `subagent_type: general-purpose` and a prompt that tells the subagent to read the agent file (`<zkfy-root>/agents/<name>.md` in skills, resolved to an absolute path; the sibling `agents/<name>.md` path in agent files). The prompts under `tools/` are read the same way. In a CLI without subagents (Pi), the skill reads the agent file and does its work in the session. The indirection is intentional — it lets the same agent file work both as a plugin agent and as an ad-hoc delegation target. Don't refactor it into direct calls.
</important>

## Error handling decisions (not negotiable)

- **Video transcription failure → abort the whole workflow.** No fallback to summary, no partial content. A hallucinated transcript poisons every downstream note; we'd rather fail loudly than file a wrong note.
- **Markdown extraction failure → report and stop, don't guess.** User retries with a different source.
- **Domain ambiguity → ask the user.** Don't pick heuristically.

## Body budget per mode

The budget rule depends on `Mode:` (per ADR-0002 D5). Both rules share the same calculation method below. `Mode: clip` notes are exempt from both: the body is the source verbatim (ADR-0004), and Checks 9 and 11 skip them.

### Atom mode — 500-character hard ceiling

`Mode: atom` notes carry a **500-character hard ceiling** across the body prose. `conceptual-modeler-agent` self-checks it; the `lint` skill's Check 9 enforces it as an external gate. The budget covers `### Definition`, `### Why It Matters`, `### Boundary`, and any prose surrounding diagrams or code. If an atom concept cannot fit, the modeler aborts and recommends splitting via a spinoff candidate — do not silently truncate.

### Thesis mode — per-chapter soft target

`Mode: thesis` notes are **exempt from the flat 500-char ceiling**. Instead, each `### <Theme>` chapter has a **soft target of 200–1500 chars** (counted per the same calculation rule below). Total body length across all chapters is unbounded. Dilution discipline in thesis mode is structural (one-atom-per-chapter, table-first for comparisons, quote-for-authority), not lexical — see ADR-0002 D6. When a chapter naturally exceeds 1500 chars *because it has become its own thesis-worthy topic*, the modeler triggers the D7 back-link mechanism (inline essence + `完整討論見 [[Deep-Note]]` + a spinoff candidate in the report). The `lint` skill's Check 11 flags chapters outside the 200–1500 range; Check 9 is restricted to atom mode.

### Calculation rule (shared)

Count is **Chinese characters + English words**. The following are **excluded** from the count in both modes:

- Frontmatter (the YAML block between `---` fences)
- Fenced code blocks (` ``` ` … ` ``` `)
- Embedded diagrams (Mermaid, ASCII, Image embeds — anything under `### Map` or `### Mental Model`)
- The `### Links` section

## Diagrams

Default to Image, then ASCII (`tools/diagram/ascii.md`) if that fails, resort to Mermaid, and if all three fail fall back to **Structural Bullets** (≤ 5 component lines under `### Map`). The priority order is **Image > ASCII > Mermaid > Structural Bullets** and applies even for Obsidian targets — `tools/diagram/draw.md` must honor this order, not its own legacy "use Mermaid for Obsidian" rule.
