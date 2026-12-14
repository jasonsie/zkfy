---
name: note-refresh
description: "Refresh one vault note you edited by hand and have not committed: your prose kept as typed, then proposals for what the edit left stale (tags, aliases, categories, the Map / Mental Model diagram, ### Links, backlinks from other notes, a map line, repoints of heading links the edit broke), ticked at one refresh gate, applied in place and landed through note-update's review gate, commit and push."
disable-model-invocation: true
argument-hint: "[note: path, filename or alias] [--vault <root>]"
---

# Note refresh

One run **refreshes** one **target note**: a note the user edited by hand in the vault's primary
checkout and has not committed. The user's prose stays as typed. The run proposes what the edit left
stale, the user ticks proposals at one **refresh gate**, and the ticked proposals are applied in place.
The hand edit and the refresh land through the `note-update` skill from its snapshot step, as one commit,
plus a second for ticked backlinks, pushed to the base branch. The rules this run changes in `note-update`
are in `<zkfy-root>/docs/ADR/0006-refresh-after-a-hand-edit.md`; ADR-0008 replaces its landing.

The refresh reads the edited note and the vault's other notes. It never reads the note's source in
`raw/`, picks no mode and checks no budget.

`<zkfy-root>` is this plugin's root: two levels above the folder this file was loaded from. Resolve every
`<zkfy-root>/…` path to an absolute path before you run it or hand it to a subagent. In a CLI without
subagents (Pi), read the agent file yourself and do its work in this session.

- `NU` = `python3 -B <zkfy-root>/scripts/note_update.py --vault "<V>"`: one JSON object per call;
  exit 0 done, 1 error, 2 refusal, 3 several matches.
- `NOTE-UPDATE` = `<zkfy-root>/skills/note-update/SKILL.md`. Read it before step 1: its **Gate** and
  **Stop** rules hold in every step here, and its steps 5–9 land this run.

## Steps

### 1. Vault

As `NOTE-UPDATE` step 1. Done when `<V>/docs/knowledge/scope.json` exists.

### 2. Target

`NU edited` lists the notes the primary checkout holds modified in place, maps left out, those with
`<r:` markers first. A note with markers is the `note-update` skill's: say so when the user picks one.

- No entry: stop. Say that no note has an uncommitted edit, and that a committed change lands with the
  `note-update` skill.
- A note in the arguments: `NU resolve "<note>"`, picking among several matches as `NOTE-UPDATE`
  step 2 does. The result must be an `edited` entry; otherwise stop: a refresh follows a hand edit
  that is not committed yet.
- No note in the arguments: one entry is `<N>`. With several, ask which one: in a dialog, one option
  per entry with its changed `sections`, naming any beyond four in the question; without one, a
  numbered list.

Keep `<N>`'s entry as `<E>`: its `profile`, `sections` and `broken_by_edit`.

### 3. State

`NU state "<N>" --instruction-given`: a refresh is case A on a dirty note.

| `next_step` | Go to |
|---|---|
| `snapshot` | step 4 |
| `edit`, `review` | a run is under way: `NOTE-UPDATE` step 6 or 7, in its "Runs from note-refresh" form; the refresh gate is not asked again |
| `stop` | stop with `reason` |
| anything else | stop, naming the `next_step`: a hand-edited note never reaches it |

### 4. Proposals

Read `<V>/<N>`, its copy at HEAD (`git -C "<V>" show HEAD:<N>`), and
`<V>/docs/workflows/vault-authoring.md` when the vault has it. Then build each group. atom and thesis
notes take every group; clip and legacy notes take every group but the diagram.

- **Metadata.** Run `zettelkasten-agent` with the metadata brief below. Compare the values it returns
  with the note's `tags`, `Aliases` and `Categories`: each value to add or to drop is one proposal.
  Only keys the note already has get proposals; no key is added or removed, and `Date`, `Src`,
  `Link`, `Mode` and every other key stay as they are. When its `domain` differs from the note's top
  folder, keep one report line for step 7; a move is the `vault-reorg` skill's.
- **Diagram** (atom, thesis). Skipped when `<E>.sections` lists `Map` or `Mental Model` (the user's own diagram
  wins) or the note has neither `### Map` nor `### Mental Model`. Otherwise judge whether the diagram still shows the
  concept as the edited text explains it. When it no longer does, run `diagram-agent` with the diagram
  brief below; the proposal is the old block and the new one, and the user keeps one.
- **Links.** From the metadata brief's `related_notes`: lines to add to the note's `### Links`, in the
  form its lines already have, and lines whose note no longer relates to the edited text, to drop. A
  line the hand edit added (in `<V>/<N>`'s `### Links`, not in HEAD's) is never proposed for removal.
