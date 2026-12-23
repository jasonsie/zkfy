# ADR-0013 — Outside tools are checked at the start, not declared

Status: accepted (2026-12-23). Replaces decision 6 of ADR-0010 in when the check happens: at the start of a
run, not at its landing.

## Context

zkfy uses two other plugins. `web-clipper` fetches web pages. `agent-flow` commits and pushes.

Only `web-clipper` was declared, under `dependencies` in `plugin.json`. A missing `agent-flow` showed up at the
end of a run, after the note was written.

Declaring both looked like the fix. A trial with Claude Code 2.1.356 showed what a declaration does:

| Tried | Skills loaded |
|---|---|
| Both tools present | 14 of 14 |
| A declared tool absent | 0 of 14, even `query`, which uses neither |

Claude Code's documentation describes no way to mark a dependency optional. Codex, Pi and Antigravity do not
read declared dependencies at all.

## Decision

1. **A missing tool stops only the commands that need it.** The others work.
2. **No tool is declared.** `web-clipper` leaves `plugin.json`, and its marketplace leaves `marketplace.json`.
3. **One list.** `scripts/needs.py` holds each tool with the oldest version that works. A newer version always
   runs, so a release of a tool never forces a release of zkfy.
4. **The check comes first.** A run asks before it writes anything. The message names the fix; zkfy never
   installs a tool itself.
5. **Dropping a run needs no tool.** Stop, discard, restore and the list of open runs always work. One case
   leaves something behind: a discarded note that was made from the user's own clip in `raw/`. Its files go,
   but web-clipper's record of it stays until `web-clipper --unadopt` runs.
6. **A version that cannot be read does not stop a run.** The version comes from the plugin file of the tool,
   found through the command on PATH. A command that is not part of a plugin has none.
7. **The real tools are tested.** `tests/test_web_clipper.py` tries every option and exit code zkfy relies on.
   The landing tests do the same for `agent-flow` with `AGENT_FLOW_CHECKOUT`.

## Consequences

- Someone who installs zkfy by hand installs both tools by hand. The README lists the commands. agent-setup
  installs all three.
- agent-setup no longer refuses a set that lacks one of the tools. Before a new set is released, run
  `needs.py` for both tools against it.
- What a tool needs itself stays its own business: Node and a browser for `web-clipper`; `gh`, a reviewer and
  Python 3.11 for `agent-flow`. Those can still stop a run later.

## Considered options

- **Declare both.** Rejected: one missing tool switches all of zkfy off.
- **Keep `web-clipper` declared and only check `agent-flow`.** Rejected: two rules and two lists of versions.
- **Accept only versions zkfy was tested with.** Rejected: every bigger release of a tool would stop zkfy.
