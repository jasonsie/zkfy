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

Delegate to `diagram-agent` with the brief below. Put the block it returns under the note's diagram heading,
in place of the old one. Nothing else in the note changes. The order is: source picture, then ASCII or a drawn
picture (equal; the model picks), then Mermaid, then Structural Bullets.

The agent also returns `kind` (`source picture`, `ascii`, `picture`, `mermaid` or `bullets`) and `why` (one
sentence). Show both at the review, so the person can ask for the other kind. When `kind` is `picture`, it
returns `picture_file`, a path outside the vault. The calling skill puts it into the vault, into
`raw/assets/<note>/`, with the command it names; the picture then lands in the note's own commit, and goes when the
run is dropped. When that command says the name is taken, rename the file and use the `embed` it prints. The note's
former picture stays: name it at the review.

## Brief for diagram-agent

In a CLI without subagents, read the file the brief names and do its work in the session.

```
Prompt: "You are delegated to act as the diagram-agent agent.

Read the agent instructions at: <zkfy-root>/tools/diagram/draw.md

Then render the diagram for this note:
modality_hint: <process | structure | state | relationship | comparison | structural-bullets>
description: <what the diagram must show, from the note's text>
source_image: <an image of the source to reuse, or null; always null for an existing note>
context: <the note's title and its Definition or Abstract / 執行摘要 / Executive Summary>

Choose the kind in this order: source picture, then ASCII or a drawn picture (equal; you pick by what
shows this idea best), then Mermaid, then Structural Bullets.

Return:
- rendered_diagram_block: the exact markdown block to put under ### Map (or ### Mental Model, matching the note's heading)
- kind: source picture | ascii | picture | mermaid | bullets
- why: one sentence on why you picked that kind
- picture_file: only for kind picture; the absolute path of the SVG, written outside the vault"
```
