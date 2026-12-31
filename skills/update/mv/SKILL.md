---
name: mv
description: "Update one vault note and land it on main with one stop: carries out the `<r:…>` lines you typed into the note or an instruction you give, renames or moves the note and rewrites every link to it, runs the tools you name (links, lint, diagram, metadata, or all to refresh the note), or lands your own Obsidian edit as it stands. Edited in place so Obsidian shows the result, then one review gate with the lines it would add to other notes as tick boxes, one commit and a push."
disable-model-invocation: true
argument-hint: "[note: path, filename or alias] [new name or folder] [links | lint | diagram | metadata | all] [instruction] [--vault <root>]"
---

# mv: change a note

One run lands one **target note**'s update on the vault's base branch. The agent edits the note **in
place** in the primary checkout, so the user reads the final version in Obsidian. The run stops once, at the
**review gate**; then comes one commit, pushed. Design: `<zkfy-root>/docs/ADR/0008-in-place-note-updates.md`
and `<zkfy-root>/docs/ADR/0012-one-stop-updates-with-named-tools.md`.

What the user can ask for, alone or together:

- **An instruction:** the note's `<r:…>` **marker lines**, each about the block right below it, or words in
  the arguments.
- **Tools, by name.** Each is defined once, in its own file. `all` (or "refresh") names the four.

  | Tool | What it does | File |
  |---|---|---|
  | `links` | finds related notes; sets the note's `### Links`; proposes lines for other notes | `<zkfy-root>/tools/links/links.md` |
  | `lint` | fixes the note's structural defects | `<zkfy-root>/tools/lint/lint.md` |
  | `diagram` | redraws the diagram | `<zkfy-root>/tools/diagram/diagram.md` |
  | `metadata` | sets tags, aliases and categories | `<zkfy-root>/tools/metadata/metadata.md` |

- **A new name or folder:** "rename to …", "move to …". Every link to the note follows it, in the notes of the vault's scope;
  a link in a file outside that scope is not seen, and stays.
- **Nothing more than their own edit:** the user changed the note by hand, and the run lands it as typed.

Two checks run every time, named or not: links to a heading the update renamed or removed are repointed, and
no new lint issue may land. No other note changes, except by such a repoint, by the links a rename rewrites, or by a line the user
ticked at the gate.

`<zkfy-root>` is this plugin's root: three levels above the folder this file was loaded from. Resolve every
`<zkfy-root>/…` path to an absolute path before you run it or hand it to a subagent.

- `NU` = `python3 -B <zkfy-root>/skills/update/mv/mv.py --vault "<V>"`. It prints one JSON object.
  Exit 0 is done, 1 is an error, 2 is a refusal, 3 is resolve's several matches; `error` says why.
- `KNOW` = `python3 -B <zkfy-root>/scripts/knowledge.py --vault "<V>"`.

The edits happen in the primary checkout `<V>`.
- **In-place paths.** The person sets them once with `/worktree-flow --in-place "<globs>"` (agent-flow's
  worktree-guard). If the guard refuses an edit with "name this work", they are not set: stop and say so.
- **No worktree.** Never make one for this run.
- **Git through `NU` only.** The session runs no git command that changes `<V>`. `NU` commits and pushes
  through `agent-flow land` (`<zkfy-root>/docs/ADR/0010-landing-through-agent-flow.md`).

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
  - Exit 2: stop, listing any `suggestions`. A note the user deleted is the `rm` skill's.
- **No note named:** `NU edited` lists the notes with uncommitted edits, those with markers first.
  - One entry: that is `<N>`, with no question.
  - `unfinished` names notes whose rename stopped halfway, by their old path: finish that first, as `<N>`.
  - Several: ask which, as a pick list naming each one's `markers`.
  - None: ask which note to update, and resolve the answer.

Done when `<N>` is one eligible note path.

### 3. State

Run `NU state "<N>"`, adding `--instruction-given` when the user gave an instruction or named a tool. Go on
at `next_step`:

| `next_step` | Go to |
|---|---|
| `ask` | nothing was asked of a clean note: ask now (below), then step 4 |
| `snapshot` | step 4 |
| `edit` | step 6: a run is under way, and markers, an instruction or its `tools` are left |
| `review` | step 7: a run is under way and its edit is done |
| `land` | step 8: the user approved, and the landing stopped after its commit |

A run under way is found from its snapshot ref, never from stored state. It keeps its `tools` and
`proposals`, so a later session goes on with them.

**Ask** what should change: in a dialog, `multiSelect` with the four tools, `lint` naming the number of
pickable `defects`; the free-text answer is an instruction. No answer stops the run.

### 4. Check before writing

Run `NU plan "<N>"`. Read `<V>/<N>`, and `<V>/docs/workflows/vault-authoring.md` when the vault has it.
Stop, with the reason and before any write, when:

