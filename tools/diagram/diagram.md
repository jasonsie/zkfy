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
in place of the old one. Nothing else in the note changes. The order is Image > ASCII > Mermaid > Structural
Bullets.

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

Honor the CLAUDE.md priority chain: Image > ASCII > Mermaid > Structural Bullets.

Return:
- rendered_diagram_block: the exact markdown block to put under ### Map (or ### Mental Model, matching the note's heading)"
```
