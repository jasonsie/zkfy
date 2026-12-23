# Tool: links

Connects a note to the vault: finds the notes it relates to, sets its own `### Links` lines, and proposes
the lines other notes would gain. The calling skill names `<V>` (the vault), `<N>` (the note's
vault-relative path) and `KNOW` (`knowledge.py` with that vault).

Not part of this tool: repointing links to a heading that was renamed or removed. An update does that on
every run, since a commit with a broken link is refused.

## Related notes

Read `<V>/<N>`. Search the vault for its concept, its aliases and its key terms with `KNOW search`, and read
the sections that matter. Keep a note only when one sentence can say how the two relate. Leave out maps.

When the metadata tool runs too, take its `related_notes` instead of searching again.

## In the note itself

Only the `### Links` section changes, in the form its lines already have:

- **Add** a line for each related note it does not link yet, with the relation in words.
- **Drop** a line whose note no longer relates to the text. Never drop a line the user typed since the last
  commit.

A clip note may gain and lose lines here too; its body stays verbatim.

## In other notes

These are **proposals**: never written by this tool. The review gate shows them as tick boxes, and the
landing writes the ticked ones.

- **Backlinks.** Delegate to `cross-pollinator-agent` with the brief below. Each proposal is one other note
  and the exact line it appends to that note's `### Links`:

  ```json
  {"path": "111.cs/CS-Harness.md", "kind": "backlink", "heading": "### Links", "text": "- [[<note stem>]] — why it relates"}
  ```

- **Map line.** A new note: the map it belongs in, and the line to add after an existing one. An existing
  note: only when its title, an alias or its summary changed what a map line shows. The new line keeps the
  links the old one had:

  ```json
  {"path": "000.Index/CS Map.md", "kind": "map", "after": "- [[CS-Harness]]", "text": "- [[<note stem>]]"}
  {"path": "000.Index/CS Map.md", "kind": "map", "replace": "- [[<note stem>]] old words", "text": "- [[<note stem>]] new words"}
  ```

  Never create a map.

## Brief for cross-pollinator-agent

In a CLI without subagents, read the file the brief names and do its work in the session.

```
Prompt: "You are delegated to act as the cross-pollinator-agent agent.

Read the agent instructions at: <zkfy-root>/tools/links/backlinks.md

Then cross-pollinate this note (<new | existing, just updated>):
New note path: <V>/<N>
Vault root: <V>
Candidates: <the related notes' paths, maps left out, at most 10>
Dry run: true

Propose backlinks only: no contradiction warnings. Skip a candidate that already links to the note.

Return each proposed edit: the candidate's path and the exact line it would append to its ### Links."
```