- the change would touch a clip note (`profile` clip) outside its frontmatter and `### Links`: its body
  stays verbatim (`<zkfy-root>/docs/ADR/0004-clip-mode-verbatim-notes.md`);
- the change would merge the note into another, or rebuild it from its source. No skill merges: `mv` the
  text into one note, then the `rm` skill takes the other;
- `landing.problems` is not empty: the vault is off its base branch, that branch holds commits origin lacks,
  other changes are staged, `<N>` is outside the in-place paths, or agent-flow cannot land. The user fixes
  these first.

`broken_by_edit` lists links the user's own edit already breaks: step 6 repoints them with the rest.

### 5. Snapshot

Run `NU snapshot "<N>"`, adding `--tools <name>,<name>` for the tools the user named. It keeps the note as it
is now, the user's hand edit and markers included, so that Stop can put it back byte for byte. Nothing is
written to `<V>` before it.

Done when it returns a `ref`.

### 6. Edit in place

The main session edits `<V>/<N>` with the file-edit tool; a subagent never writes in `<V>`. There is no
question in this step: the gate shows everything.

1. **Instruction.** Carry out each marker on the block below it, then delete the marker line. Carry out the
   words in the arguments.
2. **Tools.** Run each named tool as its file says, on the note as step 1 left it: metadata first, then
   links, diagram and lint. Independent ones run side by side. A `canvas` or `picture` asset goes into the
   vault by `NU picture "<N>" --file <picture_file>`: put the `embed` it returns under the diagram heading,
   since a taken name gets a number and `.canvas` gets its computed height. A second one
   takes the place of the first, and `--clear` takes it out. A tool the profile does not allow is skipped
   and named at the gate.
3. **Limits**, for both:
   - Keep the user's own edits. Touch only what the instruction or a tool calls for; every other section
     stays byte-identical.
   - Keep the profile, unless the instruction converts it. A conversion follows the target profile's
     skeleton in `<zkfy-root>/skills/create/zkfy/integrate.md` (step 4a atom, 4b thesis) and sets `Mode`.
   - Keep every frontmatter key in its order, plus `Src` and `Link`. The filename changes only by item 6. Only the lint tool adds a
     missing key.
   - Headings: 2–4 words; the vault's authoring rules apply.
