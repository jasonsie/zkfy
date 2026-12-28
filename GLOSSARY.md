# zkfy

The vocabulary of the zkfy plugin: ingesting sources into Zettelkasten notes and maintaining the
Obsidian vault those notes live in.

## Language

### Vault

**Vault**:
An Obsidian folder of Markdown notes with a `docs/knowledge/scope.json` policy at its root.
_Avoid_: knowledge base, wiki, repo

**Eligible note**:
A note inside one of the roots that the vault's scope policy lists; the only notes the tools read, index or lint.
_Avoid_: tracked note, indexed note

**Map**:
A curated note in the vault's maps folder that lists other notes in a reading order; optional navigation, never a coverage gate.
_Avoid_: MOC, index, hub

**Catalog**:
The generated routing files under `.claude/` that `build` writes from the eligible notes; rebuilt, never hand-edited.
_Avoid_: index (when the generated files are meant), cache

### Plugin

**Binding**:
The machine-local file `~/.config/zkfy/knowledge.json` (python, vault) that `vault-knowledge bind` writes and the `vault-knowledge` command reads; never inferred from the current folder.
_Avoid_: config, launcher config, settings

**Gap**:
A feature a CLI cannot load as shipped, named in the README's support table until a release fills it with that CLI's own feature.
_Avoid_: limitation, unsupported

### Clipping

**Clip note**:
A literature note whose body is a source exactly as captured, marked `Mode: clip`, with zkfy frontmatter and an appended `### Links` section.
_Avoid_: raw note, preserved note, web clip (for the vault note)

**Capture**:
The file in `raw/` that a run of the `clip` or `zkfy` skill starts from: a web clip, a video transcript, a Notion page, a copy of a file or text, or an answer from the vault.
_Avoid_: source file, raw copy

**Adopt**:
To turn a capture into a clip note at its vault destination: the note moves, its images are renamed after it, and the capture is released only after the note checks out.
_Avoid_: import, move, promote

**Scripted block**:
A run of raw HTML in a capture that holds a script, such as an interactive widget in a README.
_Avoid_: widget (for the block), embed

**Snapshot**:
The static HTML a scripted block shows after its script has run once, with the script removed.
_Avoid_: screenshot, picture, render

**Capture-stage edit**:
A change a tool makes to a capture before the clip note is written: repeatable, and named in the note's `Source-Edits`.
_Avoid_: cleanup, fix-up, normalization

### Note update

**Target note**:
The one eligible note an update (the `mv` skill) lands a change to.
_Avoid_: the file, the page

**Tool**:
One of the four things a run can do to a note besides its text: links, lint, diagram, metadata. The user names the ones an update runs.
_Avoid_: step, pass, command

**Repoint**:
To change only the heading anchor of an inbound link whose heading the update renamed or removed, so the link still reaches the target note; no link is added or sent to another note.
_Avoid_: redirect, rewrite, retarget

### Note delete

**Outcome**:
What a delete does to one line that links the deleted note: the line is dropped, keeps its words without the link, is repointed at another note, or is replaced by a line the user gave.
_Avoid_: fate, action, resolution

### New note

**Run**:
One new note being made, from its first file written into the vault until it is landed or discarded.
_Avoid_: job, session, task

**Run record**:
The git ref `refs/note-land/<slug>` that lists the files a run created and keeps each as the agent last wrote it; it marks what a landing commits and what a discard may delete.
_Avoid_: snapshot (an update's), manifest, state file

**Proposal**:
A backlink or map line a run would add to another note, kept as text in the run record or the snapshot and written only during the landing, when the user ticked it.
_Avoid_: suggestion, pending edit

**Review gate**:
The one approval of a run or an update, asked while the note sits uncommitted in the vault, or of a delete, asked before anything changes: approve lands it, free text revises it, discard or stop undoes it.
_Avoid_: plan gate, diff gate, PR review, confirmation

**Landing**:
What one approve runs for a run: one commit on the base branch, pushed to origin as a new branch, a pull request merged at once, the base branch fast-forwarded, the run record dropped.
_Avoid_: ship, merge, publish

**Refresh**:
An update with all four tools, which keeps the user's prose as typed.
_Avoid_: re-run, regenerate, resync, rebuild

**Backlink**:
A line in another note that links the new or updated note, proposed by the links tool.
_Avoid_: cross-link, cross-pollination (for the link itself), inbound link (which may already exist)
