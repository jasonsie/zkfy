# ADR-0014 — Four layers, and short names in a folder per type

Status: accepted (2026-12-23). Built in steps up to release 2.0.0.

## Context

zkfy had 14 skills in one flat folder. Their names did not show what a skill does to a note: `source-to-zk`
and `clip-to-zk` create one, `note-update` changes one, `vault-lint` checks all of them. The same work was
described in several places. For example, four skills each had their own text about links from other notes.

## Decision

1. **Four layers.** Each has its own folder.

   | Layer | Folder | What it holds |
   |---|---|---|
   | Verbs | `skills/` | what a person types |
   | Sources | `sources/` | how each kind of source becomes one file in `raw/` |
   | Tools | `tools/` | what is done to a note after its text: links, lint, diagram, metadata |
   | Git line | `git/` | the plug into agent-flow |

   How they work together:

   ```
   1. VERBS     create: clip zkfy land │ read: query │ update: mv │ delete: rm │ vault: lint index
                  │                                      │            │
   2. SOURCES   web video file notion question           │            │
                  │  any source becomes one file         │            │
   3. TOOLS     links lint diagram metadata ◄────────────┘            │
                  │                                      │            │
                ══╪═══ the user's approve ═══════════════╪════════════╪═══ nothing on GitHub before this
                  │                                      │            │
   4. GIT LINE  branch, PR, merge                      commit, push to main
   ```

2. **Verbs sit in a folder per type:** `create`, `read`, `update`, `delete`, and `vault` for work on the whole
   vault.
3. **Names are short and do not repeat the folder.** `clip`, not `create-clip`. The target set is `clip`,
   `zkfy`, `land`, `query`, `mv`, `rm`, `lint` and `index`.
4. **A command never shows its folder.** A person types `/zkfy:rm <note>`.
5. **Text says "the `rm` skill", never a bare `rm`.** `mv` and `rm` are also shell commands. Only the person can
   start these two.
6. **`lint` and `index` say "Obsidian vault" and "not for code" first in their description.** Claude may start
   them by itself, and some CLIs list them without `zkfy:`. "Run lint" in a code project must not start one.
7. **Skills with no place in the layers go.** `terminal-colors` and `x-learn-study-sop` are deleted. Git history
   keeps them.
8. **An agent file moves to the layer it serves.** For example, `diagram-agent` only draws, so it is now
   `tools/diagram/draw.md`. The folder `agents/` is gone.

   | Was in `agents/` | Is now |
   |---|---|
   | `zettelkasten-agent` | `tools/metadata/discover.md` |
   | `cross-pollinator-agent` | `tools/links/backlinks.md` |
   | `diagram-agent` | `tools/diagram/draw.md` |
   | `ascii-diagram-agent` | `tools/diagram/ascii.md` |
   | `video-agent` | `sources/video.md` |
   | `markdown-file-agent` | `sources/file.md`; its web part is `sources/web.md` |
   | `conceptual-modeler-agent` | `skills/create/zkfy/distill.md` and `distill-detail.md` |
   | `obsidian-formatter-agent` | `skills/create/zkfy/integrate.md` |

   A general subagent reads the file and does the work, as before. The CLIs no longer list the file as an agent.
   So Claude cannot start one by itself, for example when a person says "take note" or "deep summary". No Claude
   Code session stored on the maintainer's Mac had started one by name; the other CLIs were not checked.

## How the four CLIs find a skill in a type folder

Tried on 2026-12-23 with an install in a throwaway home per CLI, 12 skills in the plugin:

| CLI | Nothing listed | Type folders listed in the manifest |
|---|---|---|
| Claude Code | 7, the ones directly in `skills/` | 12 |
| Antigravity | 7 | 12 |
| Codex | 12 | 12 |
| Pi | 12 | 12 |

So `.claude-plugin/plugin.json` and `.antigravity-plugin/plugin.json` list each type folder under `skills`.
The list adds to `skills/`, which both still search.
`tests/test_portable.py` fails when a type folder is missing from either.

## Consequences

- Old commands stop working, with no alias. That is why the release is 2.0.0.
- `<zkfy-root>` is three levels above every skill. A test compares each skill's text with its depth.
- Saved runs keep their storage names, such as `refs/note-update`, so no unfinished run is lost.
- Older decision records and plans keep the old names. They describe their own time.

## Considered options

- **Names with the type in front**, such as `create-clip`. Rejected: the folder says it already.
- **Keep the flat folder and group the skills only in the README.** Rejected: the structure should be visible
  where the files are.
- **Aliases for the old names.** Rejected: every CLI would list both.