4. **Repoint broken links.** Run `NU links "<N>"`. For each `new` entry:
   - Decide the heading's fate: renamed → its new heading; removed → the nearest heading that stays, or `""`
     for the note itself.
   - Run `NU repoint "<N>" --rename "<OLD>" "<NEW>"`, repeating `--rename`. It keeps every file it writes in
     the snapshot.
   - A link it lists as `left` (the note's own link to a removed heading) gets another heading by an edit of
     `<N>`.
   - A `block` or `frontmatter` entry stops the run: those are not repointed here.
   - Rerun `NU links`.
5. **Lines for other notes.** When the links tool proposed any, write them to a JSON file outside the vault
   and run `NU propose "<N>" --file <json>`. Nothing is written to those notes. A refusal names the proposal
   and what is wrong with it. Each one stored comes back with an `anchor`: `ready`, `present` (the line is
   there already), or why its place was not found. Fix those and propose again: the list is replaced whole.
6. **Rename or move**, when asked for: run `NU rename "<N>" --to <path>`; a bare filename keeps the folder.
   The name follows `Domain-Concept-Name-In-Train-Case.md`; when the user gave none, propose one. Nothing
   moves now: the landing does it. A refusal says why (the name is taken, the folder is not there, a
   relative link would break, or `links` would lead to another note): settle it with the user. A link that two
   notes answer to is written with its path first, in its own run. `--clear` takes the rename back. A `map` and a
   change of letter case only are refused.
7. **Check the edit, last.** Run `NU edit-check "<N>"`, adding `--adds <key>` for each key the lint tool
   added, and `--tools <name>,<name>` for tools the user named after the snapshot. Run it even when the agent
   changed nothing: it records the note as the agent left it, and from then on a later session goes straight
   to the gate. If its `problems` holds anything other than a `profile` change the instruction asked for, fix
   `<V>/<N>` and rerun it.

Done when `NU links` lists no `new` entry and `edit-check`, run after the last write, has no such problem.

### 7. Review gate

The user reads `<V>/<N>` in Obsidian. Run `NU review "<N>"` and show, in one gate:

- **Summary:** what changed, section by section, and any `budget.warnings`.
- **Two differences**, leaving out an empty one: **your edit** (`typed`), what the user had typed before the
  run, and **this run** (`changes`). `changed_since_agent` not empty: the user typed during the run, and it
  lands too. Show it as a third.
- **Tools:** what each one did, or why it was skipped. For the diagram, its `kind` and `why`: the user may ask
  for the other kind. Then one line naming those that did not run, which
  the user can still ask for here.
- **Repointed links:** the files in `files`, with the number of links in each. The whole file lands, so show
  a file's `typed` difference when it has one: the user's own uncommitted edit there.
- **Rename:** `rename.from` and `rename.to`, then each of `rename.links`: the file, the line now and the
  line after. Every one is rewritten on approve; there is no ticking.
  Show `rename.left` too: lines that keep the old name (a label, code, a link in a form the run cannot
  read), and after a move the note's own lines with a relative path.
  When one is a link that would break, fix it before the approve. `<N>` stays where it is until then.
- **Lines for other notes:** each of `proposals`, numbered by `id`: the file, and the line it adds (`lands_as`,
  when the note is renamed) or, for
  a map, the line it replaces and the new one. One whose `anchor` is not `ready` is shown as not applicable.
- **Rule breaks:** each of `edit_problems`, the ones the last `edit-check` found. They do not stop the
  landing, so the user decides: a profile change they asked for is fine, anything else needs a fix first.
- **Lint:** the note's remaining issues, in a line each. A `new` one has to be fixed first.
- **Size:** `lines` against `limit`. When `over_limit` is true, say that the commit is over the
  small-commits limit and that approving allows it.
- **Landing:** "one commit, pushed to `<base>`". When `problems` is not empty, list them: the landing will
  stop until each is fixed.
- **Commit message**, in the form of `<zkfy-root>/git/message.md`:
  - Outcome: what the update achieves
  - `Why:` the update's reason, in the user's terms
  - `Scope:` `<N>, <k> links repointed, <m> lines in other notes`; a rename names the old and new path
  - `Verified:` `structural lint, no new issue`

Ask:

- **With a question dialog** (AskUserQuestion): Approve (Recommended), Approve without the other notes'
  lines (when there are any), Stop. With proposals, a second `multiSelect` question lists them to tick. The
  free-text answer is a revision.
- **Without one:** print the gate and wait. "approve" passes with every ready line; "approve 1,3" with
  those; "stop" stops; anything else is a revision.

Then:

- **A revision:** run `NU state "<N>"` first, before any edit: it records what the user typed since the
  agent's last edit, which cannot be told apart later. Then do step 6 again for what the user said, a tool
  they named included, and show this gate again.
- **Stop:** `NU restore "<N>"` puts back every file the run wrote and drops the snapshot. The user's own
  edit is back as they typed it.
  - Exit 2 with a `difference`: the user typed in one of those files during the run. Show it and ask: keep
    it (end the run; the snapshot stays for a later run), or put the snapshot back anyway
    (`restore --force`).
- **Exit 2, "holds this run's work, but not as the run made it":** another commit took the run's changes in.
  Show the user that commit. On their word, `restore --keep` ends the run and changes no file.

### 8. Land

"Approve" runs this whole step with no further questions. Write the message to a file outside the vault, then:

```bash
NU land "<N>" --approved <fingerprint> --message-file <file> --edits <all | none | 1,3> [--allow-large "<reason>"]
```

`<fingerprint>` is the one of the `review` the user approved. `--allow-large` when the gate showed
`over_limit`. It brings `<base>` level with origin, checks the fingerprint, writes the ticked
lines, renames the note, commits everything as one commit with the catalogs the vault's hook rebuilds, checks those, pushes,
and drops the snapshot.

Refusals:

- **Before the commit** (`commits` absent): nothing was committed, and the ticked lines are out again.
  - "not what was approved any more": a file changed after the gate. Show the `difference`, then step 7
    again. Never land with a newer fingerprint the user has not seen.
  - A proposal's place is gone, or its file has the user's own uncommitted edits: leave it out, or ask.
  - Origin changed `<N>` too, or one of the reasons `problems` lists: name it, and land again once it is
    fixed.
  - `typed_in`: files somebody changed while the landing ran. They stay as they are now, with the landing's
    lines; the rest was put back. Show them. For a rename the new file may be one: move its new text into
    `<N>`, then ask before deleting it.
- **After it** (`commits` in the result): that commit exists and was not pushed. Report it and the error;
  never undo it. Once the cause is fixed, the same command goes on from there. When the error is
  `rebase: …`, origin gained a note meanwhile and both changed the catalogs: running it again does not help.
  Say so, and that `<base>` has to be rebased and the catalogs rebuilt by hand; do not try it yourself.

### 9. Report

- The note and its profile; the tools that ran, and what each changed.
- The links repointed and the lines written to other notes.
- Anything a tool left to the user: a defect it could not fix, a domain that does not match the folder.
- The commit on `<base>`, and whether the vault is level with origin (`level`).
