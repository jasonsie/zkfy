---
name: zkfy
description: "Distill any source (web page, video, Notion page, file, text, or a question to the vault) into one Zettelkasten note for an Obsidian vault."
disable-model-invocation: true
argument-hint: "<url | file | text | question> [domain] [--vault <root>]"
---

# zkfy

One run turns one source into one note. The note is written into the vault and left uncommitted, so the user reads it in Obsidian. It lands only after the user approves.

`$ARGUMENTS` is the source, an optional domain (a key of `domains` in `<V>/docs/knowledge/scope.json`), and `--vault <root>`.

## Names

- `<zkfy-root>` is this plugin's root: three levels above the folder of this skill. Resolve every `<zkfy-root>/…` path to an absolute path before you run it or hand it to a subagent.
- `<V>` is the vault's primary checkout.
- `<slug>` is the run's name.
- `NL` = `python3 -B <zkfy-root>/skills/create/land/land.py --vault "<V>"`. It keeps the run record.
- `KNOW` = `python3 -B <zkfy-root>/scripts/knowledge.py --vault "<V>"`.
- `<C>` is the capture and `<A>` its image folder, as `sources/capture.md` defines them.

## Limits

- **Uncommitted.** Every file is written in `<V>` and stays uncommitted. No worktree, no commit and no push before the user's approve. The session runs no git command that changes `<V>`.
- **Explicit `<V>`.** Put it in every path and every command: `cd "<V>" && …`, `--vault "<V>"`. Never rely on the current folder.
- **Delegation.** Each step hands its file to a `general-purpose` subagent as `read <absolute path> and do it with these inputs: …`. In a CLI without subagents (Pi), the session reads the file and does the work itself. A subagent cannot ask the user: it returns its question, the session asks, and the step runs again with the answer.
- **The guard.** If `worktree-guard` refuses a subagent's write in `<V>`, the subagent returns the file content and the main session writes it. If the guard refuses that too with "name this work", the vault's in-place paths do not cover that folder: stop and name the missing glob. They must cover the note folders and `raw/*`.
- **Spinoff candidates** appear in the report only. Nothing is written for them.
- **A run that stops before its note exists is closed** with `NL discard <slug>`. It removes the capture the run made and never a file of the user's. This goes for every "stop" below and in the files this one points to.
- **A failed transcript stops the run.** Put no summary in its place.

## Steps

### 1. Vault and run

1. `<V>` is `--vault <root>` when given, else the `vault` value in `~/.config/zkfy/knowledge.json`. Neither: stop and say to pass `--vault <root>` or install the `vault-knowledge` binding. Never infer it from the current folder. Done when `<V>/docs/knowledge/scope.json` exists.
2. Run `NL pending`. A pending run for this source with a `note`: go to step 10 with it. Without one, it stopped halfway: `NL discard <slug>` removes what it captured, then start again.
3. For a web source, run its tool check first (`<zkfy-root>/sources/web.md` step 1), so a missing tool leaves no run behind.
4. Derive a short kebab-case `<slug>` (`[a-z0-9-]`, 40 characters at most). Run `NL open <slug>`.

### 2. Source

Follow `<zkfy-root>/sources/capture.md`. It picks the source file, and that file delivers `<C>`, `<A>`, the facts (`url`, `title`, `author`, `published`), `type` and `owner`.

A URL whose source a note already records: run `python3 -B <zkfy-root>/skills/create/clip/clip.py --vault "<V>" find-link "<url>" --json`. Exit 3 lists the notes. Show them and ask whether to go on. For an existing `raw/` clip, use its `source:` as the URL.

A source file may end the run: the user takes an existing answer. Then close the run with `NL discard <slug>` and report.

### 3. Discover

Follow `<zkfy-root>/tools/metadata/discover.md`. Inputs:

- `<C>` and `<V>`;
- the domains in `<V>/docs/knowledge/scope.json`, each with its existing sub-folders (vault-relative);
- related-note candidates from `KNOW search "<title or concept terms>" --limit 10`;
- the domain argument, when the user gave one.

An unclear domain or folder: ask the user. Never guess. Never create a folder.

Done when the concept is an ASCII Train-Case name, the folder exists, `categories` has an entry and every related name is an existing note.

### 4. Distill

Follow `<zkfy-root>/skills/create/zkfy/distill.md`. Inputs: the discover output, `<C>`, `<V>`.

