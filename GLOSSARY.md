# zkfy

The vocabulary of the zkfy plugin: ingesting sources into Zettelkasten notes and maintaining the
Obsidian vault those notes live in.

## Language

### Vault

**Vault**:
An Obsidian folder of Markdown notes with a `docs/knowledge/scope.json` policy at its root.
_Avoid_: knowledge base, wiki, repo

**Eligible note**:
A note inside one of the roots that the vault's scope policy lists; the only notes the tools read, index, lint or reorganize.
_Avoid_: tracked note, indexed note

**Map**:
A curated note in the vault's maps folder that lists other notes in a reading order; optional navigation, never a coverage gate.
_Avoid_: MOC, index, hub

**Catalog**:
The generated routing files under `.claude/` that `build` writes from the eligible notes; rebuilt, never hand-edited.
_Avoid_: index (when the generated files are meant), cache

### Reorganization

**Pass**:
One run of the reorganization skill over one scope, ending in one reviewed change set.
_Avoid_: migration, sweep, batch

**Cluster**:
A set of eligible notes judged to cover one concept or topic area, and so a candidate for a mapping.
_Avoid_: group, duplicate set

**Mapping**:
The reviewed table of operations a pass applies: survivors, absorbed notes, moves, renames and the link rewrites they imply.
_Avoid_: plan (when the table is meant), merge list

**Survivor**:
The clustered note whose file receives the weave; by default the one with the most inbound links, renamed only when its name would mislead.
_Avoid_: target, canonical note, primary

**Absorbed note**:
A clustered note other than the survivor; its units are woven into the survivor, its name becomes an alias, its file is deleted and every inbound link is redirected.
_Avoid_: merged note, source note, duplicate

**Weave**:
The merge style: one approved outline for the concept, every unique passage of every clustered note placed under it once, repeated passages kept in their best version only.
_Avoid_: append mode, concatenation, re-synthesis, rewrite

**Unit**:
The smallest piece of a note the preservation check tracks: one paragraph, list, table or code block.
_Avoid_: line, chunk, section

**Preservation check**:
The gate before an absorbed note is deleted: every unit of it has a ledger row (kept, reworded, duplicate of, dropped), every kept row matches the woven text, and the user has approved the rows that are not kept.
_Avoid_: diff check, line check, content audit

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
The file in `raw/` that a clip-to-zk run starts from: a web clip, a video transcript, or a copy of a file or text.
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
The one eligible note a note-update run lands a change to.
_Avoid_: the file, the page

**Plan gate**:
The approval before anything is written for an instruction: the target note, its profile, the change section by section, budget warnings, the inbound links it affects and any proposed map line.
_Avoid_: preview, proposal

**Diff gate**:
The approval after the change sits in its own worktree: the note's diff, the repointed links and any map line, other files touched, the structural lint, the commit split and the commit messages; "approve" there runs the git flow to the end.
_Avoid_: review step, confirmation

**Repoint**:
To change only the heading anchor of an inbound link whose heading the update renamed or removed, so the link still reaches the target note; no link is added or sent to another note.
_Avoid_: redirect (a reorg's absorbed-note links), rewrite, retarget

**Carry**:
To copy the user's uncommitted edit of the target note from the primary checkout into the run's worktree, byte for byte, leaving the primary copy as it is.
_Avoid_: move, sync, apply

**Land check**:
The last step after the merge: the primary checkout is fast-forwarded only when its copy of the target note is clean, byte-identical to what merged, or byte-identical to a version the merge brought, which a later commit in it superseded (that copy is then brought to the merged version); a copy edited again is refused with the difference and left alone.
_Avoid_: pull, cleanup, sync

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
_Avoid_: snapshot (a note-update run's), manifest, state file

**Proposal**:
A backlink or map line a run would add to an existing note, kept in the run record as text and written only during the landing, when the user ticked it.
_Avoid_: suggestion, pending edit

**Review gate**:
The one approval of a run, asked while the new note sits uncommitted in the vault: approve lands it, free text revises it, discard removes it.
_Avoid_: diff gate, PR review, confirmation

**Landing**:
What one approve runs for a run: one commit on the base branch, pushed to origin as a new branch, a pull request merged at once, the base branch fast-forwarded, the run record dropped.
_Avoid_: ship, merge, publish

**Refresh**:
To re-run the pipeline steps that come after the prose (metadata, the Mental Model diagram, `### Links`, backlinks, a map line) on a target note the user edited by hand, keeping the user's prose as typed.
_Avoid_: re-run, regenerate, resync, rebuild

**Refresh gate**:
The one approval of a refresh's proposals, each ticked on its own; it stands in for the plan gate, and nothing is written before it.
_Avoid_: proposal dialog, review

**Backlink**:
A link to the target note added to another note, approved at the refresh gate and landed in its own commit.
_Avoid_: cross-link, cross-pollination (for the link itself), inbound link (which may already exist)
