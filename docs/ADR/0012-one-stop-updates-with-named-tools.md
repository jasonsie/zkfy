# ADR-0012 — One-stop updates with named tools

Status: accepted (2026-12-22). Replaces ADR-0006 (`note-refresh` is gone) and, in ADR-0008, the second
commit for backlinks and the early pick of fixes. The rest of ADR-0008 stands.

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
   gate, a further tool included. Stop puts every file back, as before.
5. **The gate tells two edits apart:** what the user had typed, and what the run changed.
6. **Lines for other notes are tick boxes,** as for a new note: backlinks and a map line, kept as text in the
   snapshot. The landing writes the ticked ones after it is level with origin, and takes them out again when
   the commit is refused. `scripts/proposals.py` does this for both commands.
7. **One commit** holds the note, the repointed links and the ticked lines.
8. **Two checks are not tools,** because no landing works without them: a link to a heading that changed is
   repointed, and a new lint issue stops the landing.
9. **Only a checked note lands.** `land` refuses a note that changed after the last `edit-check`, or that had
   none.

## Consequences

- A run asks before the gate only when it cannot know what to do: several notes match, or nothing was asked.
- A named tool writes to the note before the user sees its result. The snapshot makes that safe.
- A bare update of a hand-edited note still lands the edit alone. The gate names the tools that did not run.
- The skills that make a new note still carry their own briefs. They move to `tools/` with the two create
  doors.
- `note_update.py` lost `track`, `map-line` and `commits`, and gained `propose` and `review`.

## Considered options

- **Always run all four tools.** Rejected: a typo fix would wait for three agents and could change the tags.
- **A command per tool.** Rejected by the user: tools work inside the verbs only.
- **Keep a gate before the tools' changes are applied.** Rejected by the user: one stop, like a new note.
- **Backlinks as a commit of their own.** Rejected: a revert should take back the whole update.
