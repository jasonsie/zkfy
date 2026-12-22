---
name: note-update
description: "Land an update to one vault note on main, edited in place so Obsidian shows the result before you approve: the `<r:…>` instruction lines you typed into the note, an instruction you give, fixes you pick from its structural defects, or your own Obsidian edit as it stands; broken heading links repointed and one approved map line; then one review gate, one commit and a push."
disable-model-invocation: true
argument-hint: "[note: path, filename or alias] [instruction] [--vault <root>]"
---

# Note update

One run lands one **target note**'s update on the vault's base branch. The agent edits the note **in
place** in the primary checkout, so the user reads the final version in Obsidian. One **review gate**
follows, then one commit, pushed. Design: `<zkfy-root>/docs/ADR/0008-in-place-note-updates.md`.

The **instruction** is made of three things:
- the note's `<r:…>` **marker lines**, each about the block right below it;
- the user's own uncommitted edits in the note;
- any instruction given in the arguments.

The cases:

- **case A:** markers in the note, or an instruction: the agent carries them out and removes every marker;
- **case B:** the user edited the note by hand, with no markers and no instruction: the run lands the edit;
- **case C:** neither: the run lists the note's structural defects, the user picks fixes (or types an
  instruction), and it goes on as case A.

Two other files may change:
- **Inbound links** to a heading the update renamed or removed are repointed in the same commit.
- **One map line** changes, only when the user approves it.

No other note gains a link, except a backlink ticked in a run from the `note-refresh` skill.

`<zkfy-root>` is this plugin's root: two levels above the folder this file was loaded from. Resolve every
`<zkfy-root>/…` path to an absolute path before you run it.

- `NU` = `python3 -B <zkfy-root>/scripts/note_update.py --vault "<V>"`. It prints one JSON object.
  Exit 0 is done, 1 is an error, 2 is a refusal, 3 is resolve's several matches; `error` says why.
- `KNOW` = `python3 -B <zkfy-root>/scripts/knowledge.py`, always with an explicit `--vault`.

The edits happen in the primary checkout `<V>`.
- **In-place paths.** The person sets them once with `/worktree-flow --in-place "<globs>"` (agent-flow's
  worktree-guard). If the guard refuses an edit with "name this work", they are not set: stop and say so.
- **No worktree.** Never make one for this run.
- **Git through `NU` only.** The session runs no git command that changes `<V>`. `NU` commits and pushes
  through `agent-flow land` (`<zkfy-root>/docs/ADR/0010-landing-through-agent-flow.md`).

**Gate.**
- **With a question dialog** (AskUserQuestion): ask with Approve (Recommended) and Stop. The dialog's
  free-text answer is a revision.
- **Without one:** print the gate and wait. Only the reply "approve" passes; "stop" stops; anything else
  is a revision.

**Stop.** An `NU` exit of 1 or 2 ends the run, unless a step below says what to do with it.
- Report the step's name, the last error line and one proposed fix.
- Let the hooks and checks run as they are: no `--no-verify`, no stash or reset.

## Steps

### 1. Vault

`<V>` is `--vault <root>` when given, else the `vault` value in `~/.config/zkfy/knowledge.json`. With
neither, stop: pass `--vault <root>` or install the `vault-knowledge` binding. Never infer it from the
current folder.

Done when `<V>/docs/knowledge/scope.json` exists.

### 2. Target

- **A note in the arguments:** run `NU resolve "<note>"`. `<N>` is its `note`; report its `profile` and
  `matched_by`.
  - Exit 3: ask which of the `candidates`. A dialog holds four; name the others in the question.
  - Exit 2: stop, listing any `suggestions`.
- **No note named:** `NU edited` lists the notes with uncommitted edits, those with markers first.
  - One entry: that is `<N>`, with no question.
  - Several: ask which, as a pick list naming each one's `markers`.
  - None: ask which note to update, and resolve the answer.

Done when `<N>` is one eligible note path.

### 3. State

Run `NU state "<N>"`, adding `--instruction-given` when the user gave an instruction. Keep its `case`.
Go on at `next_step`:

| `next_step` | Go to |
|---|---|
| `fixes` | step 3a |
| `snapshot` | step 4 |
| `edit` | step 6: a run is under way and markers or the instruction are left |
| `review` | step 7: a run is under way and its edit is done |
| `land` | step 8.3: the user approved, and the landing stopped after its commit |
| `stop` | stop with `reason`; when it says the note has no defects to fix, ask for an instruction (step 3a) |

