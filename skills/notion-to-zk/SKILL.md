---
name: notion-to-zk
description: "Create a Zettelkasten note from a Notion page via MCP integration"
argument-hint: "<notion-page-url>"
disable-model-invocation: true
---

# Notion to Zettelkasten

Transform any Notion page into a well-formed Zettelkasten literature note.

## Input

If `$ARGUMENTS` is provided, use it as the Notion page URL.

Otherwise, use `AskUserQuestion` to prompt for input:

```json
{
  "questions": [
    {
      "question": "Which Notion page do you want to import into your Zettelkasten?",
      "header": "Notion Page",
      "multiSelect": false,
      "options": [
        {
          "label": "Paste URL",
          "description": "Enter the full Notion page URL (e.g., https://www.notion.so/workspace/Page-Title-abc123). Users can select 'Other' to input their URL."
        }
      ]
    }
  ]
}
```

**Note**: The user will be able to select "Other" to paste their Notion URL.

After getting the URL, extract the page ID and fetch the page title using MCP tools, then display it for confirmation before proceeding with extraction.

## Prerequisites

Before executing, verify:

1. **MCP server**: the plugin's `notion` server is connected (`.mcp.json` in Claude Code and Codex, `mcp_config.json` in Antigravity). Pi loads no plugin MCP server yet, so this skill does not run there.
2. **Integration access**: your Notion workspace has granted the integration access to the target page or database

If prerequisites are not met, provide setup instructions and abort.

## Execution

You are an orchestrator running a specialized pipeline for Notion content. Read each agent file before delegating.

### Step 0: Initialize Task List

Create a task list to track pipeline progress: Where the CLI has no task-list tool, keep the list in your reply.

1. **Validate Notion page access**
   - Subject: "Validate Notion page"
   - Description: "Extract page ID and verify accessibility via MCP"
   - ActiveForm: "Validating Notion page"

2. **Extract Notion content**
   - Subject: "Extract Notion content"
   - Description: "Fetch page metadata and convert all blocks to Markdown"
   - ActiveForm: "Extracting Notion content"

3. **Integrate into Zettelkasten**
   - Subject: "Integrate into Zettelkasten"
   - Description: "Transform staging file into literature note with domain detection, frontmatter, links, and suggested MOC entries"
   - ActiveForm: "Integrating into Zettelkasten"

4. **Validate**
   - Subject: "Validate"
   - Description: "Run vault-knowledge lint; the new note must have no issue"
   - ActiveForm: "Validating"

5. **Review gate, then land or discard**
   - Subject: "Review gate, then land or discard"
   - Description: "Run the note-land skill: approve lands the note as one commit through a pull request, discard removes it"
   - ActiveForm: "Waiting at the review gate"

6. **Report completion**
   - Subject: "Report completion"
   - Description: "Output final location, domain, backlinks, suggested MOC entries, spinoff candidates, and lint result"
   - ActiveForm: "Reporting completion"

**Important**: Update each task's status as you progress.

### Step 1: Validate Notion Page

**Update task**: Mark "Validate Notion page" as `in_progress`

Extract page ID from URL (typically the last segment after the final `-`).

Use MCP tools to verify access:
- `mcp__notion__search` — find the page
- `mcp__notion__retrieve-a-data-source` — verify read access

**On failure (401/404)**: STOP workflow, provide troubleshooting:
- Check the `notion` MCP server's connection
- Verify integration connection to page/database
- Confirm read access permissions
- Suggest opening page in Notion to test

**Update task**: Mark "Validate Notion page" as `completed`

### Phase 0: Notion Content Extraction

**Update task**: Mark "Extract Notion content" as `in_progress`

**Read prompt**: `~/.claude/prompts/notion-crawler.prompt.toml` (if exists)

#### Extract Metadata

Use `mcp__notion__retrieve-a-data-source` to get:
- Page title
- Page URL (canonical)
- Database name (auto-detected from parent, or "None" if standalone page)
- Properties: tags, status, created/edited dates, custom fields

Store in memory for frontmatter generation.

#### Extract Content Blocks

Use `mcp__notion__retrieve-page-blocks`:
1. Fetch all top-level blocks
2. Recursively fetch children for nested structures
3. Preserve block order exactly

Convert each block type to Markdown:
- **Text blocks**: Preserve inline formatting, convert headings (`#`), quotes (`>`)
- **Lists**: Maintain indentation (2 spaces/level), convert to-dos (`- [ ]`), toggles (`<details>`)
- **Code blocks**: ` ```lang\ncode\n``` `
- **Tables**: Markdown table format with `|` delimiters
- **Media**: `![alt](url)` for images, `[filename](url)` for files
- **Equations**: Preserve LaTeX as `$$latex$$`
- **Callouts**: `> **Type:** content`
- **Unsupported**: `<!-- Unsupported: type -->`

#### Generate Frontmatter

Create staging frontmatter:
```yaml
---
notion_source: <original page URL>
notion_database: <database name from metadata, or "None">
notion_properties:
  tags: [...]
  status: ...
  created: ...
  last_edited: ...
---
```

#### Save Staging File

Assemble in this order — matching the standard source file format that `zk-note` expects:

```markdown
# Source: <page title>

**URL**: <notion page URL>
**Source**: <database name> (Notion)   ← or "Notion" if no database
**Date**: <last_edited date YYYY-MM-DD>

---

<all converted blocks in order>
```

Clean excessive whitespace (max 2 consecutive newlines).

