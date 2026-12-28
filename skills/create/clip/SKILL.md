---
name: clip
description: "File any source word for word as one note in an Obsidian vault: a web page, a clip already in raw/, a video, a Notion page, a file, text, or an answer from the vault's own notes, with frontmatter, a Train-Case name, a domain folder and proposed links."
disable-model-invocation: true
argument-hint: "<url | raw/<clip>.md | file | text | question> [domain] [--vault <root>]"
---

# Clip

One run files one source as one **clip note** (`Mode: clip`): the source's words kept as they are, with the vault's
frontmatter above and `### Links` below. Why: `<zkfy-root>/docs/ADR/0004-clip-mode-verbatim-notes.md`.

`<zkfy-root>` is this plugin's root: three levels above the folder this file was loaded from. Resolve every
`<zkfy-root>/…` path to an absolute path before you run it or hand it to a subagent. In a CLI without subagents (Pi),
read the file a step names and do its work in this session.

- `CLIP` = `python3 -B <zkfy-root>/skills/create/clip/clip.py --vault "<V>"`. With `--json` it prints one JSON object.
- `NL` = `python3 -B <zkfy-root>/skills/create/land/land.py --vault "<V>"`: the run's record.
- `KNOW` = `python3 -B <zkfy-root>/scripts/knowledge.py --vault "<V>"`.

Rules for the whole run:

- **A run that stops before its note exists is closed:** `NL discard <slug>`, which removes the capture it made and never
  a file of the user's. This goes for every "stop" below and in the files it points to, and when the user takes an
  existing answer.
- **The body is never edited by hand.** `CLIP` writes the note and refuses one whose body differs from the capture.
- Everything stays **uncommitted** in `<V>` until the user approves at the `land` skill's review gate. No worktree, and
  no git command that changes `<V>`.
- `<V>` stands in every path and command. `<C>`, `<D>` and `<A>` are vault-relative.

## Steps

### 1. Vault and run

1. `<V>` is `--vault <root>` when given, else the `vault` value in `~/.config/zkfy/knowledge.json`. Neither: stop and
   name both ways. Never infer it from the current folder. Done when `<V>/docs/knowledge/scope.json` exists.
2. `NL pending`. A run for this source is there already. With a `note`: go to the `land` skill with it. Without one, it
   stopped halfway: `NL discard <slug>` removes what it captured, then start again.
3. A web page or a clip in `raw/`: run the tool check, step 1 of `<zkfy-root>/sources/web.md`, so a missing tool leaves
   no run behind.
4. `NL open <slug>`: kebab-case, 40 characters at most.
5. When `worktree-guard` refuses a write with "name this work", the vault's in-place paths do not cover that folder:
   stop and name the missing glob. They need the note folders and `raw/*`.

### 2. Duplicate check

For a URL, or the `source:` of a clip in `raw/`: `CLIP find-link "<url>" --json`. Exit 3 lists the notes that record it.

- A `Mode: clip` note: stop, show it, and close the run with `NL discard <slug>`.
- Any other note: show it and ask whether to add the source word for word beside it. Yes: step 5 gets `--beside`. No:
  close the run the same way.

### 3. Capture

Follow `<zkfy-root>/sources/capture.md`. It gives `<C>`, `<A>`, `owner`, `type` and the facts, and for a web page the
source edit `<E>` when there is one. A web page is ready only after the scripted blocks step of
`<zkfy-root>/sources/web.md`.

`<kind>` is `clip` for a web page, `video` for a video, `text` for everything else. Write the facts to a JSON file
outside the vault, each key only when the source states it:

```json
{"url": "…", "title": "…", "author": "…", "published": "YYYY-MM-DD", "type": "literature"}
```

A source whose URL first becomes known here gets step 2 now.

### 4. Place, name and class

Hand `<zkfy-root>/tools/metadata/discover.md` to a subagent with `<C>`, the domains of `<V>/docs/knowledge/scope.json`,
their sub-folders, the candidates of `KNOW search "<title or concept>" --limit 10`, and the user's domain when given.

An unclear domain or folder: ask. Never guess one, never create one.

`<D>` = `<domain folder>/<sub-folder>/<Prefix>-<Concept-Name>.md`, with the prefix the notes of that folder use. Write
the result to a JSON file outside the vault; every tag comes from the vocabulary of that file:

```json
{"categories": [], "aliases": [], "tags": [], "related": ["Note-Name"], "tag_vocabulary": []}
```

Done when `<D>`'s stem is ASCII Train-Case, its folder exists, `categories` is not empty and each `related` note exists.

### 5. Preview

```bash
CLIP format --kind <kind> --source "<C>" --dest "<D>" --original "<C>" [--assets "<A>"] \
  [--source-edit "<E>"] [--beside] --facts <facts.json> --discover <discover.json> --dry-run --json
```

Go on only with exit 0 and an empty `lint`. Nothing is written yet, so any other result is reported and stops the run:
1 input or path, 2 body or images, 3 the source or `<D>` exists already, 4 a frontmatter key, 6 lint.

### 6. Write

1. A web page: place it as step 7 of `<zkfy-root>/sources/web.md` says, with `<D>`. Its result gives the note's image
   folder `<DA>`, or none.
2. Run the command of step 5 without `--dry-run`. `--source` is `<D>` for a web page and `<C>` for any other source;
   `--original` stays `<C>`. For a web page `--assets` is `<DA>`.
   - Exit 6: the note stands with lint issues. Report them, keep `<C>`, and skip step 7.
   - Any other failure: undo the placement (step 9 of `web.md`), then stop.
3. `NL track <slug> "<D>" --note`, and `NL track <slug> "<DA>"` when there is one.

### 7. Remove the capture

- A web page this run captured: step 8 of `<zkfy-root>/sources/web.md`.
- Another capture this run made: `NL forget <slug> "<C>"`, then `CLIP release "<C>" --json`.
- `owner` is `user`: leave it. A clip web-clipper made may go after the landing, as step 8 of `web.md` says. Until then
  `NL forget` it, and `<A>` when there is one, so they do not land beside the note.

### 8. Links and lint

1. `<zkfy-root>/tools/links/links.md`, for a new note: the lines for other notes and maps go into one list for
   `NL propose <slug> --file <json>`. Nothing is written into them. The note's own `### Links` changed: run
   `NL track <slug> "<D>" --note` again, or the gate takes the change for the user's.
2. `KNOW lint`: no issue on `<D>`. Never `KNOW build`: the vault's hook builds the catalog at the commit.

A failure in the first one is a warning; the note exists.

### 9. Review gate

Run the `land` skill for `<slug>`, from its review gate. A revision touches only the frontmatter and `### Links`. A long
source is often over the commit size limit: the gate says so, and the approve covers it.

After the landing, step 7 for a clip that was the user's.

## Report

```
✅ Clip note <landed | discarded | pending review as run <slug>>
🔀 PR: <URL, merged>                          ← when landed
📄 <D>
🖼  Images: <n> saved · <m> left remote: <urls>
🧩 Source edits: <E, or none> · <warnings>
🔄 Backlinks and map lines: <n> proposed · <k> applied
🧹 Capture: removed | kept: <C>, why
🧪 Lint: <result>
```
