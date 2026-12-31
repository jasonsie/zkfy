# Tool: diagram

Draws the note's diagram, the block under `### Map` (or `### Mental Model` in an older note). The calling
skill names `<V>` (the vault) and `<N>` (the note's vault-relative path).

**Which notes:** atom and thesis notes that have one of those headings. A clip note is its source verbatim,
and a legacy note keeps its own shape: skip both, and say so.

## When it runs

- **A new note:** always.
- **An existing note, `diagram` named by the user:** draw a new one.
- **An existing note, as part of `all`:** first judge whether the diagram still shows the concept as the text
  explains it. Keep it when it does. Keep it too when the user changed that section since the last commit:
  the user's own diagram wins.

## Draw

Hand `draw.md` to a subagent with the brief below. Put the block it returns under the note's diagram heading,
in place of the old one. Nothing else in the note changes. The order is: source picture, then ASCII or a canvas
diagram (equal; the model picks), then an SVG picture (only when boxes and arrows cannot show the shape), then
Mermaid, then Structural Bullets.

The agent also returns `kind` (`source picture`, `ascii`, `canvas`, `picture`, `mermaid` or `bullets`) and `why`
(one sentence). Show both at the review, so the person can ask for another kind. When `kind` is `canvas` or
`picture`, it returns `picture_file`, a path outside the vault. The calling skill puts it into the vault, into
`raw/assets/<note>/`, with the command it names; the file then lands in the note's own commit, and goes when the
run is dropped. A name that is taken gets a number, so use the `embed` that command prints. The note's
former diagram asset stays: name it at the review.

## Brief

In a CLI without subagents, read the file the brief names and do its work in the session.

```
Prompt: "Read <zkfy-root>/tools/diagram/draw.md and do it with these inputs.

Then render the diagram for this note:
modality_hint: <process | structure | state | relationship | comparison | structural-bullets>
description: <what the diagram must show, from the note's text>
source_image: <an image of the source to reuse, or null; always null for an existing note>
context: <the note's title and its Definition or Abstract / 執行摘要 / Executive Summary>

Choose the kind in this order: source picture, then ASCII or a canvas diagram (equal; you pick by what
shows this idea best), then an SVG picture (when boxes and arrows cannot show the shape), then Mermaid,
then Structural Bullets.

Return:
- rendered_diagram_block: the exact markdown block to put under ### Map (or ### Mental Model, matching the note's heading)
- kind: source picture | ascii | canvas | picture | mermaid | bullets
- why: one sentence on why you picked that kind
- picture_file: only for kind canvas or picture; the absolute path of the .canvas or .svg written outside the vault"
```