- A run under way is found from its snapshot ref, never from stored state.
- When `snapshot.changed_since_agent` is true, the user typed in the note after the agent's last edit.
  Show that at the review gate.

### 3a. Pick fixes (case C)

`defects` lists the note's own structural defects, each with its `rule`, `detail` and `fix`. Ask which to
make:
- **The options:** in a dialog, `multiSelect`, one option per `pickable` defect, its `fix` in plain words.
  Name any beyond four in the question. The dialog's own free-text answer is the user's instruction instead.
- **Not pickable:** a defect that is not `pickable` is named with its `why`, never offered.
- **A picked `field` fix:** adds that key; step 6 passes it to `edit-check`.

The picks, or the user's words, are the instruction from here on: go on as case A. An answer that picks
nothing and gives no instruction stops the run.

### 4. Check before writing

Run `NU plan "<N>"`. Read `<V>/<N>`, and `<V>/docs/workflows/vault-authoring.md` when the vault has it.
Stop, with the reason and before any write, when the change would:

- touch a clip note (`profile` clip) outside its frontmatter and `### Links`: its body stays verbatim
  (`<zkfy-root>/docs/ADR/0004-clip-mode-verbatim-notes.md`);
- rename, move or merge the note (the `vault-reorg` skill), or rebuild it from its source (`zk-note`).

`broken_by_edit` lists links the user's own edit already breaks: step 6 repoints them with the rest.

`landing.problems` lists what would stop the landing: the vault is off its base branch, that branch holds
commits origin lacks, other changes are staged, `<N>` is outside the in-place paths, or agent-flow cannot
land. Show them and stop before any write; the user fixes them first.

### 5. Snapshot

Run `NU snapshot "<N>"`. It keeps the note as it is now, the user's hand edit and markers included, so a
Stop can put it back byte for byte. Nothing is written to `<V>` before it.

Done when it returns a `ref`.

### 6. Edit in place (case A; case B goes on at step 7)

The main session edits `<V>/<N>` with the file-edit tool; a subagent never writes in `<V>`.

- **Instruction:** carry out each marker on the block below it, then delete the marker line. Carry out the
  instruction and the picked fixes. Keep the user's own edits.
- **Profile:** keep it, unless the instruction converts it. A conversion follows the target profile's
  skeleton in `<zkfy-root>/agents/obsidian-formatter-agent.md` (step 4a atom, 4b thesis).
- **Scope:** touch only what the instruction asks for. Every other section stays byte-identical.
- **Frontmatter:** keep every key in its order, plus the filename, `Src` and `Link`. Strip nothing and
  backfill nothing. A planned conversion sets `Mode`, and a picked case-C `field` fix adds its key.
- **Headings:** 2–4 words; the vault's authoring rules apply.

**Check the edit.** Run `NU edit-check "<N>"`, adding `--adds <key>` for each frontmatter key a picked fix
adds. It records the note as the agent left it. If its `problems` holds anything other than a `profile`
change the instruction asked for, fix `<V>/<N>` and rerun it.

**Fix the links.** Run `NU links "<N>"`. Its `broken` entries come from the ratchet's own issues; a `new`
one would make the commit refused.
1. Decide each `new` heading's fate: renamed → its new heading; removed → the nearest heading that stays,
   or `""` for the note itself.
2. Run `NU repoint "<N>" --rename "<OLD>" "<NEW>"`, repeating `--rename`. It keeps every file it writes in
   the snapshot.