- **Backlinks.** Run `cross-pollinator-agent` with the backlink brief below. Each proposal is one other
  note and the exact line it appends to that note's `### Links`.
- **Map line.** `NU plan "<N>"`. For an `inbound` entry that is a map, when the edit or a proposed alias
  changes what that line shows, propose its new text (its `text` now). The new line keeps the links the
  old one had.
- **Repoints.** For each `<E>.broken_by_edit` link, the fate of the heading it targets: renamed → the
  new heading in `<V>/<N>`; removed → the nearest heading that stays, or `""` for the note itself. A
  block (`#^…`) or frontmatter link stops the run, as in `NOTE-UPDATE` step 7. Repoints are not
  optional: the first commit passes the ratchet only with every broken link repointed.

Done when every group holds its proposals or is named as skipped, with the reason. No proposal and no
repoint at all: report "nothing to refresh" and point to the `note-update` skill, run on `<N>` with no
instruction, which lands the edit alone. Nothing is written.

### 5. Refresh gate

Ask, before anything is written, in this order: repoints, metadata, diagram, links, backlinks, map
line. A dialog holds four questions, so ask in as few dialogs as the groups need.

- **Repoints:** each broken link and its fate. Options: Repoint as shown (Recommended), and Stop; a
  free-text answer names another heading. They are not tick boxes: step 4 says why.
- **Diagram:** old and new block. Options: Keep the old one, and Use the new one.
- **Every other group:** `multiSelect`, one option per proposal, naming any beyond four in the question
  so the free-text answer can pick them.

Without a dialog, print one numbered list per group and wait for the numbers to apply, or "stop".

Stop at the repoints, or nothing ticked in any group but the repoints → end the run; nothing is
written. With repoints alone, point to the `note-update` skill, whose case B lands the edit
and repoints its links. Otherwise the ticked proposals and the repoint fates are the **plan** from here
on.

### 6. Land through note-update

Run `NOTE-UPDATE` steps 5 to 9 on `<N>` with this plan, as its section "Runs from note-refresh"
says: snapshot, edit in place, review gate, land. The refresh gate stands in for its step 4.

In its step 6, the edit sets the ticked values in their keys, puts the chosen diagram block under
the note's diagram heading (`### Map` or `### Mental Model`), and adds or drops the ticked `### Links` lines; every other section stays
byte-identical. Done when its `edit-check` passes and marks changed only that diagram heading (`Map` or `Mental Model`) and `Links`,
as ticked, with the frontmatter `changed` only when a metadata value was ticked.

### 7. Report

`<N>` and its profile; each group with what was applied, or why it was skipped; the domain line from
step 4; the commits, where they were pushed and how they reached the base branch.

## Briefs

**Metadata** (`zettelkasten-agent`). Write `<N>`'s HEAD copy to a file outside the vault first.

```
Prompt: "You are delegated to act as the zettelkasten-agent agent.

Read the agent instructions at: <zkfy-root>/agents/zettelkasten-agent.md

This is a refresh of an existing note that the user just edited by hand, not an ingest. Run only
step 3 (Classify Metadata) and step 4 (Discover Relationships), on the note's edited text. Pick no
concept, folder or filename, and write nothing.
Note: <V>/<N>
The note before the edit: <file holding the HEAD copy>
Vault root: <V>

Return:
- categories, aliases, tags: the values the edited text calls for, from the controlled vocabularies
- domain: the domain the edited text belongs to
- related_notes: [[Note]] — rationale pairs, maps left out"
```

**Diagram** (`diagram-agent`). The refresh reads no source image.

```
Prompt: "You are delegated to act as the diagram-agent agent.

Read the agent instructions at: <zkfy-root>/agents/diagram-agent.md

Then render the diagram for this note, which the user just edited by hand:
modality_hint: <process | structure | state | relationship | comparison | structural-bullets>
description: <what the diagram must show, from the edited text>
source_image: null
context: <the note's title and its Definition or Abstract / 執行摘要 / Executive Summary, as edited>

Honor the CLAUDE.md priority chain: Image > ASCII > Mermaid > Structural Bullets.

Return:
- rendered_diagram_block: the exact markdown block to put under ### Map (or ### Mental Model, matching the note's heading)"
```

**Backlinks** (`cross-pollinator-agent`).

```
Prompt: "You are delegated to act as the cross-pollinator-agent agent.

Read the agent instructions at: <zkfy-root>/agents/cross-pollinator-agent.md

Then cross-pollinate this note, which the user just edited by hand:
New note path: <V>/<N>
Vault root: <V>
Candidates: <related_notes' paths, maps left out, at most 10>
Dry run: true

Propose backlinks only: no contradiction warnings. Skip a candidate that already links to the note.

Return each proposed edit: the candidate's path and the exact line it would append to its ### Links."
```
