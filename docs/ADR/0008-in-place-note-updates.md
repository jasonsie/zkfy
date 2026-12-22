# ADR-0008 — In-place note updates

Status: accepted (2026-12-14). Supersedes `note-update`'s worktree, carry, PR and land-check flow, and
the landing part of ADR-0006 (its "Entry" rule, and "lands through note-update's flow from its worktree
step"). ADR-0006's proposal and refresh-gate rules stand. ADR-0010 replaces decision 7's
side-branch landing and who runs the git steps. ADR-0012 replaces ADR-0006, the second commit for backlinks
in decision 6, and the early pick of fixes.

## Context

A run on 2026-12-14 updated one thesis note from `<r:…>` instructions the user had typed into it in
Obsidian. It cost too much:

- **Instruction.** The user had to say "follow the instructions in the note": the run gave the markers no
  meaning of its own.
- **Commits.** The flow carried the hand edit into a worktree and planned two commits: the hand edit with
  its instruction lines first, then the agent's edit. The user rejected that. Their words: "present the
  completed version, no instruction-noting".
- **Branch name.** The branch name matched an already-merged PR, so `ship-pr` pointed at it.
- **Land check.** It refused to bring the user's copy to the merged version, and the user restored and
  fast-forwarded by hand.
- **Review.** The user never saw the final note in Obsidian before approving.

## Decision

1. **Instruction.**
   - `<r:…>` lines are the instruction channel. Each line is about the block right below it.
   - Together with the user's uncommitted edits in the note, and any instruction in the arguments, they
     are what the run carries out.
   - A note with markers is case A, with no instruction needed.
2. **Target.**
   - A note named in the arguments wins.
   - With no name, the target comes from the uncommitted notes (`note_update.py edited`), those with
     markers first. One candidate is taken without a question; several are a pick list; none means ask.
   - This replaces the rule that `note-update` never reads its target off the uncommitted files.
3. **In place.**
   - The agent edits the note in the vault's primary checkout, so Obsidian shows the result.
   - In a repo whose worktree flow is on, this needs agent-flow's in-place paths
     (`worktree-guard.inPlace`, set only by the person through `/worktree-flow --in-place`). Those let
     file edits through, and nothing else.
   - Every git step runs inside `note_update.py`.
4. **Snapshot.**
   - Before any write, the run keeps the note under `refs/note-update/<id>`, and every other file it
     will write: a git tree, so the blobs stay reachable.
   - Stop puts each file back byte for byte. If the user typed in the note after the agent's last edit,
     Stop asks first.
   - The ref also marks a run under way, so a stopped session resumes from git.
5. **One review gate.**
   - The plan gate is gone; the user reviews the final version in Obsidian.
   - Approve lands. Free text revises in place. Stop restores.
   - The refusals before any write stay: a clip note's body, a rename, a merge, a re-source.
6. **One commit.**
   - The finished note lands as one commit, with the links repointed for it and an approved map line;
     ticked backlinks are a second commit.
   - No marker line may land. The commit holds only the run's files; the vault's ratchet hook adds its
     catalogs.
   - A note changed after the agent's last edit is shown again before landing.
   - An over-limit commit is the user's call (`ALLOW_LARGE_COMMIT`), with no split: the heading-renames
     split of the worktree flow is gone.
7. **Landing.**
   - **On the base branch:** commit and push. If origin moved, rebase once with `--autostash` and push
     again; a conflict leaves the commits local and stops.
   - **On another branch:** commit, push it, then bring it onto the base branch, by a fast-forward push
     or else a pull request merged at once with a merge commit. The review gate lists the branch's other
     commits that land with it.
   - There is no PR review, approval or archive tag for a note update.
8. **Checks kept.**
   - The ratchet pre-commit hook still runs.
   - The small-commits rules still apply: `land` runs `agent-flow commit check` itself, since a commit
     made by a script never meets that hook.
   - The vault's Verify (fresh catalogs) is checked on HEAD before the push.

## Considered options

- **Switch the vault's worktree flow off.** Rejected: the guard keeps protecting everything else in the
  vault, and the person keeps the switch.
- **Keep the worktree and PR, and mirror the final note into Obsidian for review.** Rejected: it keeps
  the carry, the branch names and the land check, the parts that failed. Only the view would change.
- **Two commits, the hand edit first.** Rejected by the user: instruction lines would enter history.
- **Ask the guard for a session-wide grant, or detect the running skill.** Rejected: a grant per session
  is one more step each run, and no CLI reliably tells the guard which skill is running.
