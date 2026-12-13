# zkfy TODO

Cross-session backlog for features deferred from active refactors.

## Deferred Features

### [feat] video-frame-capture → source_image

**Context:** During the `zettelkasten-agent` / `zk-note` refactor (introducing `conceptual-modeler-agent` with Mental Model section), we agreed that when the source is a video (YouTube, local file, etc.), the `mental_model.source_image` field should be populated by capturing a representative frame from the video — not left null as the current MVP assumes.

**Why deferred:** The current refactor scope (3-stage pipeline + 500-char limit + spinoff backlog + diagram modality routing) is already large. Frame capture touches `video-agent` and possibly introduces a new dependency (ffmpeg or equivalent), so it gets its own session.

**Acceptance criteria:**

- When `zk-note` runs on a video source, `video-agent` (or a new `video-frame-agent`) extracts 1–3 candidate frames at semantically meaningful timestamps (chapter markers, slide changes, peaks of speech density — pick a heuristic).
- The captured frame is saved under the vault's `attachments/` (or equivalent) folder and the relative path is written into `conceptual-modeler-agent`'s `mental_model.source_image` field.
- `diagram-agent` modality routing must respect: if `source_image` is non-null, skip Mermaid/ASCII generation entirely and embed the image directly under `### Mental Model`.
- Fail-soft: if frame capture fails, fall back to the existing diagram modality chain (Image > ASCII > Mermaid > Structural Bullets per CLAUDE.md).

**Touch points to investigate:**

- `agents/video-agent.md` — current capability surface; does it already extract frames?
- `agents/diagram-agent.md` — needs an `image-embed` branch
- vault attachment path convention — currently undocumented in CLAUDE.md
- Dependencies — ffmpeg, yt-dlp frame extraction flags

**Not in scope for this TODO:** OCR of slide content, multi-frame collage, automatic timestamp selection via vision model. Pick one heuristic, ship, iterate.

---

### [polish] vault-lint Checks 8/9/11/12 — note-scanner `frontmatter.Mode` exposure

**Context:** Stage C of the ADR-0002 refactor added Checks 8 (mode-aware required-core), 9 (atom-only body budget), 11 (thesis per-chapter budget), 12 (dangling thesis back-link). All four read `note.frontmatter.Mode`. Check 9's method documents an inline assumption that `note-scanner`'s JSON exposes `frontmatter.Mode` cleanly.

**Why deferred:** Untested against real `note-scanner` output during the refactor. If `note-scanner` strips unknown frontmatter keys or normalizes case, the lint reads will fail silently.

**Acceptance criteria:**

- Run `/vault-lint` on a sample vault containing at least one `Mode: atom` and one `Mode: thesis` note; verify Checks 8/9/11/12 read the field correctly.
- If `note-scanner` does not expose `Mode`, either (a) patch `note-scanner` to include it, or (b) add a frontmatter re-parse helper inside `vault-lint` and invoke it from Checks 8/9/11/12 before reading `Mode`.

**Reference:** `docs/ADR/0002-hybrid-atom-thesis-mode.md` D9.

---

### [polish] Check 11 back-link sentence regex — whitespace tolerance

**Context:** Check 11 detects D7 overflow back-link by matching `完整討論見 [[…]]` (Chinese) or `For extended treatment, see [[…]]` (English) on the last non-empty line of an over-budget chapter. The current regex assumes a single ASCII space between `完整討論見` and `[[`.

**Why deferred:** If `conceptual-modeler-agent` emits a full-width space (`　`) or no space at all, the regex misses and the chapter is incorrectly flagged.

**Acceptance criteria:**

- Run Check 11 against real modeler output. Confirm the regex catches the actual whitespace style.
- If mismatch: broaden the regex to accept `\s*` or `[\s　]*` between the Chinese phrase and the wikilink.

---

### [polish] Check 12 wikilink existence — path filter for vault Glob

**Context:** Check 12 verifies wikilink targets via `Glob **/<target>.md`. This currently matches files under `raw/`, `y.template/`, `x.temp/`, `docs/`, `.obsidian/`, `.claude/`, `000.Index/` — the same exclude list `vault-lint` ignores for domain auto-discovery.

**Why deferred:** A wikilink that resolves only to a staging file in `raw/` should still be considered "dangling" from the vault's perspective. Currently Check 12 silently treats it as valid.

