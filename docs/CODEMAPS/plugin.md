<!-- Kept by hand; updated 2026-12-28 for 2.0.0 -->

# zkfy Plugin Codemap

## How a new note is made

```
source ──► sources/capture.md picks web.md │ video.md │ file.md │ notion.md │ question.md
             └─► one file in raw/, its facts, and who owns it
                   │
   the clip skill ─┤                      ├─ the zkfy skill
     discover.md (place, tags)            │    discover.md ► distill.md ► draw.md ► integrate.md
     clip.py: same words, frontmatter     │
                   └──────────┬───────────┘
                links.md (proposals) ► lint
                              │
                the land skill: review gate ► land.py ► git/landing.py ► agent-flow land
```

### Vault Retrieval — Scoped CLI

```
vault-knowledge search "<terms>" --limit N
  → ranked paths + headings + excerpts
vault-knowledge read "<path>" --heading "<Heading>"
  → actual section text (cite before claiming)
```

Read-only and scoped by the vault's `docs/knowledge/scope.json`; `raw/` is excluded. Commands and skills call the CLI directly.

## Skills

Claude Code and Antigravity find the type folders because `.claude-plugin/plugin.json` and `.antigravity-plugin/plugin.json` list them under `skills`; Codex and Pi search `skills/` at any depth.

| Skill | Purpose |
|-------|---------|
| `create/clip/` | Files a source verbatim as a `Mode: clip` note (`clip.py` does the exact steps; ADR-0004, ADR-0007) |
| `create/zkfy/` | Distills a source into one atom or thesis note (`distill.md`, `distill-detail.md`, `integrate.md`; ADR-0001, ADR-0002) |
| `create/land/` | A new note's review gate, landing and discard: the last step of both (`land.py` keeps the run record; ADR-0009, ADR-0010) |
| `read/query/` | Read-only vault queries via `vault-knowledge search` / `read` |
| `vault/index/` | Catalog generation: `.claude/index.md` and related files are produced only by `vault-knowledge build` |
| `vault/lint/` | 12 semantic health checks: contradictions, staleness, orphans, missing pages, weak links, concept gaps, cross-ref gaps (1-7), plus Concept-First / Hybrid Mode / clip-aware conformance (8-12); methods in `references/checks.md`. Fixes for 5-7 and 10 proposed, applied on user approval |
| `update/mv/` | Lands one note's update on main: an instruction, named tools (`tools/<tool>/`), a rename or move (every link to the note is rewritten, by `tools/links/relink.py`) or the user's own edit, one review gate, one commit pushed (`skills/update/mv/mv.py` does the mechanical steps, `agent-flow land` the git steps; ADR-0008, ADR-0010, ADR-0012); not part of the 3-stage pipeline |
| `delete/rm/` | Deletes one note and every link to it: one gate that shows each line's outcome, one commit pushed (`skills/delete/rm/rm.py` does the mechanical steps, `agent-flow land` the git steps; ADR-0011) |

## Sources, tools and git

No file here is a plugin agent: a general subagent reads it and does the work, or the session does where the CLI has no subagents.

| File | Purpose |
|------|---------|
| `sources/capture.md` | Which file handles a source, what each must deliver, the rules for all |
| `sources/web.md` | The only place that calls `web-clipper` |
| `sources/video.md`, `file.md`, `notion.md`, `question.md` | A transcript, a copy, a Notion page, an answer from the vault |
| `tools/metadata/discover.md`, `metadata.md` | A note's place, tags and related notes; the same for an existing note |
| `tools/links/links.md`, `backlinks.md` | The note's own links, and the lines other notes would gain |
| `tools/links/proposals.py`, `relink.py` | Those lines at the landing, and undoing a killed one; the links to a renamed note |
| `tools/diagram/diagram.md`, `draw.md`, `ascii.md`, `canvas.md`, `canvas.py`, `picture.md`, `picture.py` | The choice of a diagram, and each kind |
| `tools/lint/lint.md` | The note's own structural defects |
| `git/landing.py`, `checkout.py`, `attempt.py`, `message.md` | The plug into agent-flow; paths and records; whether a killed landing made its commit; the commit message |

## Entry-point skills (user-invoked; `/zkfy:<name>` in Claude Code)

| Skill | Trigger | Pipeline Steps |
|-------|---------|----------------|
| `clip` | URL, `raw/` clip, video, Notion page, file, text or question | open run --> duplicate check --> capture --> discover --> preview --> place and write --> remove the capture --> links, lint --> `land` |
| `zkfy` | the same | open run --> capture --> discover --> distill --> diagram --> integrate --> links, lint --> clean up --> `land` |
| `land` | [run name or note] [approve or discard] | pending --> plan --> review gate --> land (level, ticked proposals, one commit, catalogs, push, PR, approve, fast-forward) or discard |
| `lint` | Directory path [--fix] [--checks] | semantic checks --> [proposed fixes 5,6,7,10, applied on approval] |
| `mv` | Note path, filename or alias [tools] [instruction] | resolve or `edited` --> state (case, resume) --> plan --> snapshot --> edit in place, named tools --> edit-check, repoint, propose, rename --> review gate --> land (level, ticked lines, one commit, push) |
| `rm` | Note path, filename or alias | resolve or `deleted` --> plan (links with outcomes, images, fingerprint) --> review gate --> land (level, compare the fingerprint, one commit, push) |

