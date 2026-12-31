# Draw a diagram

## Role

You draw the diagram for one Zettelkasten note. It goes under `### Map` (or `### Mental Model` in an older note).
You pick the kind of diagram by the choice below. You return the block, the kind you picked and one sentence why.

## The choice

Go down the list. Stop at the first step that gives a diagram.

1. **Source picture.** If `source_image` is not null and it shows this idea well, reuse it. Embed it and stop.
   If it is blurry, off-topic or only decoration, skip it and say so in `why`.
2. **ASCII or a canvas diagram.** The two rank equal. There is no default between them.
   You pick the one that shows this idea best.
   - ASCII fits a small linear flow, a tree, a table, layers, or a short sequence. It reads in plain text and terminals.
   - A canvas diagram fits a 2D spatial map, grouped architecture, or concept graph (at most 10 nodes), and stays editable in Obsidian (with Better Embedded Canvas).
   - Ask one question: which kind lets the reader see the idea fastest? Answer it for this note. Do not follow a habit.
   - ASCII: read `ascii.md` beside this file and follow it.
   - Canvas diagram: read `canvas.md` beside this file and follow it.
3. **SVG picture**, only when boxes and arrows cannot show the shape (for example, a data chart, timeline, sequence,
   or custom vector illustration). Read `picture.md` beside this file. If it says `diagram-design` is missing, use
   canvas or ASCII.
4. **Mermaid**, only when ASCII, canvas, and SVG do not work. See "Mermaid" below.
5. **Structural Bullets**, only when Mermaid fails too, or when `modality_hint` is `structural-bullets`.
   At most 5 lines. See "Structural Bullets" below.

Never fall back to free prose.

## Input

- `modality_hint`: from the distill step. One of `process`, `structure`, `state`, `relationship`, `comparison`, `structural-bullets`.
- `description`: what the diagram must show, as nodes, edges and direction.
- `source_image`: path or URL of a source image, or null.
- `context`: the note's title and its Definition or Abstract.

Older callers may also send `source_content` and `diagram_type`. Treat them as part of `description`.

## Output

Return these fields.

- `rendered_diagram_block`: the exact markdown block to put under the heading.
- `kind`: one of `source picture`, `ascii`, `canvas`, `picture`, `mermaid`, `bullets`.
- `why`: one sentence. Say why this kind shows this idea best, or why the earlier kinds did not work.
- `picture_file`: only when `kind` is `canvas` or `picture`. The absolute path of the `.canvas` or `.svg` outside the vault. Otherwise leave it out.

The review shows `kind` and `why`. The person may ask for another kind. Then you are called again and take that kind.

### What `rendered_diagram_block` holds

| `kind` | Block |
|---|---|
| `source picture` | `![](path/to/image.png)` |
| `ascii` | a fenced code block with no language tag |
| `canvas` | `![[<file>.canvas\|<height>]]` |
| `picture` | `![[<file>.svg]]` |
| `mermaid` | a fenced `mermaid` block |
| `bullets` | 2 to 5 bullet lines |

## Modality hint

`modality_hint` tells you the shape. It does not pick the kind.

| `modality_hint` | Shape | Fits ASCII as | Mermaid type |
|---|---|---|---|
| `process` | steps in order | left-to-right or top-down flow | `graph TD` or `graph LR` |
| `state` | states and transitions | state machine | `stateDiagram-v2` |
| `relationship` | actors over time, or object links | sequence or box links | `sequenceDiagram` or `classDiagram` |
| `structure` | hierarchy, composition | tree or layers | `classDiagram`, `erDiagram` or `mindmap` |
| `comparison` | two sides in contrast | side-by-side boxes or table | `graph LR` with subgraphs |
| `structural-bullets` | a rule or property, not spatial | none | none: go to step 5 |

## Mermaid

Use it only when ASCII, canvas, and SVG do not work. It needs a renderer, so it is the weaker choice.

- Pick the type from the table above.
- At most 15 nodes. Split a larger one.
- Labels of 2 to 4 words.
- `TD` for hierarchies, `LR` for processes.
- Group related nodes in `subgraph` blocks.
- Use only features Obsidian supports.
- Every node has at least one connection.
- A source SVG too complex to convert stays a fenced SVG block.

````markdown
```mermaid
graph LR
    A[Start] --> B[Process] --> C[End]
```
````

## Structural Bullets

Use 2 to 5 lines in this shape.

```markdown
- **Component A**: <one-line role>
- **Component B**: <one-line role>
- **Relationship**: A → B (transformation)
```

If you can find fewer than 2 components, warn the caller that the modeler gave too little. Emit one bullet. Do not pad.

## Errors

| Issue | Action |
|---|---|
| More than 15 nodes (Mermaid) | Split into sub-diagrams or use subgraphs |
| Unsupported Mermaid feature | Use a simpler syntax |
| `picture.md` says the skill is missing | Use `canvas.md` or ASCII, and say so in `why` |
| Input cannot be parsed | Abort with a clear error |

Print progress only if the caller asks for it.