**Acceptance criteria:**

- Add the exclude list to Check 12's Glob filter (or to a post-filter step on the Glob results).
- A wikilink target that exists only under `raw/` or any other excluded folder is reported as dangling.

**Reference:** `docs/ADR/0002-hybrid-atom-thesis-mode.md` D9, CLAUDE.md "Vault contract" exclude list.

---

### [feat] clip-to-zk `--refresh`

**Context:** `clip-to-zk` stops when a note in scope already has the same `Link` (dedupe, `docs/plans/clip-to-zk.md` Q16). A page that has changed cannot be re-clipped into its existing clip note.

**Why deferred:** Refreshing means replacing a note's verbatim body, and the note may already carry approved `### Links` and user edits. That needs an old-vs-new body diff design first.

**Acceptance criteria:**

- `--refresh` re-clips a URL whose clip note exists and shows a diff of the old body against the new one before anything is written.
- Nothing is replaced without user approval; `### Links` and frontmatter the user edited are kept.

**Reference:** `docs/ADR/0004-clip-mode-verbatim-notes.md`, `docs/plans/clip-to-zk.md` Q16.

---

### [feat] clip-to-zk batch

**Context:** `clip-to-zk` takes one source per run (Q17). Clipping a reading list means many runs.

**Why deferred:** One run per source keeps its own questions (domain, folder, adopt of an existing clip) and its own approvals. A batch must not blur them.

**Acceptance criteria:**

- Several sources in one invocation, each processed as its own run with its own questions and approvals.
- A failure in one source does not stop or undo the others; the report lists each result.

**Reference:** `docs/ADR/0004-clip-mode-verbatim-notes.md`, `docs/plans/clip-to-zk.md` Q17.

---

### [feat] clip-to-zk: widgets on clipped web pages

**Context:** `web-clipper --widgets` finds scripted blocks in a Markdown capture (ADR-0007). A widget on a web page never reaches the capture: the page clip drops scripts and the elements they fill.

**Why deferred:** The widget has to be found in the live page, not in Markdown, and matched to its place in the clipped text. That is a web-clipper design of its own.

**Acceptance criteria:**

- A URL clip of a page with a script-drawn widget carries the widget's snapshot where the page shows it.
- The clip note names it in `Source-Edits`.

**Reference:** `docs/ADR/0007-capture-stage-edits.md`.

---

### [feat] clip-to-zk: link edits as capture-stage edits

**Context:** A README filed from a repository links its neighbours by relative path and its site by a path (`/agents/`). Neither resolves in the vault. The agent-engineer course notes had them changed by hand: links between lessons became wikilinks, the site link a full URL. `Source-Edits` records both.

**Why deferred:** Both need a mapping no single run has: which files of the source became which notes, and the site's base URL.

**Acceptance criteria:**

- A tool rewrites a relative link to a file that has a clip note into a wikilink to that note, and a site-relative link into a full URL, given the base.
- Each is a capture-stage edit: repeatable, and named in `Source-Edits` with its count.

**Reference:** `docs/ADR/0007-capture-stage-edits.md`.

---

### [feat] web-clipper `--widgets`: a snapshot per state

**Context:** A snapshot shows what a scripted block shows first. Of the 20 widgets in the agent-engineer course, 19 show more after a click (about 134 states in all).

**Why deferred:** Which clicks matter is the widget's own design. A tool that clicks everything gives long notes and repeats.

**Acceptance criteria:**

- The caller names the states to keep (for example a selector to click per state); each becomes its own snapshot under the first.
- The label counts them: `1 widget → 4 static snapshots`.

**Reference:** `docs/ADR/0007-capture-stage-edits.md`.

---

### [feat] web-clipper `--widgets --allow-network`

**Context:** `--widgets` renders offline and fails a block that reaches for the network, so a widget that loads a library or data from a URL cannot become a snapshot.

**Why deferred:** A fetch makes the snapshot depend on what the server returns that day, which breaks "same input, same output". None of the 20 course widgets needs it.

**Acceptance criteria:**

- With the flag, a block may fetch from the hosts the caller lists; the summary names every URL fetched.
- Without it, behaviour is unchanged.

**Reference:** `docs/ADR/0007-capture-stage-edits.md`.
