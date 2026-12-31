# Draw a canvas diagram

`draw.md` sends you here when a spatial **canvas diagram** (JSON Canvas 1.0 `.canvas`) shows the idea better than
ASCII. You get the same input as `draw.md` and deliver one `.canvas` file outside the vault.

Embedded canvases target **Better Embedded Canvas** (`better-embedded-canvas`), which renders card text and pan/zoom
inline inside Obsidian notes.

## Build

1. Write a compact graph spec JSON in a temporary folder outside the vault:

   ```json
   {
     "direction": "LR",
     "groups": [{"id": "srv", "label": "Server", "color": "5"}],
     "nodes": [
       {"id": "a", "text": "**Title**\nShort line.", "group": "srv", "color": "4"},
       {"id": "b", "text": "**Next**\nShort line.", "color": "2"}
     ],
     "edges": [{"from": "a", "to": "b", "label": "calls"}]
   }
   ```

2. Run the stdlib builder from this repo to compute overlap-free coordinates, card heights, and the embed height:

   ```bash
   python3 -B <zkfy-root>/tools/diagram/canvas.py --in /<folder>/<spec>.json --out /<folder>/<name>.canvas
   ```

   It prints `{"file": "...", "height": 380, "nodes": ..., "edges": ...}`.

## Rules

- **Name:** `<note>-map.canvas`, with `<note>` the note's filename without `.md` (such as
  `Web-Server-Components-map.canvas`). A name already taken in the vault gets a number when placed.
- **Small:** at most 10 `text` nodes; optional `group` boxes; 1–3 short lines per card (`**Bold title**\n1–2 lines`)
  so cards read cleanly without scrolling.
- **Node types (v1):** `text` and `group` only. Never emit `file` nodes, `link` nodes, or nested `.canvas` embeds.
- **Colors:** presets `"1"` (red) through `"6"` (purple) only, so cards adapt to light and dark themes automatically.
- **Embed height:** use `![[<name>.canvas|<height>]]` with the single integer `height` (`320`–`520`) printed by
  `canvas.py`. Never emit `|<width>x<height>` (Better Embedded Canvas reads the first number as height).
- **Never write into the vault.** The calling skill copies the file into `raw/assets/<note>/` with `picture.py`
  (or `NU picture`) and uses the `embed` it prints.

## Return

- `rendered_diagram_block`: `![[<name>.canvas|<height>]]`
- `kind`: `canvas`
- `why`: one sentence on why a canvas diagram shows this idea best
- `picture_file`: the absolute path of the `.canvas` file outside the vault
