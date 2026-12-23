# ADR-0009 — New notes stay in the vault, uncommitted, until approved

Status: accepted (2026-12-22). Supersedes the worktree, PR-before-review and in-PR-refactor phases of
`source-to-zk` (Step 1, Phases 4–5) and `clip-to-zk` (Steps 1, 11–12). Extends ADR-0008's in-place model
from note updates to new notes. ADR-0010 changes who runs decision 6's git steps.

## Context

`source-to-zk` and `clip-to-zk` wrote a new note in a hidden worktree, committed it, pushed it and opened
the pull request before the user had seen anything. The user then reviewed on GitHub, and every change
cost a `worktree pr <n>` round trip. Standalone `zk-note`, `notion-to-zk` and `query-to-note` wrote the
note and never committed, so their notes were landed by hand.

The user asked that a new note remain a local change, that nothing reach origin before they have seen
and approved it, and that the pull-request steps run only then.

## Decision

1. **In place.** A note skill writes the note, and the source it keeps, into the vault's primary
   checkout and leaves them uncommitted, so Obsidian shows the note. In a vault whose worktree flow is
   on, this needs agent-flow's in-place paths to cover the note folders and `raw/*`.
2. **A run record.** A run is one new note being made. Its record, a tree under `refs/note-land/<slug>`,
   lists the files the run created and keeps each as the agent last wrote it. It marks what a landing
   commits and what a discard may delete, tells parallel runs' files apart, and outlives the session.
3. **No git state before approval.** No commit, no branch, no push, no worktree.
4. **Proposals, not edits.** Backlinks and map lines edit existing notes, which parallel runs may share.
   They are stored in the run record as text and written only during the landing.
5. **One review gate.** The user reads the note in Obsidian; the gate lists the files, the proposals to
   tick, the lint result, the commit's size and the commit message. Approve lands, free text revises in
   place, discard removes.
6. **One approval lands it.** Under a lock that lets one landing run at a time, `note_land.py land`:
   brings the base branch level with origin; writes the ticked proposals; makes one commit per run on
   the local base branch (the vault's hook adds its catalogs); verifies HEAD's catalogs; pushes the
   commit to origin as `docs/note-<slug>`; opens the pull request; lands it with `agent-flow approve`
   (review, archive tag, merge commit, branch deleted, base fast-forwarded); drops the record. The
   vault's files never move, and the branch exists only on origin, only from the push.
7. **One commit per run.** A commit over the small-commits limit is flagged at the gate, and the
   approval covers it. `commit check` has no session, so it cannot see the retry the rule allows over
   300 lines; the user's go stands for that retry.
8. **Discard is a tool.** The user says what goes and what stays; the model maps that to `discard`,
   `--only` or `--keep`. Only files in the run record are deleted; a file changed since it was last
   tracked needs the user's yes; the user's own source (`--user-file`) is left.
9. **Several runs.** Each note is its own run, gate and pull request by default; several pending runs
   can land as one pull request, one commit each.
10. **One tail.** The gate and landing are the `note-land` skill, which all five note skills end with
    and which the user can call later for a pending run.
11. **Cloud sessions** keep their rule: no run record and no gate; the vault's cloud contract commits.

## Considered options

- **Keep the worktree and commit, and only hold back the push.** Rejected: the user still could not see
  the note in Obsidian before approving.
- **A local branch checked out in the vault.** Rejected: one checkout holds one branch, so a second
  parallel run would carry the first run's uncommitted files onto its branch and both would commit there.
- **A draft local branch built off-tree per run.** Rejected: a branch nobody checks out, and the final
  commit is rebuilt at approval anyway so that the hooks run.
- **Copy the files into a worktree at approval and ship from there.** Rejected: it brings back the
  carry and the land check that ADR-0008 dropped, and the note blinks out of Obsidian during landing.
- **Write approved backlinks before the gate.** Rejected: git commits whole files, so the run that lands
  first would carry another run's line, pointing at a note not yet committed, and the hook refuses it.
- **A pull request left open for a second approval.** Rejected: the vault would hold uncommitted copies
  that drift from the PR, and the base branch could not fast-forward over them.
- **No pull request, a commit pushed to the base branch.** Rejected: the user keeps the PR, the archive
  tag and the merge commit as the record of each new note.
- **Keep the old flow as a fallback or behind a flag.** Rejected: two flows to keep correct. When the
  guard refuses a write, the run stops and names the missing in-place glob.

Amended 2026-12-23: cloud sessions were dropped. The text above about them no longer applies.
