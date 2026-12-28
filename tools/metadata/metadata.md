# Tool: metadata

Sets the note's `tags`, `Aliases` and `Categories` to what its text calls for. The calling skill names `<V>`
(the vault) and `<N>` (the note's vault-relative path).

## In the note itself

Delegate to `zettelkasten-agent` with the brief below, and compare the values it returns with the note's.

- Add the values the text calls for, and drop those it no longer does.
- Change only these three keys, and only those the note already has. No key is added or removed. `Date`,
  `Src`, `Link`, `Mode` and every other key stay as they are.
- When its `domain` is not the note's top folder, say so in the report. Name a move in the report; the `mv` skill moves the note when asked.

Its `related_notes` feed the links tool, when that runs too.

## Brief for zettelkasten-agent

This brief is for a note that exists. A new note gets its metadata from the pipeline's Discover step, which
runs the whole agent.

In a CLI without subagents, read the file the brief names and do its work in the session. When the user has
uncommitted edits in the note, write its HEAD copy to a file outside the vault first.

```
Prompt: "You are delegated to act as the zettelkasten-agent agent.

Read the agent instructions at: <zkfy-root>/tools/metadata/discover.md

This is an existing note, not an ingest. Run only step 3 (Classify Metadata) and step 4 (Discover
Relationships), on the note's text as it is now. Pick no concept, folder or filename, and write nothing.
Note: <V>/<N>
The note before the user's edit: <file holding the HEAD copy, or none>
Vault root: <V>

Return:
- categories, aliases, tags: the values the text calls for, from the controlled vocabularies
- domain: the domain the text belongs to
- related_notes: [[Note]] — rationale pairs, maps left out"
```
