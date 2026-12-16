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

**Vault & worktree isolation contract:**
- Resolve `<V>` (primary vault root) from `--vault <root>` when given, else `vault` in `~/.config/zkfy/knowledge.json`; stop if `<V>/docs/knowledge/scope.json` is missing. Never infer `<V>` from cwd.
- Define `KNOW` = `python3 -B <zkfy-root>/scripts/knowledge.py --vault "<W>"`. Never invoke bare `vault-knowledge` for writes (`build`) during a worktree run — its launcher hardcodes `<V>` and dirties the primary checkout.
- Pass `<W>` explicitly in every file path and shell command (`git -C "<W>" …`, `cd "<W>" && …`, `--vault "<W>"`); do not rely on hook-injected `Cwd` steering (Antigravity `run_command` has no `Cwd` parameter).
- If a subagent write inside `<W>` is refused by `worktree-guard`, have the subagent return the file content and write it from the main session.

### Step 0: Initialize Task List

Create a task list to track pipeline progress. Use TaskCreate to create these tasks: Where the CLI has no task-list tool, keep the list in your reply.

1. **Detect input type & isolate worktree**
   - Subject: "Detect input type & isolate worktree"
   - Description: "Classify input (VIDEO_URL/WEB_URL/TEXT), resolve vault <V>, and open worktree <W> when worktree-guard.flow=true"
   - ActiveForm: "Detecting input type and isolating worktree"

2. **[Conditional] Extract video transcript** (only if VIDEO_URL detected)
   - Subject: "Extract video transcript"
   - Description: "Use video-agent agent to fetch transcript from video URL into <W>"
   - ActiveForm: "Extracting video transcript"

3. **Generate structured Markdown**
   - Subject: "Generate structured Markdown"
   - Description: "Use markdown-file-agent agent to convert source to clean Markdown in <W>"
   - ActiveForm: "Generating structured Markdown"

4. **Integrate into Zettelkasten**
   - Subject: "Integrate into Zettelkasten"
   - Description: "Run 4-agent Hybrid Atom/Thesis pipeline in <W> (zettelkasten → conceptual-modeler classifies note_mode → diagram → obsidian-formatter writes Mode: frontmatter) with spinoff candidates reported only"
   - ActiveForm: "Integrating into Zettelkasten"

5. **Cross-pollinate related notes**
   - Subject: "Cross-pollinate related notes"
   - Description: "Use cross-pollinator-agent (dry run) in <W> to propose backlinks to existing related notes; apply only user-approved edits in <W>"
   - ActiveForm: "Cross-pollinating related notes"

6. **Validate**
   - Subject: "Validate"
   - Description: "Run KNOW lint in <W> (and KNOW build when no ratchet hook is active)"
   - ActiveForm: "Validating"

7. **Commit, open PR & verify zero leaks** (when worktree flow is active)
   - Subject: "Commit, open PR & verify zero leaks"
   - Description: "Stage and commit in <W>, ship PR via ai-dotfiles ship-pr, confirm <W> removed and <V> untouched, then wait for user approval or same-PR refactors"
   - ActiveForm: "Shipping PR and verifying zero leaks"

8. **Report completion**
   - Subject: "Report completion"
   - Description: "Output PR URL (if worktree flow), final location, backlinks, suggested MOC entries, cross-updates, spinoff candidates, and lint result"
   - ActiveForm: "Reporting completion"

**Important**: Update each task's status (`in_progress` → `completed`) as you progress through the pipeline.

### Step 1: Detect Input Type & Isolate Worktree

**Update task**: Mark "Detect input type & isolate worktree" as `in_progress`

1. Classify the input:
   - **VIDEO_URL**: matches youtube.com, youtu.be, vimeo.com, or other video platforms
   - **WEB_URL**: any other http/https URL
   - **TEXT**: raw text or local file path

2. Check `git -C "<V>" config --bool --get worktree-guard.flow`:
   - **If `true`** (local vault with worktree flow enabled — even when `worktree-guard.inPlace` allows note edits for `note-update`, `source-to-zk` always isolates new notes in a worktree):
     1. Record baseline `git -C "<V>" status --porcelain` for the Phase 4 zero-leak check.
     2. Derive a short kebab-case `<slug>` (`[a-z0-9-]`, max ~40 chars) from the input without writing any file to `<V>`.
     3. Create the worktree off `origin`'s default branch before any write, as a command of its own:
        ```bash
        ai-dotfiles worktree new docs/note-<slug> --repo "<V>"
        ```
        Store the printed path as `<W>`. Every downstream phase, agent `Vault root`, and `web-clipper --vault "<W>"` targets `<W>`.
     4. If the input is a local file sitting untracked in `<V>` (e.g., a user-dropped `raw/` file), copy it into `<W>` at the same vault-relative path so `<W>` is self-contained.
   - **Otherwise** (cloud session `/opt/ai-plugins`, or non-worktree vault): set `<W> = <V>` and mark task #7 as `deleted` (follow the vault's `AGENTS.md` cloud contract if present).