- The returned `note_mode` goes on unchanged to every later step. Never derive it again.
- A return without `note_mode` is a broken delegation, not a modeling failure. Run the step again. Never default the mode.
- If the step aborts, stop the run. Report its error verbatim, with the mode it names. No note is written.

### 5. Diagram

Follow `<zkfy-root>/tools/diagram/draw.md`. Inputs: `modality_hint`, `description`, `source_image` (null) and the context (concept name and the definition or abstract). Keep `rendered_diagram_block`, `kind`, `why` and, for `canvas` or `picture`, `picture_file`.

A canvas diagram or SVG picture is placed once step 6 has written the note and named it:

1. `python3 -B <zkfy-root>/tools/diagram/picture.py --vault "<V>" --note "<note path>" --file "<picture_file>"`
2. `NL track <slug> <picture>`, with the `picture` it prints.
3. A taken name gets a number, and `.canvas` gets its computed `|<height>`. When the `embed` it prints is not the one in the note, put it in and run `NL track <slug> "<note path>" --note` again.

At the gate the user may ask for another kind. First drop the file this run made: `NL discard <slug> --only <picture>`. Then draw again, change the note, and track both.

### 6. Integrate

Follow `<zkfy-root>/skills/create/zkfy/integrate.md`. Inputs:

- `note_mode`, the distilled fields of that mode, and `rendered_diagram_block`;
- `type` and the facts from step 2;
- the discover output: domain (its folder's name on disk, such as `333.ai`), folder, concept, related notes, categories, aliases, tags. For a question, add every note the answer cites to the related notes;
- `<C>`, `<V>`, today's date.

It writes the note and returns its path, the mode and the suggested map lines. Then `NL track <slug> "<note path>" --note`. Place a `canvas` or `picture` file now (step 5).

### 7. Links and map lines

Follow `<zkfy-root>/tools/links/links.md` on the note. Take `related_notes` from step 3.

Store every proposal, the backlinks, the map lines from links.md and the ones step 6 returned, in one list with `NL propose <slug> --file <json>`. Write the JSON outside `<V>`. Never write a proposal into an existing note. Never create a map.

If the note's own `### Links` changed, run `NL track <slug> "<note path>" --note` again.

A failure here is a warning: the note exists.

### 8. Lint

Follow `<zkfy-root>/tools/lint/lint.md` on the note. Fix every issue on it, then `NL track <slug> "<note path>" --note` again: the vault's commit hook refuses a new issue. Never run `KNOW build`: the hook builds the catalog at commit.

### 9. Clean up

- A capture this run made as `raw/src-*.md`: run `NL forget <slug> "<C>"`, then delete the file.
- A web clip and its images stay beside the note and land with it.
- The user's own file always stays. When git does not track it yet, it is tracked with `--user-file` and lands with the note.

### 10. Land

Follow `<zkfy-root>/skills/create/land/SKILL.md` for `<slug>`, from its review gate. The user reads the note in Obsidian.

Never land before the user's approve.

## Report

```
✅ Note <landed | discarded | pending review as run <slug>>
🔀 PR: <PR URL, merged>                                   ← when landed
📄 Location: <domain>/<filename>.md
🧬 Mode: <atom | thesis>    Type: <literature | permanent>
🗺️ Diagram: <kind> — <why>
🔗 Links: <n> related notes
📑 Map lines: <map path + line> — proposed | applied
🔄 Backlinks: <n> proposed · <k> applied (ticked at the gate)
📦 Source: <C> — <removed | kept: why>
🧩 Source edits: <E, or none> · <each warning>
🖼 Images: <n> saved · <m> left remote: <urls>
🧪 Lint: <result>
📇 Catalog: <built by the commit hook and verified on HEAD>   ← when landed
🪴 Spinoff candidates (not saved): <concept — rationale>      ← only if any
```

Leave out a line that does not apply.

## Failures

A failure that a step already answers is not listed.

| Where | Failure | Action |
|---|---|---|
| 3 | Discover fails, or the source is empty | Stop. Report the error verbatim. |
| 3 | No related notes | Go on. `### Links` may be empty. |
| 5 | The diagram step returns nothing | Stop. Structural Bullets is the floor, so this is a fault. No note is written. |
| 6 | Integrate fails | Fix the cause and run step 6 again with the same distilled fields and diagram block. It cannot be fixed now: stop. |
| 6 | No map matches | Propose no map line. Say so in the report. |
