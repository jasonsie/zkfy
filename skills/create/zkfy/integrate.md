# Integrate

Takes the distilled artifact and the discover facts, and writes one Zettelkasten note into an Obsidian vault. You do not analyze or synthesize content: you format and integrate it.

You branch the skeleton on `note_mode`, which the distill step (`distill.md` beside this file) emits (ADR-0002 D1, D8). `Mode: atom` notes get the Concept-First skeleton from ADR-0001 D5. `Mode: thesis` notes get the synthesis-dossier skeleton from ADR-0002 D4. You write `Mode:` into the frontmatter so the `lint` skill and later tooling can read it.

---

## Input

Inputs are mode-discriminated. The caller must always supply `note_mode` and the matching payload; the shared fields apply to both.

**Shared inputs (always required):**

- `note_mode`: `"atom" | "thesis"` (REQUIRED, from the distill step)
- `type`: `"literature" | "permanent"` (REQUIRED, from the caller: `literature` for a source, `permanent` for an answered question)
- `url`, `title`, `author`, `published`: the source facts from the caller. Each is present only when the source states it. Never guess one
- `mental_model`: rendered diagram block from the diagram step (image embed, ASCII diagram, Mermaid block, or Structural Bullets) — for `### Map`
- `domain`: the domain's folder as it is named on disk (e.g., `333.ai`)
- `folder`: sub-folder inside the domain, from the discover step; empty when none
- `concept`: the core concept name (atom mode) or the macro thesis name (thesis mode), used for filename generation
- `related_notes`: list of related notes with rationale (for Links section); may be empty. For `permanent`, every note the answer cites is in it
- `source_file`: path to the source file in `raw/`
- `categories`: classified categories list from analysis (e.g., `[Web, JavaScript]`)
- `aliases`: search terms from analysis (e.g., `[Closure, 閉包, function scope]`)
- `tags`: cross-cutting tags from analysis (e.g., `[interview-prep, beginner]`)
- `today_date`: current date `YYYY-MM-DD`
- `vault_root`: root directory of the Obsidian vault
- `obsidian_prompt`: optional — `<vault_root>/docs/workflows/vault-authoring.md` when the vault has it, then `~/.claude/prompts/obsidian-note.prompt.md` when it exists; this file's skeletons apply without them

**Atom-mode payload (when `note_mode = "atom"`):**

- `one_line_definition`: from distill — ≤ 50 chars (for `### Definition`)
- `why_it_matters`: from distill — list of bullets OR `null` (omit section if null)
- `boundary`: from distill — list of "this is NOT X" bullets OR `null` (omit section if null)
- `code_example`: from distill — fenced code block content OR `null` (omit section if null)

**Thesis-mode payload (when `note_mode = "thesis"`):**

- `executive_summary`: from distill — 2–3 paragraphs of prose followed by a trailing `> **核心論點：…**` blockquote line; already includes the blockquote (do not synthesize one)
- `themes`: from distill — list of `{heading, body, overflow_backlink}` objects, at least 1 entry
- `appendix`: from distill — Markdown content for `### 附錄` OR `null` (omit section if null)

## Output

- New note at `<vault_root>/<domain>/<folder>/<filename>.md` (no `<folder>` segment when it is empty) using the mode-appropriate skeleton (atom: Definition / Map / optional Why It Matters / optional Boundary / optional Code / Links; thesis: Abstract / Map / ≥ 1 `### <Theme>` / optional 附錄 / Links). Frontmatter includes the `Mode:` field.
- No edits to neighbor notes, MOCs, or any other existing file.
- Returns: note path, filename, mode, suggested MOC entries (MOC path + line) for the user to approve.

---

## Procedure

### 1. Read Formatting Rules (when present)

```
Read: <vault_root>/docs/workflows/vault-authoring.md    (if the vault has it)
Read: ~/.claude/prompts/obsidian-note.prompt.md         (if it exists)
```

Neither file is required: this file's skeletons are the rules. When one exists, its conventions (naming, metadata, placement) take precedence over the defaults below; say in the report which files were read.

Your role is mechanical: take the distilled artifact and assemble the mode-appropriate skeleton (atom: Concept-First per ADR-0001 D5; thesis: synthesis-dossier per ADR-0002 D4). Do not rewrite or expand the distilled output — it has already been char-budgeted per its mode (atom ≤ 500 total; thesis per-chapter 200–1500 soft).

### 2. Generate Filename

`Domain-Concept-Name-In-Train-Case.md`
- Domain prefix from folder (e.g., `Web-`, `CS-`, `AI-`); inside a sub-folder, the prefix the notes already in that folder use
- Train-Case: capitalize each word, hyphens between
- ASCII letters and digits only
- No numeric serials

Example: `Web-React-Server-Components.md`.

### 3. Build Frontmatter

```yaml
---
Date: <today>
Type: <type>                   # from the caller: literature | permanent
Mode: <note_mode>              # REQUIRED — atom | thesis, from distill output
Categories: <categories from analysis>
Aliases: <aliases from analysis>
tags: <tags from analysis>     # facets, as the discover step returned them
Src: '<url, or a citation made from the title, author and published that the caller gave, or the source_file path>'
---
```

These keys and no others: never `Before`, `Next` or `Sub-Categories`. Only a video also gets `Link`, its URL.

