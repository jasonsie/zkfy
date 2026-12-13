# ADR-0007 — Capture-stage edits

Status: accepted (2026-12-13). Amends ADR-0004 "What a clip note may and may not contain". Needs web-clipper 2.3 (`--widgets`).

## Decision

A capture may differ from its source by **capture-stage edits** only. A capture-stage edit is a change that:

- a tool makes to the capture, before the clip note is previewed;
- gives the same output for the same input, on the same tool version;
- the clip note names in its `Source-Edits` frontmatter key.

The first one: `web-clipper --widgets` replaces each **scripted block** (raw HTML that holds a `<script>`, such as an interactive widget in a README) with its **snapshot**, the static HTML the block shows after its script has run once.

Why: Obsidian never runs a script in a note; it strips `<script>`. A scripted block kept byte for byte shows an empty frame, so the note loses what the page shows. The 19 agent-engineer course notes (2026-11-18) worked around this with a description a model wrote for each widget. No tool can repeat or check that edit, and it shows less than the page does.

## Rules

- The edit is made in the capture. The clip note's body still equals the capture byte for byte, apart from image-embed targets, so `clip_note.py`'s body check is unchanged.
- `clip_note.py format --source-edit "<label>"` records the edit. `Source-Edits` is a list and the last frontmatter key. Labels the capture already carries come first; a repeated label is written once.
- A label says how many and what they became: `2 widgets → static snapshot`.
- All or nothing. When one scripted block fails (its script throws, or it reaches for the network), the capture is left unchanged and the run stops.
- An edit no tool makes is not made. A change by hand or by a model is not a capture-stage edit.

## Considered options

- **Keep the scripted block as it is.** Rejected: Obsidian shows nothing of it.
- **A description written by a model.** Rejected for new notes: it cannot be repeated or checked. The 19 course notes keep theirs below the snapshot, because it also describes what the widget shows after a click.
- **A picture (PNG) of the widget.** Rejected: its text cannot be searched or selected, and it adds an attachment per widget.
- **An iframe.** Rejected: Obsidian strips `srcdoc`, so the widget would need a file or a host of its own.
- **Rendering inside zkfy.** Rejected: web-clipper owns the capture's files (ADR-0004, Ownership) and already needs a headless browser.
- **Let the body check accept a difference between capture and note.** Rejected: with the edit in the capture, the check stays exact.

## Consequences

- A snapshot shows the first state only. What the widget shows after a click is not in the note (`TODO.md`, a snapshot per state).
- A snapshot's bytes depend on the Chromium version that rendered it. A re-check renders again on the same machine and compares.
- A snapshot is 5 to 30 KB of HTML in the note; a drawn canvas is inside it as a base64 picture.
- The course notes also record link edits made by hand (`lesson links → wikilinks`, `site link → full URL`). They stay as recorded; no tool makes them yet (`TODO.md`).
- Scripted blocks are found in Markdown captures only. A widget on a clipped web page never reaches the capture (`TODO.md`).
