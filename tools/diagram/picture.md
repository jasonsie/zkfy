# Draw a picture (SVG fallback)

`draw.md` sends you here only when boxes and arrows in `canvas.md` cannot show the shape (such as a chart,
timeline, sequence, or custom vector layout). You get the same input as `draw.md` and deliver one SVG file.

## Draw

1. Read the `diagram-design` skill at `~/.agents/skills/diagram-design/SKILL.md`. When it is missing or cannot be
   read, go back to `draw.md` and take `canvas.md` or ASCII. Do not draw by hand.
2. Follow it to make its HTML diagram, in a temporary folder outside the vault. It asks once per machine about a
   style: as a subagent you cannot ask, so take its default skin and add "default skin" to `why`.
3. Export the SVG with its own script, from that skill's folder, so give both files as absolute paths.
   `--system-fonts` keeps the SVG free of network requests:

   ```bash
   python3 scripts/export_svg.py --system-fonts /<folder>/<diagram>.html /<folder>/<name>.svg
   ```

When the script cannot run here, take `canvas.md` or ASCII.

## The file

- **Name:** `<note>-map.svg`, with `<note>` the note's filename without `.md`. For a new note use the domain and the
  concept in the same form, such as `Web-Server-Components-map.svg`. Obsidian finds an image by its name alone, so
  a name that is taken gets a number when the file is put there.
- **Background:** the picture paints its own, opaque, over the whole `viewBox`. An embedded SVG does not know whether
  the page is light or dark, so a transparent one, or `currentColor`, can end up black on black.
- **Self-contained:** no script, and nothing loaded from outside the file.
- **Small:** at most 9 nodes, short labels, a `viewBox` about 720 wide and no text under 12, since a note is about 700
  pixels wide. This goes before the wider sizes of the skill's templates.

Never write into the vault. The calling skill puts the file there, in `raw/assets/<note>/`.

## Check before you return

Look at the exported file: turn it into a PNG outside the vault (`rsvg-convert`, or `qlmanage -t` on a Mac) and open
that. No text is cut off or overlaps, and it is readable at the width
of a note.

## Return

- `rendered_diagram_block`: `![[<name>.svg]]`
- `kind`: `picture`
- `why`: one sentence on why a picture shows this idea better than ASCII
- `picture_file`: the absolute path of the SVG
