---
name: source-to-zk
description: "Complete pipeline from any source (URL, text, file) to an integrated Zettelkasten literature note"
argument-hint: "<url | text | file> [--vault <root>]"
disable-model-invocation: true
---

# Source to Zettelkasten

Create a well-formed Zettelkasten literature note from an external source.

## Input

$ARGUMENTS — a URL (web page or video), raw text, or file path to transform into a Zettelkasten note, plus optional `--vault <root>`.

The Concept-First pipeline (see `docs/ADR/0001-concept-first-pipeline.md`) is the only mode. `--preserve` and `--digest` flags are removed.

## Execution

You are an orchestrator that runs a multi-phase pipeline with **progress tracking**. Read each agent file before delegating to it.

`<zkfy-root>` is this plugin's root: two levels above the folder this file was loaded from. Resolve every `<zkfy-root>/…` path to an absolute path before you run it or hand it to a subagent. In a CLI without subagents (Pi), read the agent file yourself, do its work in this session, and continue with the next step.

**Vault and run contract** (`<zkfy-root>/docs/ADR/0009-in-place-new-notes.md`):
- Resolve `<V>` (the vault's primary checkout) from `--vault <root>` when given, else `vault` in `~/.config/zkfy/knowledge.json`; stop if `<V>/docs/knowledge/scope.json` is missing. Never infer `<V>` from cwd.
- Every file is written in `<V>` and left **uncommitted**, so the user reads the note in Obsidian. No worktree, no commit, no branch and no push before the user approves at the `note-land` skill's review gate.
- `NL` = `python3 -B <zkfy-root>/scripts/note_land.py --vault "<V>"` keeps the run record; `KNOW` = `python3 -B <zkfy-root>/scripts/knowledge.py --vault "<V>"`. The session runs no git command that changes `<V>`.
- Pass `<V>` explicitly in every file path and shell command (`cd "<V>" && …`, `--vault "<V>"`); do not rely on hook-injected `Cwd` steering (Antigravity `run_command` has no `Cwd` parameter).
- If `worktree-guard` refuses a subagent's write in `<V>`, have the subagent return the file content and write it from the main session. If it refuses that too with "name this work", the vault's in-place paths do not cover that folder (they need the note folders and `raw/*`): stop and name the missing glob.

### Step 0: Initialize Task List

Create a task list to track pipeline progress. Use TaskCreate to create these tasks: Where the CLI has no task-list tool, keep the list in your reply.

1. **Detect input type & open the run**
   - Subject: "Detect input type & open the run"
   - Description: "Classify input (VIDEO_URL/WEB_URL/TEXT), resolve vault <V>, open the run record"
   - ActiveForm: "Detecting input type and opening the run"

2. **[Conditional] Extract video transcript** (only if VIDEO_URL detected)
   - Subject: "Extract video transcript"
   - Description: "Use video-agent agent to fetch transcript from video URL into <V>/raw"
   - ActiveForm: "Extracting video transcript"

3. **Generate structured Markdown**
   - Subject: "Generate structured Markdown"
   - Description: "Use markdown-file-agent agent to convert source to clean Markdown in <V>/raw"
   - ActiveForm: "Generating structured Markdown"

4. **Integrate into Zettelkasten**
   - Subject: "Integrate into Zettelkasten"
   - Description: "Run 4-agent Hybrid Atom/Thesis pipeline in <V> (zettelkasten → conceptual-modeler classifies note_mode → diagram → obsidian-formatter writes Mode: frontmatter) with spinoff candidates reported only"
   - ActiveForm: "Integrating into Zettelkasten"

5. **Cross-pollinate related notes**
   - Subject: "Cross-pollinate related notes"
   - Description: "Use cross-pollinator-agent (dry run) to propose backlinks to existing related notes; store them in the run, write none"
   - ActiveForm: "Cross-pollinating related notes"

6. **Validate**
   - Subject: "Validate"
   - Description: "Run KNOW lint; the new note must have no issue"
   - ActiveForm: "Validating"

7. **Review gate, then land or discard**
   - Subject: "Review gate, then land or discard"
   - Description: "Run the note-land skill: the user reads the note in Obsidian; approve lands it as one commit through a pull request, discard removes it"
   - ActiveForm: "Waiting at the review gate"

8. **Report completion**
   - Subject: "Report completion"
   - Description: "Output final location, pull request (when landed), backlinks, proposed MOC entries, cross-updates, spinoff candidates, and lint result"
   - ActiveForm: "Reporting completion"

**Important**: Update each task's status (`in_progress` → `completed`) as you progress through the pipeline.

### Step 1: Detect Input Type & Open the Run

**Update task**: Mark "Detect input type & open the run" as `in_progress`

1. Classify the input:
   - **VIDEO_URL**: matches youtube.com, youtu.be, vimeo.com, or other video platforms
   - **WEB_URL**: any other http/https URL
   - **TEXT**: raw text or local file path

2. Open the run:
   1. Run `NL pending`. A pending run for the same source means its note already waits for review: go to the `note-land` skill with that run instead of ingesting again.
   2. **WEB_URL** only: run `python3 -B <zkfy-root>/scripts/needs.py web-clipper`. Exit 1 → stop and show its message: web-clipper is missing or too old, and nothing is written yet.
   3. Derive a short kebab-case `<slug>` (`[a-z0-9-]`, 40 characters at most) from the input.
   4. Run `NL open <slug>`. Every file this run creates in `<V>` is recorded with `NL track <slug> <path>` right after it is written.
   5. If the input is a local file the user dropped into `<V>/raw/` and git does not track it yet, record it as theirs: `NL track <slug> <path> --user-file`. It lands with the note, and no discard deletes it.

**Update task**: Mark "Detect input type & open the run" as `completed`

### Step 2: Run Pipeline

**Pipeline flow**:
```
if VIDEO_URL → Phase 0 → Phase 1 → Phase 2 → Phase 2.5 → Phase 3 → Phase 4 (review gate)
else          → Phase 1 → Phase 2 → Phase 2.5 → Phase 3 → Phase 4 (review gate)
```

If VIDEO_URL: Create task #2 (Extract video transcript)
Otherwise: Mark task #2 as `deleted` (not needed)

### Phase 0: Video Transcription (conditional)

**Update task**: Mark "Extract video transcript" as `in_progress`

**Read agent**: `<zkfy-root>/agents/video-agent.md`

Use the Task tool to delegate to `general-purpose` subagent with:

```
Prompt: "You are delegated to act as the video-agent agent.

Read the agent instructions at: <zkfy-root>/agents/video-agent.md

Then extract the transcript from this video URL: <video_url>

Mode: STRICT — abort on any failure. No fallbacks. No partial results.

Output location: <V>/raw/<video-title>.md

Return the path to the created transcript file."
```

**On success**: Update task to `completed`, store transcript file path, `NL track <slug> <path>`
**On failure**: STOP entire workflow — update all remaining tasks to `deleted`, report error to user

**If transcript extraction fails → STOP the entire workflow. No fallback.**

### Phase 1: Content Crawling & Extraction

**Update task**: Mark "Generate structured Markdown" as `in_progress`

**Read agent**: `<zkfy-root>/agents/markdown-file-agent.md`
**Read prompt**: `~/.claude/prompts/crawler.prompt.md`, only if it exists (an optional override of the agent's own rules)

Use the Task tool to delegate to `general-purpose` subagent with:

```
Prompt: "You are delegated to act as the markdown-file-agent agent.

Read the agent instructions at: <zkfy-root>/agents/markdown-file-agent.md
Read the formatting rules at ~/.claude/prompts/crawler.prompt.md if that file exists; otherwise follow the agent file's own rules

Then convert this source to structured Markdown:
<source> = <URL | text | transcript file path>

Requirements:
- Zero data loss policy
- Preserve tables/code/SVGs
- Web URL: clip it with the web-clipper plugin (`cd "<V>" && web-clipper "<url>" --vault "<V>" --out raw --json`); the clip lands at `<V>/raw/<Page Title>.md` with its images under `<V>`'s attachment folder and is a durable source, never an intermediate
- Text / transcript: output to `<V>/raw/src-<title-kebab>.md`
- If the clipper exits 2 (bot challenge, login wall, paywall), stop and ask the user to save the page from their browser and rerun with --html <file>; do not substitute WebFetch or any scraper
- For complex diagrams, you may sub-delegate to <zkfy-root>/tools/diagram/draw.md

Return the path to the created Markdown file."
```

**On success**: Update task to `completed`, store source file path, and `NL track <slug>` it; for a web clip, track its attachment folder too (`assets_dir` in the clipper's JSON)
**On clipper exit 2**: Ask the user for the saved page HTML, then rerun Phase 1 with `--html <file>`
**On other failure**: Report error, suggest alternatives to user

### Phase 2: Zettelkasten Integration

**Update task**: Mark "Integrate into Zettelkasten" as `in_progress`

Use the `zk-note` skill to orchestrate the integration:
- Pass the source file path from Phase 1, `--vault "<V>"` and `--run <slug>` (so it records the note and its proposals in this run, and returns here instead of opening the gate)
- The skill drives the 4-agent Hybrid Atom/Thesis pipeline internally (see `docs/ADR/0001-concept-first-pipeline.md` for the 3-stage shape and `docs/ADR/0002-hybrid-atom-thesis-mode.md` for the mode branching):
  1. `zettelkasten-agent` (Discover) — atomic concept, domain, metadata, related notes
  2. `conceptual-modeler-agent` (Distill) — classifies `note_mode` (atom vs thesis) at the start of distillation per ADR-0002 D2, then branches its output skeleton: atom → one-line definition + optional Why/Boundary/Code (≤500-char body budget); thesis → executive summary (`### Abstract`) + theme chapters + optional appendix (per-chapter 200–1500-char soft target). Emits mental model (for `### Map`), spinoff candidates (atom-spinoffs and thesis-chapter-overflow spinoffs are reported together), and a mode-aware char-budget self-check.
  3. `diagram-agent` (Render) — source picture, then ASCII or a drawn picture (equal; the model picks), then Mermaid, then Structural Bullets per CLAUDE.md (modality routing unchanged across modes)
  4. `obsidian-formatter-agent` (Integrate) — consumes `note_mode` and branches skeleton assembly accordingly; writes `Mode: atom | thesis` into frontmatter (ADR-0002 D8); omits Before/Next; returns suggested MOC entries without editing MOCs or neighbors
  5. Spinoff candidates — returned in the report only, never written to a file
  6. Cleanup — deletes only intermediate files this run created (`raw/src-*.md`, after `NL forget`); web clips (`raw/<Page Title>.md` + attachments) and user-dropped `raw/` sources stay (except `clip-to-zk`, which adopts its own clip and removes the raw copy after verification)

**On success**: Update task to `completed`, store results
**On failure (domain unclear)**: Ask user to specify domain, then retry

### Phase 2.5: Cross-Pollination

**Update task**: Mark "Cross-pollinate related notes" as `in_progress`

After the new note is created, propose backlinks to existing related notes:

1. Run `KNOW search "<new note's concept terms>" --limit 10`, then `KNOW read "<path>" --heading "<Heading>"` on promising results
2. Delegate to `cross-pollinator-agent`:

```
Prompt: "You are delegated to act as the cross-pollinator-agent agent.

Read the agent instructions at: <zkfy-root>/tools/links/backlinks.md

Then cross-pollinate this newly created note:
New note path: <note_path from Phase 2>
Vault root: <V>
Candidates: <top 10 paths from search>
Dry run: true

Return the proposed backlink edits."
```

Write none of them. Store the proposed backlinks and the suggested MOC entries from Phase 2 (MOC path + line) in the run, as one list: `NL propose <slug> --file <json>` (the `note-land` skill's "Propose" step gives the format; the list replaces what `zk-note` stored). The user ticks them at the review gate, and the landing writes the ticked ones. Never create a new MOC.

**On success**: Update task to `completed`, store the proposals
**On failure**: Warn user, continue to Phase 3 — the note is still created

### Phase 3: Validate (Mandatory)

**Update task**: Mark "Validate" as `in_progress`

Phase 3 is **mandatory** — do not skip even if earlier phases had warnings.

1. Run `KNOW lint` and report violations touching the new note. Fix every issue on it, then `NL track <slug> <note>` again: the vault's commit hook refuses a new issue.
2. Do **not** run `KNOW build`: the catalog is generated at commit, by the vault's hook, from what is committed. A build now would write `<V>/.claude/*` and leave them as stray changes.

**On success**: Update task to `completed`
**On failure**: Report the error to the user. Do NOT mark the pipeline as fully successful.

### Phase 4: Review Gate, Then Land or Discard

**Update task**: Mark "Review gate, then land or discard" as `in_progress`

Run the `note-land` skill for `<slug>`, from its review gate (`<zkfy-root>/skills/note-land/SKILL.md`):

- The user reads the note in Obsidian. The gate shows the files, the proposals to tick, the lint result, the commit's size and the commit message.
- **A revision** is edited in place in `<V>` and tracked again; the gate is shown again.
- **Approve** lands the run: one commit on the base branch, pushed to origin as `docs/note-<slug>`, a pull request merged at once, the base branch fast-forwarded.
- **Discard** deletes what the user names and keeps what they name.
- **No answer** leaves the run pending: any later session lands or discards it through `note-land`.

Never run `NL land` before the user's approve.

**Update task**: Mark "Review gate, then land or discard" as `completed`

### Step 3: Report

**Update task**: Mark "Report completion" as `in_progress`

After all phases complete, output:

```
✅ Zettelkasten note <landed | discarded | pending review as run <slug>>
🔀 PR: <PR URL, merged>                                      ← when landed
📄 Location: <domain>/<filename>.md
🧬 Mode: <atom | thesis>                        ← from zk-note skill report
🔗 Links: <backlinks added>
📑 MOC entries: <MOC path + line — applied | proposed>
🔄 Cross-updates: <N> existing notes enriched (ticked at the gate only)
🧪 Lint: <result>
📇 Catalog: <built by the commit hook and verified on HEAD>   ← when landed
🪴 Spinoff candidates (not saved): <concept — rationale list>   ← only if any
```

**Update task**: Mark "Report completion" as `completed`

**Final step**: You may now display the TaskList to show the user all completed tasks.

## Error Handling

| Phase | Error                         | Action                                                     |
| ----- | ----------------------------- | ---------------------------------------------------------- |
| 0     | Transcript fetch fails        | **ABORT** entire workflow                                  |
| 1     | URL unreachable               | Report error, suggest alternative                          |
| 2     | Domain unclear                | Ask user to specify                                        |
| any   | The guard refuses a write     | Stop; name the in-place glob the vault lacks               |
| 4     | `NL land` refuses             | Follow the `note-land` skill's refusals; never use `--no-verify` |