**The run.** The note is written into the vault's primary checkout and left **uncommitted**, so the user reads it in Obsidian; it lands only after the user approves at the `note-land` skill's review gate (`<zkfy-root>/skills/note-land/SKILL.md`, ADR-0009). `NL` = `python3 -B <zkfy-root>/scripts/note_land.py --vault "<vault root>"`, with the vault root from `~/.config/zkfy/knowledge.json`. `<zkfy-root>` is this plugin's root: two levels above the folder this file was loaded from.

When the page has content, open the run before the file is saved: pick a kebab-case `<slug>` for the note (40 characters at most) and run `NL open <slug>`. A refusal that the name is pending means the note already waits for review: go to the `note-land` skill with that run. Any other refusal → stop and show its message; nothing is written yet.

**Save to**: `raw/src-notion-<title-kebab-case>.md`

**Error Handling**:
- **401 Unauthorized**: STOP. Reconnect the `notion` server, restart the CLI
- **404 Not Found**: STOP. Check URL and integration permissions
- **429 Rate Limit**: Wait 5s, retry once, then abort
- **Empty content**: SKIP Phase 2, notify user

**Update task**: Mark "Extract Notion content" as `completed`, store staging file path

### Phase 1: Content Crawling

**SKIP THIS PHASE** — content extraction completed in Phase 0.

### Phase 2: Zettelkasten Integration

**Update task**: Mark "Integrate into Zettelkasten" as `in_progress`

Use the `zk-note` skill to orchestrate the integration:
- Pass the staging file path and the run `--run <slug>` from Phase 0, so it records the note and its proposals in this run and returns here
- The skill drives the 4-agent Hybrid Atom/Thesis pipeline internally (see `docs/ADR/0001-concept-first-pipeline.md` for the 3-stage shape and `docs/ADR/0002-hybrid-atom-thesis-mode.md` for mode branching):
  1. `zettelkasten-agent` (Discover) — atomic concept, domain, metadata, related notes
  2. `conceptual-modeler-agent` (Distill) — classifies `note_mode` (atom vs thesis) at the start of distillation per ADR-0002 D2, then branches output: atom → one-line definition + optional Why/Boundary/Code (≤500-char body budget); thesis → executive summary (`### Abstract`) + theme chapters + optional appendix (per-chapter 200–1500-char soft target). Emits mental model (for `### Map`), spinoff candidates (atom-spinoffs and thesis-chapter-overflow spinoffs are reported together), and a mode-aware char-budget self-check.
  3. `diagram-agent` (Render) — source picture, then ASCII or a drawn picture (equal; the model picks), then Mermaid, then Structural Bullets
  4. `obsidian-formatter-agent` (Integrate) — consumes `note_mode` and branches skeleton assembly; generates filename; builds frontmatter (using the URL from `**URL**` field as `Src` — Notion-specific mapping orthogonal to the new `Mode:` field); writes `Mode: atom | thesis` (ADR-0002 D8); omits Before/Next; returns suggested MOC entries without editing MOCs or neighbors
  5. Spinoff candidates — returned in the report only, never written to a file
  6. Cleanup — deletes staging file

**On success**: Update task to `completed`, store results
**On failure (domain unclear)**: Ask user to specify domain, then retry

### Phase 3: Validate

**Update task**: Mark "Validate" as `in_progress`

1. Run `vault-knowledge lint` and fix every issue on the new note, then `NL track <slug> <note>` again: the vault's commit hook refuses a new issue
2. Do **not** run `vault-knowledge build`: the vault's hook generates the catalog at commit

**Update task**: Mark "Validate" as `completed`

### Phase 4: Review Gate

**Update task**: Mark "Review gate, then land or discard" as `in_progress`

Run the `note-land` skill for `<slug>`, from its review gate: the user reads the note in Obsidian; a revision is edited in place and tracked again; **approve** lands the run as one commit through a pull request merged at once; **discard** deletes what the user names; no answer leaves the run pending for a later session. Never run `NL land` before the user's approve.

**Update task**: Mark "Review gate, then land or discard" as `completed`

### Step 3: Report

**Update task**: Mark "Report completion" as `in_progress`

Output:
```
✅ Zettelkasten note from Notion <landed | discarded | pending review as run <slug>>
🔀 PR: <PR URL, merged>                                      ← when landed
📄 Location: <domain>/<filename>.md
🧬 Mode: <atom | thesis>                        ← from zk-note skill report
🏷️  Domain: <detected domain> (<keyword matches>)
🔗 Links: <backlinks added>
📑 MOC entries: <MOC path + line — applied | proposed>
🧪 Lint: <result>
📇 Catalog: <built by the commit hook and verified on HEAD>   ← when landed
🪴 Spinoff candidates (not saved): <concept — rationale list>   ← only if any
```

**Update task**: Mark "Report completion" as `completed`

**Final step**: Display TaskList to show completed pipeline.

## Error Handling

| Phase | Error                   | Action                                              |
| ----- | ----------------------- | --------------------------------------------------- |
| 0     | Authentication failed   | **STOP** — reconnect the notion server, restart CLI |
| 0     | Page not found          | **STOP** — check URL and integration permissions    |
| 0     | Rate limit exceeded     | Wait 5s, retry once, then abort                     |
| 0     | Empty content           | **SKIP** Phase 2 — notify user                      |
| 2     | Domain unclear          | Ask user to specify domain                          |

## Future: Batch Processing

After validating single-article workflow, implement:
- Category-based batch import
- Progress tracking for multiple articles
- Duplicate detection (match Notion URL in frontmatter)
- Resume capability for interrupted batches
