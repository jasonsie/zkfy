# ADR-0012 — One-stop updates with named tools

Status: accepted (2026-12-22). Replaces ADR-0006 (`note-refresh` is gone) and, in ADR-0008, the second
commit for backlinks and the early pick of fixes. The rest of ADR-0008 stands.

Added 2026-12-28: `mv`, as `note-update` is now called, also renames a note or moves it to another folder. The
gate lists every link line that changes, now and after; the approve covers all of them, with no tick boxes,
since a line left out would be a broken link. The landing writes the note and those lines in one commit.

## Context

Two commands changed an existing note. `note-update` carried out an instruction; `note-refresh` brought tags,
diagram and links up to date after a hand edit, then handed over to `note-update`. That gave a refresh two
gates and two commits, for one note. A refresh also worked only on a note with an uncommitted edit, so a note
that was already committed could not get a new diagram at all.

The same steps exist for a new note: links, lint, diagram and metadata. Each skill described them in its own
words.

## Decision

1. **One command.** `note-update` does both. `note-refresh` is removed; its work is `note-update <note> all`.
2. **Four named tools:** links, lint, diagram, metadata. The user names the ones to run, on any note, edited
   or not. There is no command per tool.
3. **Each tool is defined once,** in `tools/<name>.md`: which notes it is for, what it changes, and the brief
   for its agent. A skill points there and adds only its own order and limits.
4. **One stop.** The agent applies everything to the note in place, then asks once. Revisions happen at that
   gate, a further tool included. Stop puts every file back, as before, and asks first when the user typed in
   one of them during the run. The snapshot records that typing before each revision, since afterwards it
   cannot be told from the agent's edits.
5. **The gate tells two edits apart,** in the note and in every other file the run changed: what the user had
   typed, and what the run did.
6. **Lines for other notes are tick boxes,** as for a new note: backlinks and a map line, kept as text in the
   snapshot. Each must link the note, and its links must resolve. The landing writes the ticked ones after it
   is level with origin, and takes them out again when the commit is refused. An update's snapshot keeps those files
   too, so a killed landing is undone by the next command. `scripts/proposals.py` serves both commands.
7. **One commit** holds the note, the repointed links and the ticked lines.
8. **Two checks are not tools,** because no landing works without them: a link to a heading that changed is
   repointed, and a new lint issue stops the landing.
9. **Only what was approved lands.** `review` gives a fingerprint of every file of the run and the proposals.
   `land` takes the approved one, brings the branch level with origin, and then refuses when anything
   changed since, as `note-delete` does. It also
   refuses a note that never had an `edit-check`.

## Consequences

- A run asks before the gate only when it cannot know what to do: several notes match, or nothing was asked.
- A named tool writes to the note before the user sees its result. The snapshot makes that safe.
- A bare update of a hand-edited note still lands the edit alone. The gate names the tools that did not run.
- The skills that make a new note still carry their own briefs. They move to `tools/` with the two create
  doors.
- A new note's landing that is killed between writing a ticked line and its commit still leaves that line in
  the other note. The doors give it the same record.
- `note_update.py` lost `track`, `map-line` and `commits`, and gained `propose` and `review`.

## Considered options

- **Always run all four tools.** Rejected: a typo fix would wait for three agents and could change the tags.
- **A command per tool.** Rejected by the user: tools work inside the verbs only.
- **Keep a gate before the tools' changes are applied.** Rejected by the user: one stop, like a new note.
- **Backlinks as a commit of their own.** Rejected: a revert should take back the whole update.
