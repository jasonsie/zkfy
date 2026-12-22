# ADR-0006 — Refresh after a hand edit

Status: replaced by ADR-0012 (2026-12-22): `note-refresh` is now `note-update` with named tools. Accepted 2026-11-30. Spec: zkfy#27. Decision record: `docs/plans/note-refresh.md`. Amends the `note-update` rules for runs that come from `note-refresh`; its own cases A, B and C are unchanged.

## Decision

`/note-refresh` refreshes one target note that the user edited by hand and has not committed. It re-runs the pipeline steps that come after the prose: metadata, the Mental Model diagram, `### Links`, backlinks from other notes, a map line, and repoints of heading links the edit broke. The user's prose stays as typed. The user ticks each proposal at one refresh gate, and nothing is written before it. The result lands through `note-update`'s flow from its worktree step, as one PR of up to three commits: the hand edit with any repointed links, the refresh, the backlinks.

Why: a hand edit leaves the rest of the note stale. `note-update` case B lands the edit and nothing more. `zk-note` rebuilds a note from its source and would overwrite the prose.

## Rule changes in note-update, for a run from note-refresh only

- **Backlinks.** "No other note gains a link" becomes "no other note gains a link the user did not approve at the refresh gate". The approved backlinks land as their own commit.
- **Target.** `note-refresh` takes its target from the vault's uncommitted edits (`note_update.py edited`). A `note-update` run of its own still never reads its target off the uncommitted files.
- **Broken links.** `note-update` stops a case A run on a dirty note whose edit already breaks inbound links. A run from `note-refresh` repoints them instead. The repoints land with the hand edit in the first commit (`stage-carried --rename`), so that commit passes the ratchet.
- **Entry.** The run enters `note-update` at its worktree step. The refresh gate is its plan gate, so the map-line approval moves there.

## Why the exceptions stay narrow

- Another note changes only by a line the user ticked or a repoint of a link the user's own edit broke. Existing notes are still never edited unasked (CLAUDE.md, Vault contract).
- `note-update` never reads its target off the uncommitted files, so that a run never lands a note the user did not name. `note-refresh` takes only a note the user edited by hand, and asks which one when there are several.
- The refresh reads the edited note only. It never reads `raw/`, classifies the mode, or checks budgets; `vault-lint` keeps the budgets.

## Considered options

- **A case D in `note-update`.** Rejected: `note-update` would call pipeline agents and stop being git-only.
- **Re-synthesis through `zk-note`, with the edit as a constraint.** Rejected: it rewrites the user's prose.
- **Land the edit first, then refresh.** Rejected: the landed note is committed, and `note-refresh` takes only uncommitted edits.
- **A "refreshed up to here" marker,** to also catch edits the user committed. Rejected: one more thing to keep.
- **A commit hook or a session start-up nudge.** Rejected by the user: manual only.
- **Reading the `raw/` source.** Rejected: the edited note is the truth, and a missing capture never blocks a run.

## Consequences

- An edit the user already committed cannot be refreshed. The user runs `note-refresh` before committing.
- No plan is stored. A run stopped before its edit asks the refresh gate again.
- A first commit over the 300-line limit stops the run, as in `note-update`; there is no further split.