**Update task**: Mark "Detect input type & isolate worktree" as `completed`

### Step 2: Run Pipeline

**Pipeline flow**:
```
if VIDEO_URL → Phase 0 → Phase 1 → Phase 2 → Phase 2.5 → Phase 3 → Phase 4 [→ Phase 5 on user refactors]
else          → Phase 1 → Phase 2 → Phase 2.5 → Phase 3 → Phase 4 [→ Phase 5 on user refactors]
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

Output location: <W>/raw/<video-title>.md

Return the path to the created transcript file."
```

**On success**: Update task to `completed`, store transcript file path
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
- Web URL: clip it with the web-clipper plugin, a zkfy dependency (`cd "<W>" && web-clipper "<url>" --vault "<W>" --out raw --json`); the clip lands at `<W>/raw/<Page Title>.md` with its images under `<W>`'s attachment folder and is a durable source, never an intermediate
- Text / transcript: output to `<W>/raw/src-<title-kebab>.md`
- If the clipper exits 2 (bot challenge, login wall, paywall), stop and ask the user to save the page from their browser and rerun with --html <file>; do not substitute WebFetch or any scraper
- For complex diagrams, you may sub-delegate to <zkfy-root>/agents/diagram-agent.md

Return the path to the created Markdown file."
```

**On success**: Update task to `completed`, store source file path
**On clipper exit 2**: Ask the user for the saved page HTML, then rerun Phase 1 with `--html <file>`
**On other failure**: Report error, suggest alternatives to user

### Phase 2: Zettelkasten Integration

**Update task**: Mark "Integrate into Zettelkasten" as `in_progress`

Use the `zk-note` skill to orchestrate the integration:
- Pass the source file path from Phase 1 and `--vault "<W>"` (so all 4 agents read and write strictly inside `<W>`)
- The skill drives the 4-agent Hybrid Atom/Thesis pipeline internally (see `docs/ADR/0001-concept-first-pipeline.md` for the 3-stage shape and `docs/ADR/0002-hybrid-atom-thesis-mode.md` for the mode branching):
  1. `zettelkasten-agent` (Discover) — atomic concept, domain, metadata, related notes
  2. `conceptual-modeler-agent` (Distill) — classifies `note_mode` (atom vs thesis) at the start of distillation per ADR-0002 D2, then branches its output skeleton: atom → one-line definition + optional Why/Boundary/Code (≤500-char body budget); thesis → executive summary (`### Abstract`) + theme chapters + optional appendix (per-chapter 200–1500-char soft target). Emits mental model (for `### Map`), spinoff candidates (atom-spinoffs and thesis-chapter-overflow spinoffs are reported together), and a mode-aware char-budget self-check.
  3. `diagram-agent` (Render) — Image > ASCII > Mermaid > Structural Bullets per CLAUDE.md (modality routing unchanged across modes)
  4. `obsidian-formatter-agent` (Integrate) — consumes `note_mode` and branches skeleton assembly accordingly; writes `Mode: atom | thesis` into frontmatter (ADR-0002 D8); omits Before/Next; returns suggested MOC entries without editing MOCs or neighbors
  5. Spinoff candidates — returned in the report only, never written to a file
  6. Cleanup — deletes only intermediate files this run created (`raw/src-*.md`); web clips (`raw/<Page Title>.md` + attachments) and user-dropped `raw/` sources stay (except `clip-to-zk`, which adopts its own clip and removes the raw copy after verification)

**On success**: Update task to `completed`, store results
**On failure (domain unclear)**: Ask user to specify domain, then retry

### Phase 2.5: Cross-Pollination

**Update task**: Mark "Cross-pollinate related notes" as `in_progress`

After the new note is created, propose backlinks to existing related notes:

1. Run `KNOW search "<new note's concept terms>" --limit 10`, then `KNOW read "<path>" --heading "<Heading>"` on promising results
2. Delegate to `cross-pollinator-agent`:

```
Prompt: "You are delegated to act as the cross-pollinator-agent agent.

Read the agent instructions at: <zkfy-root>/agents/cross-pollinator-agent.md

Then cross-pollinate this newly created note:
New note path: <note_path in W from Phase 2>
Vault root: <W>
Candidates: <top 10 paths from search>
Dry run: true

Return the proposed backlink edits."
```

Present the proposed edits plus the suggested MOC entries from Phase 2 (MOC path + line) to the user. Apply only the ones the user explicitly approves, strictly inside `<W>`; never create a new MOC automatically.

**On success**: Update task to `completed`, store approved cross-update results
**On failure**: Warn user, continue to Phase 3 — the note is still created

### Phase 3: Validate (Mandatory)

**Update task**: Mark "Validate" as `in_progress`

Phase 3 is **mandatory** — do not skip even if earlier phases had warnings.

1. Run `KNOW lint` and report violations touching the new or edited files.
2. Catalog regeneration:
   - If worktree flow is active and `git -C "<W>" config --get zkfy.knowledgeHookMode` is `ratchet`: do **not** run `KNOW build` ahead of commit (restore any stray `.claude/` diffs in `<W>` first); the ratchet pre-commit hook validates the staged graph and atomically builds and stages `<W>/.claude/*` on commit.
   - Otherwise (non-ratchet vault or cloud session): run `KNOW build` to regenerate `<W>`'s catalog.

