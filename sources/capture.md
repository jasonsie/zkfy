# Capture

A source becomes ONE file under the vault's `raw/`. This file says what every source delivers, and which file gets it. `<zkfy-root>` is this plugin's root. Resolve every `<zkfy-root>/<path>` to an absolute path before you use it.

## Pick the source file

Read the input. Take the first row that fits. Then follow that file.

| Input | File |
|---|---|
| a video URL (youtube.com, youtu.be, vimeo.com, other video hosts) | `<zkfy-root>/sources/video.md` |
| a Notion URL or a Notion page id | `<zkfy-root>/sources/notion.md` |
| any other `http(s)` URL, or an existing `raw/` clip whose frontmatter has `source:` | `<zkfy-root>/sources/web.md` |
| a question to answer from the vault | `<zkfy-root>/sources/question.md` |
| another file path, or plain text | `<zkfy-root>/sources/file.md` |

Done when exactly one file is chosen.

## Names

- `<V>` is the vault root. The calling command gives it. Never infer it from the current folder.
- `<slug>` is the run's name. The calling command gives it.
- `NL` is `python3 -B <zkfy-root>/skills/create/land/land.py --vault "<V>"`.
- `KNOW` is `python3 -B <zkfy-root>/scripts/knowledge.py --vault "<V>"`.
- Every command gets `<V>` explicitly: `cd "<V>" && …` and `--vault "<V>"`. Never rely on the current folder.

## What every source delivers

1. `<C>`: the capture. One Markdown file at `raw/src-<kebab-title>.md`. For web pages it is the name web-clipper gives.
2. `<A>`: the capture's image folder, or none.
3. Facts for the note's frontmatter. Each is set only when the source states it. Never guess one. Leave it out when the source is silent.
   - `url`
   - `title`
   - `author`
   - `published`
4. `type`: `literature`. For `question.md`: `permanent`.
5. `owner`: `run` when this run made the capture. `user` when the capture is the user's own file.

A run never edits or deletes a user's file. The one exception is a clip that web-clipper made: `web.md` says what may
happen to it.

Done when `<C>` exists, `<A>` is a folder or none, the facts are listed, and `type` and `owner` are set.

## Rules for every source

- Fetching a source may go to a general-purpose subagent: "read `<absolute path of the source file>` and capture
  `<input>`", with `<V>` and `<slug>`. It returns the deliverables above. In a CLI without subagents (Pi), do it in the
  session.
- A failed or partial capture stops the run. Show the message. Put no summary in its place.
- The text is taken as it is. Nothing is added to it.
- Record every file the run creates right after it is written: `NL track <slug> "<path>"`. Track `<A>` too when it exists.
- A later step changed a tracked file: track it again the same way. A landing refuses a file that differs from its record.
- Before a run deletes or moves a file it tracked, `NL forget <slug> "<path>"`: a landing refuses a tracked file that is
  gone.
- A user's file in `raw/` that git does not track yet, and the image folder of a user's clip: `NL track <slug> "<path>"
  --user-file`. Without that option a discard would delete it.

Done when every file the run made is tracked.
