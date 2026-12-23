# note-refresh — decision record

Status: replaced by ADR-0012 (2026-12-22): `note-refresh` is now `note-update` with named tools. Interview held 2026-11-30, 19 questions answered by the user; seam check and Q18r settled while writing the spec, the same day. Spec: zkfy#27, delivered in #28–#32. Rules: `docs/ADR/0006-refresh-after-a-hand-edit.md`.
Subject: a zkfy skill that re-runs the later steps of the zk-note pipeline on one note after the user edits that note by hand in Obsidian.

## Problem

- A hand edit lands today through `note-update` case B: the user's edit, exactly as typed.
- Nothing updates what the edit leaves stale: tags, aliases and categories chosen for the old text, a Mental Model diagram of the old idea, Links found for the old concept, backlinks other notes never got.
- `zk-note` cannot help. It builds a note from a source, so it would overwrite the user's prose, and `note-update` refuses that case ("rebuild it from its source (zk-note)").

## Flow

```
you edit note B in Obsidian (uncommitted)
  → /zkfy:note-refresh
      target: B, read from the vault's git status (one note per run)
      proposals: metadata · diagram · Links · backlinks in other notes
      gate 1: you tick the proposals
  → note-update, plan gate skipped
      commit 1: your edit (+ repointed links) · commit 2: the refresh · commit 3: approved backlinks
      gate 2: diff gate → PR → approve
```

## Decisions (2026-11-30)

