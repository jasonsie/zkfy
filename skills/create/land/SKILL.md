---
name: land
description: "Review, land or discard a new note of an Obsidian vault, not a code change or an existing pull request: the note a create skill left uncommitted there gets one review gate while it is open in Obsidian, then on approve one commit, a pull request merged at once, and main fast-forwarded; or a discard of all or part of what the run created. Use when the clip or zkfy skill reaches its last step, or when the user says to approve, land or discard a pending note."
argument-hint: "[run name or note] [approve | discard …] [--vault <root>]"
---

# Land a new note

A **run** is one new note being made. The `clip` and `zkfy` skills write the note, and the source they keep, into the vault's primary
checkout `<V>` and leave them **uncommitted**, so the user reads the note in Obsidian. Nothing is
committed, no branch exists and nothing is pushed before the user approves. This skill is every run's
last step: one **review gate**, then a **landing** or a **discard**. Design:
`<zkfy-root>/docs/ADR/0009-in-place-new-notes.md`.

Each run has a **run record**, a git ref `refs/note-land/<slug>` that lists the files the run created.
It outlives the session, so a note left pending can be landed or discarded from any later session.

`<zkfy-root>` is this plugin's root: three levels above the folder this file was loaded from. Resolve every
`<zkfy-root>/…` path to an absolute path before you run it.

- `NL` = `python3 -B <zkfy-root>/skills/create/land/land.py --vault "<V>"`. It prints one JSON object. Exit 0 is
  done, 1 is an error, 2 is a refusal; `error` says why.
- `KNOW` = `python3 -B <zkfy-root>/scripts/knowledge.py --vault "<V>"`.

Rules for the whole run:

- **In-place paths.** The files are written in `<V>`. In a vault whose worktree flow is on, the person
  sets the in-place paths once with `/worktree-flow --in-place "<globs>"`; they must cover the note
  folders and `raw/*`. If the guard refuses a write with "name this work", stop and name the glob that
  is missing.
- **No worktree** for a note run, ever.
- **Git through `NL` only.** The session runs no git command that changes `<V>`. `NL` makes every commit
  and push through `agent-flow land` (`<zkfy-root>/docs/ADR/0010-landing-through-agent-flow.md`).
- **`NL land` runs only after the user's approve** in this conversation. An approve covers the runs it
  names and nothing else.

**Stop.** An `NL` exit of 1 or 2 ends the step, unless a step below says what to do with it. Report the
step, the last error line and one proposed fix. No `--no-verify`, no stash, no reset.

## What a create skill does before the gate

1. **Open.** `NL open <slug>`: a kebab-case name for the note, 40 characters at most. A refusal that the
   name is pending means an earlier run of the same note waits: show it (step 1 below) instead of
   starting again.
