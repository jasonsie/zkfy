# ADR-0010 — Landing goes through agent-flow

Status: accepted (2026-12-22). Replaces the side-branch landing in decision 7 of ADR-0008, and who runs the
git steps of ADR-0008 and ADR-0009. Their gates, snapshots and run records stand.

## Context

`note_land.py` and `note_update.py` each carried their own code to commit, push and merge. The two copies
disagreed on the same situation:

| Situation | New note | Update |
|---|---|---|
| The base branch holds someone else's unpushed commit | refused | pushed it along |
| The vault is on another branch | refused | pushed that branch and merged it |
| Origin refuses the push | the next `land` goes on | the commit was stranded |
| A commit of 301 to 600 lines, with the user's go | passed | could not pass |
| Two landings at once | second refused | not checked |

agent-flow already owned the same steps for code: the size rule, the pull request, the review, the
archive tag and the merge.

## Decision

1. **Git belongs to agent-flow.** `agent-flow land` commits, pushes, opens the pull request and moves the
   base branch. zkfy calls it through `scripts/landing.py` and has no such code of its own.
2. **Two endings.** A new note lands through a pull request that is reviewed, tagged and merged at once. An
   update goes straight to the base branch: no branch, no pull request, no tag.
3. **One set of rules for both.** A landing starts from the base branch, takes only its own commits along,
   goes on after a stop with the same command, and runs one at a time per vault. It brings the base branch
   level with origin before its commit: the ratchet hook rebuilds the catalogs in that commit, and a commit
   made behind origin would conflict with the catalogs origin rebuilt.
4. **zkfy keeps what only it knows.** That is: which files belong to a run, the ticked proposals, the
   catalog check, and which files the ratchet hook may add to a commit. It hands the catalog check to
   `agent-flow land push`, which runs it on the commits it is about to push, again after a rebase.
5. **Problems show early.** `plan` lists what would stop the landing, so an approve is not answered with a
   refusal.
6. **agent-flow is required to land.** Without `agent-flow land`, a landing is refused before anything is
   written. It used to go on with the size check skipped.

## Consequences

- Known gap: a landing that stopped after its commit can meet a newer note on origin when it is run again.
  When both changed the same catalog file, the rebase conflicts and the landing stops again. The commit is
  safe, and someone has to rebase the base branch and rebuild the catalogs by hand.
- An update no longer lands from a side branch. Switch the vault to its base branch first.
- An update no longer pushes other unpushed commits on the base branch. Push or drop them first.
- `note_update.py land` reports `base`, `commits`, `rebased` and `level`. `branch`, `pushed`, `merged_via`
  and `small_commits` are gone.
- `vault-reorg` staged its files and committed by hand. It was removed on 2026-12-28.
- Cloud sessions have no agent-flow and keep their own contract.

## Considered options

- **One copy of the git code inside zkfy.** Rejected: agent-flow would still hold a second one, and the size
  rule and the merge are its own.
- **Updates through a pull request too.** Rejected by the user: only a new note needs the full line.
- **Keep the old code as a fallback when agent-flow is missing.** Rejected: two landings to keep correct.

Amended 2026-12-23: cloud sessions were dropped. The text above about them no longer applies.
