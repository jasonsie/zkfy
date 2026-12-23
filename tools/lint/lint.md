# Tool: lint

Fixes the note's own structural defects: a missing frontmatter field, a missing required heading, a broken
link. The calling skill names `<V>` (the vault), `<N>` (the note's vault-relative path) and `KNOW`
(`knowledge.py` with that vault).

Not part of this tool: the check that a run adds no new issue. Every run does that before it lands, because
the vault's commit hook refuses one. Meaning (a contradiction, an outdated claim, a note that is too long) is the
`lint` skill's.

## Find

The entries whose `path` is `<N>` in `KNOW lint`, each with its `rule`, `detail` and `fix`. An update has them
from `mv.py state` as `defects`, with `pickable` saying whether the run may fix it.

## Fix, in the note itself

- Fix every pickable defect, each as its `fix` says, and nothing around it.
- **A missing field:** add the key with a value the note supports, in the place the vault's authoring rules
  give it. Pass each added key to `edit-check` as `--adds <key>`.
- **A missing heading:** add it with text from the note. Never invent content to fill it; when the note has
  none, name the defect in the report and leave it.
- **A missing diagram heading:** add it and draw the diagram with `<zkfy-root>/tools/diagram/diagram.md`.
- **A broken link:** point it at the note it meant when one note clearly is it; otherwise keep the words and
  drop the brackets.
- **A bad filename:** the run renames the note with `mv.py rename`, to a name the user agrees to. Propose
  the one the defect suggests.