3. A link it lists as `left` (the note's own link to a removed heading) gets another heading by an edit of
   `<N>`; then run `edit-check` again.
4. Rerun `NU links`.

A `block` or `frontmatter` entry stops the run: those are not repointed here.

Done when `edit-check`'s `problems` is clear and `NU links` lists no `new` entry.

### 7. Review gate

The user reads `<V>/<N>` in Obsidian. Show, in one gate:

- **Summary:** what changed, section by section (`edit-check`'s sections that are not `same`), and its
  `budget.warnings`.
- **Diff:** `git -C "<V>" diff -- "<N>"`, the whole change against HEAD, the user's hand edit included.
- **Links:** `repoint`'s count and files.
- **Map line**, when the change alters the note's title, aliases or summary and a `plan` `inbound` entry is a
  map: the new text for that entry's `line`. Not applied before "approve".
- **Other files:** `NU commits "<N>"`'s `files`; nothing else is committed. When its `over_limit` is true,
  the commit is over the small-commits limit: say so, and that approving allows it.
- **Structural lint:** the entries whose `path` is `<N>` in `KNOW --vault "<V>" lint`. Mark as **new** each
  one missing from `KNOW --vault "<V>" lint --snapshot head`; the ratchet hook refuses a commit with a new
  issue.
- **Landing:** "commit and push to `<base>`", with no branch and no pull request; `<base>` is
  `NU plan "<N>"`'s `landing.base`.
- **Commit message**, per the `small-commits` rules:

  ```text
  docs(<folder scope>): <what the update achieves>

  Why: <the update's reason, in the user's terms>
  Scope: <N>
  Verified: structural lint, <k> issues on <N>, none new; ratchet hook and catalog check at commit
  Large-commit: <the reason, only when over_limit>
  Co-Authored-By: <the CLI's own co-author line, if it adds one>
  ```

  - The folder scope is the note's top folder without its number prefix (`111.cs` → `cs`).
  - The trailers, with any co-author line, form the message's last paragraph: the small-commits check
    reads only that one.

The options: Approve (Recommended), plus Approve with the map line when one is proposed, and Stop.

- **Approve:** step 8.
- **A revision** (free text): edit `<V>/<N>` again as step 6 says, rerun `edit-check` and the links, and show
  this gate again.
- **Stop:** `NU restore "<N>"` puts back every file the run wrote and drops the snapshot.
  - Exit 2 with a `difference`: the user typed in the note after the agent's last edit. Show it and ask:
    keep it (end the run; the snapshot stays for a later run), or put the snapshot back anyway
    (`restore --force`).

### 8. Land

"Approve" runs this whole step with no further questions.

1. With the map line approved: `NU map-line "<N>" --map "<map>" --line <line> --text "<new text>"`.
2. Write the message to a file outside the vault (the scratchpad, or `mktemp`).
3. Run `NU land "<N>" --message-file <file>`, adding `--allow-large "<reason>"` when the gate showed
   `over_limit`.
   - **It refuses before committing** when a marker is left, when the note changed after the agent's last
     edit, or for any of `landing.problems` (step 4). For a change after the agent's edit, show the
     `difference` at the review gate again.
   - **Otherwise, in order:**
     1. It brings `<base>` level with origin. It stops here, with nothing written, when origin changed `<N>`
        too.
     2. It commits the note and the run's other files. The vault's ratchet hook checks them and adds its
        catalogs.
     3. It verifies the catalogs in the commit and pushes it to `<base>`.
     4. It drops the snapshot.
   - **Exit 2 with `commits` in the result:** those commits exist and were not pushed. Report them and the
     error; never undo them. Once the cause is fixed, the same command goes on from there. When the error
     is `rebase: …`, origin gained a note meanwhile and both changed the catalogs: running it again does not
     help. Say so, and that `<base>` has to be rebased and the catalogs rebuilt by hand; do not try it
     yourself.

### 9. Report

- The note and its profile, and the case.
- The links repointed and the map line.
- The commit(s) on `<base>`, and whether the vault is level with origin (`level`).

## Runs from note-refresh

The `note-refresh` skill hands a run over after its refresh gate
(`<zkfy-root>/docs/ADR/0006-refresh-after-a-hand-edit.md`; ADR-0008 amends its landing). It is a case A
run on a hand-edited note. It enters at step 5, and the steps above hold with these differences:

- **Step 6:**
  - Apply the ticked refreshes to `<N>`, and repoint with the fates the refresh gate approved.
  - For each ticked backlink: first run `NU track "<N>" <path> …`, then append the backlink line to that
    note's `### Links` with the file-edit tool.
  - A ticked map line is applied at step 8.1.
- **Step 7:** the other files are `repoint`'s, the ticked backlinks' files and the ticked map.
- **Step 8:** with ticked backlinks, also write `docs(links): link <n> notes to <note stem>` to a second
  file, and pass `--backlinks <paths> --backlinks-message-file <file>`. The backlinks land as a second
  commit.