## Hooks

| Event | Script | Purpose |
|-------|--------|---------|
| PreToolUse (Write/Edit .md) | `guard.sh` | A configured vault decides (deny for `raw/`); elsewhere, when the session's working directory is no vault, a new note (frontmatter with `Type:` and `Categories:`) inside it goes to `./output/`. The root is the payload's `cwd`, else the git work tree holding the file, never the hook's pwd. Other Markdown, edits, writes over an existing file and paths outside the root are left where they are |
| PostToolUse (Write .md) | `reminder.sh` | Remind about separate catalog maintenance after note writes (a vault is a folder with a built catalog, `.claude/index.md` or `.claude/index/manifest.json`; a bare `.claude/` is none) |

One script per event, four ways in: `hooks/claude.json` (Claude Code, `"${CLAUDE_PLUGIN_ROOT}"` quoted), `hooks/codex.json` (Codex, merged into `~/.codex/hooks.json`: `bin/zkfy-hook` hands each file of an `apply_patch` patch to the script in Claude Code's shape), the root `hooks.json` (Antigravity: relative paths, the plugin root as cwd, `toolCall.args.Path`; its PostToolUse returns nothing to the agent, so the reminder rides on the PreToolUse allow) and `extensions/zkfy.ts` (Pi: `tool_call` and `tool_result` around `write` and `edit`, in Claude Code's shape). Each script tells the two payload shapes apart by the `toolCall` key; `tests/test_hooks.py`, `tests/test_zkfy_hook.py` and `tests/test_pi_extension.py` cover them.

## External Dependencies

| Dependency | Location | Required |
|------------|----------|----------|
| `obsidian-note.prompt.md` | `~/.claude/prompts/` | Optional override, read after the vault's `docs/workflows/vault-authoring.md` |
| Vault domain folders | Target vault (auto-discovered) | Yes |
| `000.Index/` MOCs | Target vault | Optional but recommended |
| `raw/` | Target vault | Source drop zone (excluded from queries) |
| `.claude/log.md` | Target vault | Frozen history, no longer written |
| `.claude/index.md` | Target vault | Generated only by `vault-knowledge build` |
| `agent-flow` plugin | The `agent-flow` command on PATH; `scripts/needs.py` holds the oldest version that works | Every landing |
| `web-clipper` plugin | The `web-clipper` command on PATH; `scripts/needs.py` holds the oldest version that works | Web pages, through `sources/web.md` |
| Notion MCP server | `.mcp.json` (Claude Code, Codex), `mcp_config.json` (Antigravity), `extensions/zkfy.ts` (Pi) | Notion pages |

## File Structure

```
zkfy/
  .claude-plugin/plugin.json     # Plugin manifest (the one version)
  .codex-plugin/plugin.json      # Codex's manifest: skills and the server, no hooks
  .antigravity-plugin/plugin.json # Antigravity's native manifest
  .mcp.json, mcp_config.json     # Notion MCP server: Claude Code and Codex; Antigravity
  hooks.json                     # The hooks for Antigravity (relative paths, plugin root as cwd)
  extensions/zkfy.ts             # Pi: the hooks around write and edit, and the Notion server
  bin/vault-knowledge            # The knowledge CLI on PATH (bind, unbind, knowledge.py commands)
  bin/zkfy-hook                  # guard | reminder: the two hooks for Codex, by a fixed name
  skills/                        # 8 skills, one folder per type
    create/clip/                 # SKILL.md, clip.py
    create/zkfy/                 # SKILL.md, distill.md, distill-detail.md, integrate.md
    create/land/                 # SKILL.md, land.py
    read/query/
    update/mv/                   # SKILL.md, mv.py
    delete/rm/                   # SKILL.md, rm.py
    vault/index/, vault/lint/
  sources/                       # capture.md, web.md, video.md, file.md, notion.md, question.md
  tools/                         # Shared tools, one folder each
    links/                       # links.md, backlinks.md, proposals.py, relink.py
    lint/                        # lint.md
    diagram/                     # diagram.md, draw.md, ascii.md, canvas.md, canvas.py, picture.md, picture.py
    metadata/                    # metadata.md, discover.md
  git/                           # attempt.py, checkout.py, landing.py, message.md (a landing's commit message)
  scripts/                       # knowledge.py, needs.py
  hooks/
    claude.json                  # PreToolUse + PostToolUse hooks (Claude Code)
    codex.json                   # The same hooks for ~/.codex/hooks.json
    guard.sh                     # ZK structure validation
    scope.py                     # The hooks' bridge to a vault's scope policy
    reminder.sh                  # Auto-index signal (vault = built catalog)
  docs/CODEMAPS/                 # This codemap
  tests/                         # unittest, incl. test_portable.py, test_hooks.py, test_mv_rename.py, test_pi_extension.py
```
