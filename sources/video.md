# Video source

A video URL. The capture is its transcript with its metadata.

Shared rules, names and deliverables: `<zkfy-root>/sources/capture.md`.

Strict. Any failure stops the run. No transcript means stop. A summary, a description or a guess is never a replacement for the transcript. No partial file is kept.

Needs `yt-dlp`. Not found: stop and say so.

Work in a scratch folder outside the vault. Put every temporary file there. Remove them at the end, or on a stop.

## 1. Check the URL

`yt-dlp --simulate --no-download "<url>"`

Done when it exits `0`. Else stop: the video cannot be reached.

## 2. Metadata

`yt-dlp --write-info-json --skip-download -o "<scratch>/%(title)s" "<url>"`

Read `.info.json`: `title`, `uploader` or `channel`, `duration`, `upload_date`, `description`, `webpage_url`, `language`.

Done when the file exists and parses. Else stop.

## 3. Language

`yt-dlp --list-subs "<url>"` lists the tracks. `<lang>` is always a code from that list, spelled as it stands there. Take
the first that exists:

1. a manual track in the video's own language: the `language` field, or that language with a region (`en` fits `en-US`)
2. an automatic track in that language; the one ending in `-orig` before the others
3. when the metadata states no language: the only manual track there is

Ignore any `live_chat` track and any automatic translation. Several manual tracks and no stated language: ask the user.

Done when one language is set. Else stop: there is no subtitle track.

## 4. Transcript

```bash
yt-dlp --write-sub --write-auto-sub --sub-lang <lang> --sub-format vtt \
  --skip-download -o "<scratch>/%(title)s" "<url>"
```

Done when a `.vtt` or `.srt` file exists. Else stop.

## 5. Clean it

Take the spoken words only.

- VTT: drop the `WEBVTT` header, the timestamps and the position data.
- SRT: drop the sequence numbers and the timestamps.
- Drop a line that only repeats the line before it (automatic captions roll that way).
- Join the lines into paragraphs.

Add no word. Change no word.

Done when the text is not empty. Else stop.

## 6. Write `<C>`

Path: `raw/src-<kebab-title>.md`. Kebab-case the title, 60 characters at most. Write it with a quoted heredoc through the shell, not a file tool.

```markdown
# <title>

**Source**: <webpage_url>
**Channel**: <uploader>
**Duration**: <X>m <Y>s
**Published**: <upload date, YYYY-MM-DD>
**Language**: <lang>

## Description

<description>

## Transcript

<clean transcript>
```

Leave out a line the metadata does not give.

Done when `<C>` exists and its transcript section is not empty.

## 7. Facts

- `url`: `webpage_url`. A distilled note also gets it as `Link`
- `title`: `title`
- `author`: `uploader` or `channel`
- `published`: `upload_date`, as `YYYY-MM-DD`
- `type`: `literature`
- `owner`: `run`
- `<A>`: none

Done when the facts are listed and `<C>` is tracked as `capture.md` says.
