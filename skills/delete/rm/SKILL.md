---
name: rm
description: "Delete one vault note and every link to it: one review gate shows each line that links the note and what that line becomes (gone, kept as words, or pointed at another note) and the images only this note shows; then on approve one commit, pushed to main. Also finishes a note the user already deleted in Obsidian."
disable-model-invocation: true
argument-hint: "[note: path, filename or alias] [\"point its links at <other note>\"] [--vault <root>]"
---

# rm: delete a note

One run deletes one **note** from the vault's base branch, together with every link to it. The vault stays
as it is until the user approves: the gate shows the change as text, and the landing makes it. Design:
`<zkfy-root>/docs/ADR/0011-deleting-a-note.md`.

Each line that links the note gets one **outcome**:

| Outcome | What happens | The usual outcome of |
|---|---|---|
| drop | the line goes; a `Before` or `Next` field stays, empty | a list line that is there only for this link, a `Before` or `Next` field |
| unlink | the line stays, with the link's words in its place | prose, a table row, a line that also links something else, a list line with lines nested under it |
| repoint | the link leads to another note | nothing: the user names the note |
| text | another line takes its place | nothing: the user gives the line, or asks for a rewording |

`<zkfy-root>` is this plugin's root: three levels above the folder this file was loaded from. Resolve every
`<zkfy-root>/…` path to an absolute path before you run it.

- `ND` = `python3 -B <zkfy-root>/scripts/note_delete.py --vault "<V>"`. It prints one JSON object. Exit 0 is
  done, 1 is an error, 2 is a refusal; `error` says why.
- `NU` = `python3 -B <zkfy-root>/scripts/note_update.py --vault "<V>"`, for `resolve` only.

Rules for the whole run:

- **`ND` makes every change.** The session edits and deletes no file in `<V>`, and runs no git command that
  changes it. `ND` commits and pushes through `agent-flow land`
  (`<zkfy-root>/docs/ADR/0010-landing-through-agent-flow.md`).
- **`ND land` runs only after the user's approve** in this conversation, for the change the gate showed.
- **One note per run.** Asked to delete several, run them one after the other, each with its own gate.
- **Not for these:** a new note that has not landed (`note-land` discards it), a map, two notes that say the
  same thing (`vault-reorg` merges them).

**Stop.** An `ND` exit of 1 or 2 ends the run, unless a step below says what to do with it. Report the step,
the last error line and one proposed fix. Let the hooks and checks run as they are.

## Steps

### 1. Vault

`<V>` is `--vault <root>` when given, else the `vault` value in `~/.config/zkfy/knowledge.json`. With
neither, stop: pass `--vault <root>` or install the `vault-knowledge` binding. Never infer it from the
current folder.

### 2. Note

- **A note in the arguments:** `NU resolve "<note>"`; `<N>` is its `note`.
  - Exit 3: ask which of the `candidates`.
  - Exit 2: look for the name in `ND deleted`. Not there either → stop, listing any `suggestions`.
- **No note named:** `ND deleted`. One: that is `<N>`, with no question. Several: ask which. None: ask which
  note to delete, and resolve the answer.

`ND deleted` lists two kinds:

- `deleted`: the user deleted the note in Obsidian; the gate comes next.
- `unfinished`: the user approved the delete in an earlier run and its commit is not on origin yet, which
  holds up every other landing in the vault. Go to step 4 and run `ND land "<N>"` with nothing else.

### 3. Review gate

Run `ND plan "<N>"`, adding `--repoint <id> "<other>"` for each link when the user already said where the
links should lead. When `images` is not empty, run it a second time with `--images`: the gate asks about
them, and each answer has its own `fingerprint`, `lines` and `problems`.

Show, in one gate:

- **Note:** its path, profile and a two-line summary of what it says, so that the user sees what goes.
- **Links:** each of `links`, numbered by `id`: the file and line, `old`, and `new` ("the line goes" when it
  is null), maps marked. More than 15: group those with the same outcome, one short line each. Never leave
  one out.
- **Ambiguous links**, when there are any: a link that uses a filename other notes share. Say which note
  each leads to afterwards (`then`; null → still several).
- **Images:** each of `images`, which no other note, source or canvas shows.
- **Size:** `lines` against `limit`. When `over_limit` is true, say that the commit is over the
  small-commits limit and that approving allows it.
- **Landing:** "one commit, pushed to `<base>`". When `problems` is not empty, list them: the landing will
  stop until each is fixed.
- **Commit message**, per the `small-commits` rules:

  ```text
  docs(<folder scope>): remove the <note title> note

  Why: <why it goes, in the user's words>
  Scope: <note path>, <k> links to it in <m> files, <i> images
  Verified: no new lint issue without the note; ratchet hook and catalog check at commit
  Large-commit: <the reason, only when over_limit>
  Co-Authored-By: <the CLI's own co-author line, if it adds one>
  ```

  The folder scope is the note's top folder without its number prefix (`111.cs` → `cs`). The trailers
  form the message's last paragraph. When the user gave no reason, say what the note was superseded by or
  that it is no longer wanted; do not invent one.

Ask:

- **With a question dialog** (AskUserQuestion): Approve (Recommended) or Stop. With `images`, a second
  question: delete them too (Recommended), or keep them. Offer only "keep" when the plan with `--images` has
  a problem the other lacks, and say which. The free-text answer is a revision.
- **Without one:** print the gate and wait. "approve" passes, and "approve, keep the images" keeps them;
  "stop" stops; anything else is a revision.

**A revision** changes outcomes: map the user's words to `--drop`, `--unlink`, `--repoint` and `--text` by
link `id`, run `ND plan` again with all of them, and show the gate again. "Point them all at X" is one
`--repoint` per link, except the links in X itself, which keep their usual outcome. A repointed link with
`repeats` true sits in a file that links X already: say so at the gate, and give a list line of that kind
`--drop` instead.

### 4. Land

Write the message to a file outside the vault, then give `ND land` the same choices as the `ND plan` the user
approved, and that plan's `fingerprint`:

```bash
ND land "<N>" <the same choices> --approved <fingerprint> --message-file <file> [--allow-large "<reason>"]
```

`--allow-large` when the gate showed `over_limit`. It brings `<base>` level with origin, checks that the
change is still the one approved, makes it, commits it with the catalogs the vault's hook rebuilds, and
pushes.

Refusals:

- **Before anything is written** (`commits` absent): every file is as it was.
  - "not what was approved any more": the note or a link to it changed after the gate. `plan` in the result
    is the new state. Link ids can have moved, so make the user's choices again on it, and show the gate
    again.
  - An uncommitted edit, an update under way or a commit origin lacks: name it, and land again once the
    user has dealt with it. "Took out a link" means the user removed a link to the note by hand: that edit
    lands first, with the `mv` skill.
  - `small-commits: …`: over the limit without `--allow-large` → show the gate again with the size. A
    message problem → fix the message and land again.
- **After the commit** (`commits` in the result): the note is gone here and not on origin yet. Report the
  commit and the error, never undo it, and run `ND land "<N>"` again once the cause is fixed. When the
  error is `rebase: …`, origin gained a change to the same catalogs: landing again does not help. Say so,
  and that `<base>` has to be rebased and the catalogs rebuilt by hand; do not try it yourself.

### 5. Report

- **Landed:** the note, the commit, how many links changed and in which files, `<base>` level with origin
  (`level`), and what stays: images the user kept, and any source of the note in `raw/`. The commit holds
  the whole note, so reverting it brings the note back.
- **Stopped:** nothing changed. A note the user deleted in Obsidian is still deleted there and not committed.
