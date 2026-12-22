# ADR-0011 — Deleting a note

Status: accepted (2026-12-22)

## Context

zkfy could make a note, change one and merge several, but not delete one. A delete was done by hand: remove
the file, search for the links to it, fix each line, rebuild the catalogs, commit. A link that was missed
stayed broken until a lint run found it, and a clip note left its image folder behind.

A link also carries more than its target. "Related to [[X]] because …" means nothing without X, while "see
[[X|the old idea]], 2026" is still a sentence once the link is gone. Which one it is decides whether the
line goes or stays, and only a reader of the line can be sure.

## Decision

1. **A command of its own.** `note-delete` deletes one note and handles every link to it. It lands as an
   update does: one commit, pushed straight to the base branch, with no branch, pull request or tag.
2. **One gate, before anything changes.** An update is reviewed in Obsidian, in place. A delete has nothing
   to read there, so the gate shows it as text: every line that links the note, and the exact line it
   becomes.
3. **Each line has an outcome.** The script proposes one from the line's shape: a list line that is there
   only for the link goes, any other line keeps its words. The user can change any of them, or point the
   link at another note. A heading the other note lacks is left out of the link.
4. **All links count.** Prose, tables, embeds, Markdown links, maps, and the `Before` and `Next` fields.
   Links in code are text and stay. A link whose filename several notes share is listed, with the note it
   leads to afterwards.
5. **Images are asked about.** The images that no other tracked file names are listed at the gate. They go
   or stay with the user's answer, never unmentioned.
6. **Approval is bound to the change.** `plan` returns a fingerprint of the old and new content of every
   file. `land` brings the base branch level with origin first, computes the change again, and refuses when
   the fingerprint differs.
7. **Git is the undo.** The landing refuses when a file it touches has uncommitted edits, so git holds the
   old version of each, and no snapshot is kept. A refused commit puts every file back. Only a commit that
   is not on origin yet is recorded, under `refs/note-delete`, so that any later session can finish it.
8. **A note deleted in Obsidian is a request.** `deleted` lists the notes that are gone from the vault and
   still in git; the same gate then finishes the job.

## Consequences

- A delete that would leave a new lint issue is refused, a link the user typed at the gate included.
- A landing that is killed between its writes and its commit leaves edited files. Git has their old
  versions. The next `plan` names each one: it also looks for uncommitted edits that took out a link,
  because the commit would leave the committed version, link included, on the base branch.
- A distilled note's source in `raw/` stays. Nothing records which note a source belongs to once it has
  landed.
- An image outside the vault's in-place paths cannot be deleted by a landing. The gate says so, and the
  image stays.
- Maps are refused. The scope policy names them, so a map goes by hand, together with its entry there.

## Considered options

- **Delete first, then let lint find the broken links.** Rejected: the vault is broken in between, and lint
  cannot say what a line should become.
- **Always drop the line.** Rejected: it removes sentences that still say something.
- **Through a pull request, like a new note.** Rejected by the user: only a new note needs the full line.
- **A `delete` mode of `note-update`.** Rejected: an update's snapshot, markers and in-place review have no
  use here, and its skill is long already.