### 4. Assemble & Write Note

Branch the skeleton assembly on `note_mode`. Both branches end with `### Links`, which uses the same logic regardless of mode.

#### 4a. Atom mode (note_mode = atom) — ADR-0001 D5 Concept-First skeleton

Emit sections in this exact order; required-core always present, optionals only when non-null:

```
Frontmatter
### Definition
### Map
### Why It Matters    ← only if why_it_matters not null
### Boundary          ← only if boundary not null
### Code              ← only if code_example not null
### Links
```

Section-by-section:

1. **Frontmatter** — from Step 3 (includes `Mode: atom`).
2. **`### Definition`** — one line: the value of `one_line_definition` as-is. Do not expand.
3. **`### Map`** — paste the `mental_model` block as-is (it's already an image embed, ASCII diagram, Mermaid block, or Structural Bullets).
4. **`### Why It Matters`** — only if `why_it_matters` is non-null. Render its bullets as-is.
5. **`### Boundary`** — only if `boundary` is non-null. Render its bullets as-is.
6. **`### Code`** — only if `code_example` is non-null. Paste the code block as-is.
7. **`### Links`** — see 4c below.

#### 4b. Thesis mode (note_mode = thesis) — ADR-0002 D4 synthesis-dossier skeleton

Emit sections in this exact order; required sections always present, `### 附錄` only when `appendix` is non-null:

```
Frontmatter
### Abstract
### Map
### <theme[0].heading>
### <theme[1].heading>
...
### <theme[N-1].heading>
### 附錄              ← only if appendix not null
### Links
```

Section-by-section:

1. **Frontmatter** — from Step 3 (includes `Mode: thesis`).
2. **`### Abstract`** — write `executive_summary` verbatim. It already contains the trailing `> **核心論點：…**` blockquote line; do not add or duplicate it.
3. **`### Map`** — paste the `mental_model` block as-is.
4. **For each `theme` in `themes`** (in order): write `### <theme.heading>` (prefix the heading string with `### `) followed by `theme.body` as-is. If `theme.overflow_backlink` is non-null, ensure the back-link sentence (e.g., `完整討論見 [[<overflow_backlink>]]`) appears at the end of the chapter — distill should have included it inside `theme.body` already; if `theme.body` does not end with the sentence and `overflow_backlink` is non-null, append `\n\n完整討論見 [[<theme.overflow_backlink>]]` before writing.
5. **`### 附錄`** — only if `appendix` is non-null. Paste the `appendix` Markdown as-is.
6. **`### Links`** — see 4c below.

#### 4c. `### Links` (both modes)

Format `related_notes` with rationale:

```markdown
- Related to [[Note]] because <explanation>
- Contrasts with [[Note]] because <explanation>
- Leads to [[Note]] as consequence of <explanation>
```

For thesis mode, links pointing at yet-unpromoted spinoffs (the `overflow_backlink` targets) may appear as dangling wikilinks; the `lint` skill's Check 12 reports them as LOW findings only.

#### Write

Write the complete note to `<vault_root>/<domain>/<folder>/<filename>.md`.

### 5. Suggest MOC Entries

Do **not** edit or create any MOC, and do not edit neighbor notes. Return proposals only:

1. Find relevant MOCs in `000.Index/` (read-only); a vault that lists its maps in `maps` of `<vault_root>/docs/knowledge/scope.json` uses those
2. For each, propose the line to add and where (MOC path + line)
3. If none matches, say so — never propose creating a new MOC

Example: for `000.Index/Web-Development.md`, suggest `- [[Web-React-Server-Components]]`. Nothing is applied.

Return: note path, filename, mode, suggested MOC entries (MOC path + line).

---

## Error Handling

| Issue | Action |
|-------|--------|
| Prompt not found | Proceed with this file's skeleton; say so in the report (`⚠ no formatting override found; using the skeleton here`) |
| Missing or invalid `note_mode` | Abort — caller must supply `note_mode` as `"atom"` or `"thesis"`. Heuristic detection from payload shape is unreliable; the distill step is the single source of truth. (`✗ ABORT: note_mode missing or not one of 'atom' / 'thesis'`) |
| Missing or invalid `type` | Abort — caller must supply `type` as `"literature"` or `"permanent"` (`✗ ABORT: type missing or not one of 'literature' / 'permanent'`) |
| Missing domain or concept | Abort — caller must provide these (`✗ ABORT: Missing required input: domain or concept`) |
| (atom mode) Missing required-core field (`one_line_definition` or `mental_model`) | Abort — atom skeleton cannot be assembled (`✗ ABORT: Missing atom required-core field from distill output`) |
| (thesis mode) Missing required-core field (`executive_summary`, `mental_model`, or empty `themes`) | Abort — thesis skeleton cannot be assembled (`✗ ABORT: Missing thesis required-core field from distill output`) |
| No matching MOC | Return no MOC suggestion; never create a MOC (`⚠ No matching MOC; no suggestion returned`) |
| Write failure | Abort — cannot save note (`✗ ABORT: Cannot write note file`) |

---

See `docs/ADR/0001-concept-first-pipeline.md` (ADR-0001) and `docs/ADR/0002-hybrid-atom-thesis-mode.md` (ADR-0002) for design rationale.