| # | Decision | Reason |
|---|---|---|
| Q1 | The user's prose stays as typed. Only the steps after the prose re-run. | The edit is why the run exists; re-synthesis would overwrite it. |
| Q2 | Steps that re-run: metadata (the Discover step's tags, Aliases, Categories), the diagram, `### Links`, and backlinks in other notes. No mode or budget step. | The user's pick. Mode stays as written. |
| Q3 | A body over budget gets no mention from `note-refresh`. `note-update`'s diff gate still shows its own `budget.warnings`; that stays. | Budgets are `vault-lint`'s job (Checks 9 and 11); a hand edit is the user's own. |
| Q4 | The target comes from the vault's git changes. | The user's words: "we could see the git changes". Q5 and Q6 settle the trigger and which changes count. |
| Q5 | Manual only: the user runs `/zkfy:note-refresh`. No hook, no start-up nudge. | The user's pick over a session start-up nudge and a commit hook. |
| Q6 | "Changed" means uncommitted: a modified note in `git status`. | No marker to keep. Consequence: an edit the user already committed is not picked up (Q19). |
| Q7 | One note per run. | Matches `note-update`. |
| Q8 | The result lands through `note-update`: worktree, diff gate, commits, PR, approve. | One git flow; nothing duplicated. |
| Q9 | A backlink in another note (C gains `[[B]]`) is applied when the user approves it, as its own commit in B's PR. | Keeps the link graph current without editing any note unasked. |
| Q10 | Metadata values may be added and removed, each one ticked by the user. No frontmatter key is added or removed; `Date`, `Src`, `Link` and `Mode` stay; legacy keys such as `Sub-Categories` stay. | Stale tags go; the frontmatter rules of `note-update` step 6 hold. |
| Q11 | The diagram is redrawn only when it no longer fits the edited text. The user sees old and new and picks one. A `### Mental Model` the user edited is never touched: "edited" means the section differs from `HEAD` in that note, compared the way `note_update.py edit-check` compares sections. | A diagram that still fits is not churned. |
| Q12 | The refresh reads the note only, never `raw/`. Additions the source lacks stay unmarked. | The edited note is the truth; a missing clip never blocks a run. |
| Q13 | Every note kind is taken; a step that cannot apply is skipped. atom and thesis get all steps; clip and legacy notes get metadata and links only. A clip body is never touched. | One command for every note. |
| Q14 | Two stops: gate 1 (proposals) and `note-update`'s diff gate. `note-update`'s plan gate is skipped. | The ticked proposals are the plan; the diff is still seen before commit. |
| Q15 | A separate skill. `note-update` stays git-only. | `note-refresh` owns the pipeline steps and runs alone in Pi; `note-update` gains one entry, not the agents. |
| Q16 | Name: `note-refresh`. | Says what it does; pairs with `note-update`. |
| Q17 | The map line is approved in gate 1, as one more proposal beside the metadata, diagram and backlinks. | Every approval comes before anything is written; skipping the plan gate (C3) leaves no other place for it. |
| Q18 | The user's edit already breaks a link (C links `[[B#Caching]]`, the heading is now `### Cache Layers`): the edit lands alone first through `note-update` case B, which repoints the link in its own PR; then the user runs `note-refresh` again on the clean note. | `note-update` step 4 stops a case A run on such a note (`broken_by_edit`); landing the edit first loses nothing. |
| Q19 | Confirmed: only uncommitted edits are refreshed. The user runs `note-refresh` before committing an edit. | Keeps Q6 with no marker to maintain. |
| Q18r | Replaces Q18. A link the user's edit broke is repointed inside the run: commit 1 is the user's edit plus the repointed links (what `note-update` case B would commit), commit 2 the refresh, commit 3 the backlinks, one PR. The repoints are approved at gate 1. | Q18 conflicted with Q19: once the edit landed alone, the note was committed and `note-refresh` could no longer take it. |
| H1 | `note-refresh` cannot invoke `note-update` (`disable-model-invocation`). It reads `note-update`'s SKILL.md and continues at its step 5 with the approved proposals as the plan. No plan file is kept: a run stopped before its edit is resumed by rerunning `note-refresh`, which asks gate 1 again. | Settles O1; matches `note-update`, which keeps no plan either. |
| T1 | One test seam: the `note_update.py` command line. New `edited`; `commits` gains a backlinks group; `stage-carried` takes the repoints. The agents' judgement calls go to one acceptance run. | The user's pick at the seam check. |

## Defaults (proposed by the agent; the user went ahead without objecting, 2026-11-30)

| # | Default |
|---|---|
| D1 | Several uncommitted notes: a dialog picks one; a `<note>` argument picks among them. None: stop and say so. Maps and `raw/` files are never targets. |
| D2 | Nothing to propose: say so and offer `note-update` case B, which lands the edit alone. |
| D3 | An edit that moves the note to another domain: one report line; the rename is `vault-reorg`'s. |
| D4 | The existing agent files run with a refresh brief, and no agent is added. `zettelkasten-agent` proposes metadata and related notes but picks no concept or domain. `diagram-agent` gets no source image (Q12), so its chain starts at ASCII; the plugin's Image > ASCII > Mermaid > Structural Bullets order holds. `cross-pollinator-agent` runs with `Dry run: true`. `obsidian-formatter-agent` does not run: `note-update`'s edit step writes the file. |
| D5 | `note-check` (`docs/plans/note-check.md`) is not called. |
| D6 | In Pi, which has no subagents, the skill does the agents' work in the session; without a dialog, it prints numbered lists. |

## Contract changes

| # | Change | Where |
|---|---|---|
| C1 | `note-refresh` reads its target off the uncommitted files, which `note-update` step 2 forbids for its own runs. That rule stays in `note-update`. A new `note_update.py` command lists the uncommitted notes in scope. | `scripts/note_update.py`, `tests/test_note_update.py` |
| C2 | "No other note gains a link" becomes "no other note gains a link the user did not approve in `note-refresh`'s gate". The diff gate's "Other files touched" list adds the approved backlink files. They land as their own commit, which `commits` plans next to today's heading-rename split; that commit stays under the 300-line small-commits limit. | `skills/note-update/SKILL.md`, `note_update.py commits` |
| C3 | `note-update` gains one entry: a plan approved by `note-refresh` skips the plan gate and starts at the worktree step. The plan gate also holds the map-line approval (an alias change in Q10 can alter a map line), so the map-line approval moves to gate 1 (Q17). | `skills/note-update/SKILL.md`, `note_update.py state` |
| C5 | `note-update` step 4 stops a case A run whose `broken_by_edit` is not empty; a run from `note-refresh` is exempt (Q18r). `stage-carried` gains `--rename` pairs: it stages the carried copy with its own links repointed, plus each linking note's `HEAD` copy with only the repoint, so a backlink in the same file waits for commit 3. | `note_update.py stage-carried`, `skills/note-update/SKILL.md` |
| C4 | C1, C2 and C5 change rules shared by skills, so they get an ADR (0006) and a line in `CLAUDE.md`. `CLAUDE.md` and `README.md` also count seven skills instead of six. | `docs/ADR/`, `CLAUDE.md`, `README.md` |

## Build, after review

1. ADR-0006 for C1, C2 and C5 (`domain-modeling` skill).
2. `note_update.py`: the uncommitted-notes command, backlink files, the refresh entry. Tests first (`tdd` skill).
3. `skills/note-refresh/SKILL.md` (`writing-for-agents`, `portable-plugin` skills).
4. Edits to `skills/note-update/SKILL.md`, `CLAUDE.md` and `README.md`.
5. `tests/test_portable.py`, `agy plugin validate --strict`, version bump (`portable-plugin` skill).
6. One worktree, commits under 300 lines, a PR (`worktree-guard`, `small-commits`, `ship-pr` skills).