**On success**: Update task to `completed`
**On failure**: Report the error to the user. Do NOT mark the pipeline as fully successful.

### Phase 4: Commit, Open PR & Verify Zero Leaks (when worktree flow is active)

**Update task**: Mark "Commit, open PR & verify zero leaks" as `in_progress`

Skip this phase only when `worktree-guard.flow` is not `true` (`<W> = <V>`).

1. **Stage & commit inside `<W>`:**
   - Remove any stray `.claude/` working-tree edits before staging when `ratchet` mode is active: `git -C "<W>" restore --` any path listed by `git -C "<W>" diff --name-only -- .claude/index.md .claude/index .claude/QUALITY.md .claude/lint-baseline.json`.
   - Stage this run's files in `<W>`: the new note, any durable `raw/` clip + assets, and any user-approved backlinks/MOC edits (plus `<W>/.claude/*` only if no ratchet hook is active).
   - Write the commit message to a file outside `<V>` and `<W>` (session scratchpad or `mktemp`) per `small-commits` (`docs(<scope>): <outcome>` subject + `Why:`, `Scope:`, `Verified:` trailers in the final paragraph).
   - **Single commit by default** when staged changes are under 300 lines: `git -C "<W>" commit -F "<msg-file>"`.
   - **Over 300 lines:** split cleanly by concern (durable `raw/` clip → new note → approved backlinks/MOC) so each commit stays under 300 lines. Never bypass hooks with `--no-verify`.
2. **Verify catalog freshness in `<W>`:** run `KNOW build --check` — must return `differences: []`.
3. **Push, open PR & delete `<W>`:** write the PR body (per the `pr` skill) outside `<V>` and `<W>`, then run:
   ```bash
   cd "<W>" && ai-dotfiles ship-pr --title "<PR title>" --body-file "<body-file>"
   ```
   Store the PR number `<n>` and URL. `ship-pr` runs the vault's Verify block, pushes `docs/note-<slug>`, opens PR `#<n>`, and deletes `<W>`.
4. **Zero-Leak Check (mandatory):**
   - Run `git -C "<V>" worktree list` — confirm `<W>` is gone.
   - Run `git -C "<V>" status --porcelain` — confirm it matches the Step 1 baseline exactly (zero new or modified files leaked into `<V>`). If any file leaked, stop and report the leaked paths.
5. **Wait for user approval:** never run `ai-dotfiles approve <n>` automatically. Present PR `#<n>` and wait for either refactor requests (Phase 5) or `approve <n>`.

**Update task**: Mark "Commit, open PR & verify zero leaks" as `completed`

### Phase 5: In-PR Refactors (same PR before approval)

When the user asks to refactor, revise, or change links/MOCs on open PR `#<n>` before approving:

1. Check out the open PR's branch into a fresh worktree:
   ```bash
   ai-dotfiles worktree pr <n> --repo "<V>"
   ```
   Store the printed path as `<W_pr>`.
2. Apply the requested edits strictly inside `<W_pr>` (never `<V>`).
3. Validate with `python3 -B <zkfy-root>/scripts/knowledge.py --vault "<W_pr>" lint`.
4. Stage and commit inside `<W_pr>` (`git -C "<W_pr>" add …` + `git -C "<W_pr>" commit -F "<msg-file>"`); the ratchet hook updates `<W_pr>/.claude/*`.
5. Push onto the **same PR `#<n>`** and delete `<W_pr>`:
   ```bash
   cd "<W_pr>" && ai-dotfiles ship-pr
   ```
   (`ship-pr` on a `worktree pr` checkout fast-forwards the open PR's branch without opening a new PR and deletes `<W_pr>`.)
6. Re-run the Phase 4 Zero-Leak Check (`<W_pr>` absent, `<V>` unchanged) and wait for further feedback or `approve <n>`.

### Step 3: Report

**Update task**: Mark "Report completion" as `in_progress`

After all phases complete, output:

```
✅ Zettelkasten note created
🔀 PR: <PR URL (#n) — awaiting review/refactors or `approve <n>`>   ← when worktree flow is active
📄 Location: <domain>/<filename>.md
🧬 Mode: <atom | thesis>                        ← from zk-note skill report
🔗 Links: <backlinks added>
📑 Suggested MOC entries: <MOC path + line>
🔄 Cross-updates: <N> existing notes enriched (user-approved only)
🧪 Lint: <result>
📇 Catalog: <verified via ratchet hook & build --check | rebuilt via KNOW build>
🧹 Worktree & main check: <W removed; V untouched>                  ← when worktree flow is active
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
| 4     | Commit / `ship-pr` hook fails | Stop, report exact hook error; never use `--no-verify`     |
| 4 / 5 | Files leaked into `<V>`       | Stop and report every unexpected path in `<V>` `git status` |