2. **Track.** After writing each file the run creates, `NL track <slug> <path>…`; a folder stands for
   every file under it (a clip's image folder). Mark the note with `NL track <slug> <note> --note`. A
   source the user dropped into `raw/` is tracked with `--user-file`: it lands with the note, and a
   discard leaves it. A file the run deletes again (an intermediate `raw/src-*.md`) is dropped with
   `NL forget <slug> <path>` before it is deleted.
3. **Propose.** Backlinks and map lines edit existing notes, so they are **not written**. Write them to a
   JSON file outside the vault and run `NL propose <slug> --file <json>`:

   ```json
   [{"path": "111.cs/CS-Harness.md", "kind": "backlink", "heading": "### Links", "text": "- [[CS-New-Note]] — why it relates"},
    {"path": "000.Index/CS Map.md", "kind": "map", "after": "- [[CS-Harness]]", "text": "- [[CS-New-Note]]"}]
   ```

   `heading` appends the line to that section; `after` inserts it below that exact line. A line
   that does not link the note is refused; the others come back with an `anchor`: `ready`, `present` (the line is there already), or why its place was not
   found. Fix a proposal whose place was not found, and propose again: the list is replaced whole.
4. **Lint.** `KNOW lint`: every entry whose `path` is the new note is new, and the vault's commit hook
   refuses a new issue. Fix the note, then `NL track` it again.

## Steps

### 1. Vault and run

`<V>` is `--vault <root>` when given, else the `vault` value in `~/.config/zkfy/knowledge.json`. Never
infer it from the current folder.

- **Called by a create skill:** the run is the one it opened.
- **Called by the user** ("approve the mem0 note", "discard it", `/land`): run `NL pending`.
  - One run: that one, with no question.
  - Several: match the user's words against each `slug` and `note`; unclear → ask which, as a pick list.
  - None: say that no note is pending.
  - Exit 2, "holds this run's work, but not as the run made it": another commit took the note in. Show the user
    that commit. On their word, `NL discard <slug> --keep <every path>` ends the run and changes no file.
  - A run whose `stage` is not `drafted` was stopped mid-landing: go to step 4 and land it again. One killed
    before its commit is `drafted` again: the next `NL` command takes out what it had written.

### 2. Review gate

Run `NL plan <slug>`. The user reads `<V>/<note>` in Obsidian. Show, in one gate:

- **Note:** its path, profile (`Mode`) and a three-line summary of what it says.
- **Files:** each of `files` with its lines. A `changed` note means the user typed in it after the agent's
  last write: say so; their edit lands as it is. A `missing` file stops the gate: put it back or
  `NL forget` it.
- **Proposals:** each one numbered by its `id`: the file, and the line it adds. One whose `anchor` is not
  `ready` is shown as not applicable.
- **Structural lint:** the `KNOW lint` entries on the note; none may be left.
- **Size:** `lines` against `limit`. When `over_limit` is true, say that the commit is over the
  small-commits limit and that approving allows it.
- **Landing:** "one commit on `<base>`, pushed as `<branch>`, a pull request merged at once". When
  `problems` is not empty, list them: the landing will stop until each is fixed.
- **Commit message**, in the form of `<zkfy-root>/git/message.md`:
  - Outcome: `add the <note title> note`
  - `Why:` what the note records, in the user's terms
  - `Scope:` `<note path>, its source and <k> link edits`
  - `Verified:` `structural lint, no issue on the note`

Ask:

- **With a question dialog** (AskUserQuestion): Approve (Recommended), Approve without the proposals,
  Discard. With proposals, a second `multiSelect` question lists them to tick. The free-text answer is a
  revision.
- **Without one:** print the gate and wait. "approve" passes with every ready proposal; "approve 1,3"
  with those; "discard …" goes to step 5; anything else is a revision.

### 3. Revise

Edit the files in `<V>` with the file-edit tool as the user asked, then `NL track <slug> <path>` each
edited file, lint again, and show the gate again. A new or dropped proposal: `NL propose` with the whole
list.

### 4. Land

"Approve" runs this whole step with no further question.

1. Write the commit message and the pull request body (the `matt-pr` skill's template where it is
   installed, else a summary, what changed and how it was checked) to files outside the vault.
2. Run:

   ```bash
   NL land --run <slug> <message-file> --edits <slug> <all | none | 1,3> --title "<PR title>" \
     --body-file <body-file> [--allow-large "<reason>"] [--seen <slug> <sha256>] [--reviewer <login>]
   ```

   - `--allow-large` when the gate showed `over_limit`.
   - `--seen` with `plan`'s `note_sha256` when the gate showed the note as `changed`.
   - `--reviewer` only after a refusal that no reviewer is known: ask the user for the GitHub login.
3. It does, in order, writing its progress into the run record so a stopped landing resumes:
   1. brings `<base>` level with `origin/<base>` (a fast-forward when behind);
   2. writes the ticked proposals into the existing notes;
   3. commits the run's files and those edits as one commit; the vault's hook adds its catalogs;
   4. puts the commit on top of `origin/<base>` when that moved again, and verifies the catalogs in it;
   5. pushes it to origin as `<branch>` and opens the pull request;
   6. has it reviewed, tagged and merged, the origin branch deleted and `<base>` fast-forwarded;
   7. drops the run record.

Refusals:

- **Before anything is written** (`commits` absent): the note changed after the gate (show the
  `difference`, ask again, land with `--seen`); a proposal's place is gone or its file has uncommitted
  changes (leave it out, or ask); other changes are staged; `<base>` holds commits origin lacks (the
  error names the run to land first, when one made them); a file is outside the in-place paths; another
  landing is running (land again when it ends).
- **`small-commits: …`:** the edited notes are back as they were and nothing was committed.
  Over the limit without `--allow-large` → show the gate again with the size. A message problem → fix the
  message and land again.
- **After a commit** (`commits`, `branch`, `pr` in the result): those exist. Report them and the error,
  never undo them, and land again once the cause is fixed: the done stages are skipped. The ids in
  `commits` change when the commit was put on top of a moved `<base>`. When the error is `rebase: …`,
  origin gained a note meanwhile and both changed the catalogs: landing again does not help. Say so, and
  that `<base>` has to be rebased and the catalogs rebuilt by hand; do not try it yourself.

**Several runs as one pull request.** When the user approves several pending runs together, show each
run's gate data in one gate, then pass `--run <slug> <message-file>` once per run, in the order they
should land, with one `--title` and `--body-file`. Each run is still one commit.

### 5. Discard

The user says what goes and what stays; map their words to one call:

| The user wants | Call |
|---|---|
| all of it gone | `NL discard <slug>` |
| some files gone, the run still open | `NL discard <slug> --only <path>…` |
| the run ended, some files kept in the vault | `NL discard <slug> --keep <path>…` |
| the files kept, only the run ended | `NL discard <slug> --keep <every path>` |

- Only files in the run record are ever deleted; a folder stands for the recorded files under it. The
  user's own files (`--user-file`) stay unless `--only` names them.
- **Exit 2 with a `difference`:** a file changed after it was last tracked, so the user typed in it. Show
  the difference and ask once; on yes, run it again with `--force`.
- **A run already committed** is refused: finish its landing (step 4). A refusal that names a commit holding
  the run's work and more means somebody else committed it: show that commit and ask; do not undo it.
- **A clip note made from the user's own `raw/` clip:** first undo the placement as `<zkfy-root>/sources/web.md`
  step 9 says, which leaves the clip, then `NL discard <slug>` for what is left of the record. Without
  web-clipper, `NL discard <slug>` alone deletes the same files; tell the user that the placement has to be
  undone before this clip can become a note again.
- Proposals need no undoing: none was written.
- Report `deleted`, `left` and any `empty_folders`; the folders are the user's to remove.

### 6. Report

- **Landed:** the note, the commit(s), the pull request, `<base>` level with origin (`level`) and the
  proposals applied.
- **Discarded:** what was deleted and what stays.
- **Left pending:** the run's name, and that "approve" or "discard" in any session picks it up.
