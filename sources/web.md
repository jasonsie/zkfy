# Web source

A web page, or a clip already in `raw/`. This is the only file that calls `web-clipper`. No other fetcher is ever used: no WebFetch, no scraper.

Shared rules, names and deliverables: `<zkfy-root>/sources/capture.md`. For what an option means, how images are named or where they go: load the `web-clipper` skill.

Run every command as `cd "<V>" && web-clipper … --vault "<V>" --json`. Read the JSON line and act on the exit code. Paths it reports are absolute.

## 1. Check the tool

`python3 -B <zkfy-root>/scripts/needs.py web-clipper`

- `0`: go on.
- `1`: stop. Show its message. Nothing is written.

Done when it exits `0`.

## 2. Capture a URL

`cd "<V>" && web-clipper "<url>" --out raw --vault "<V>" --json`

- `0`: go on.
- `5`: some images stay remote. Run step 3 once, then go on.
- `2`: the page is blocked (login, bot wall, paywall). Go to step 4.
- `3`: a clip of this page exists. Ask whether to use it. Yes: go to step 2b with it. No: stop.
- `1` or `4`: stop. Show the message.

`<C>` is the `note` path in the JSON. `<A>` is its `assets_dir`, or none when that folder does not exist: a page without images gets the name but no folder. `owner` is `run`.

Done when `<C>` exists.

## 2b. An existing `raw/` clip

The clip is `<C>` as it stands. `owner` is `user`. Take `<A>` from the folder whose `assets.json` lists the clip's images, or none. Skip steps 2 and 3. When git does not track it, record both it and `<A>` with `--user-file`.

Done when `<C>` exists and its frontmatter has `source:`.

## 3. Retry images

`cd "<V>" && web-clipper --localize "<C>" --vault "<V>" --json`

- `0`: go on.
- `5`: go on. Keep each URL still remote, to tell the user.
- `1` or `4`: stop. Show the message.

It changes `<C>`: track it again. Run it once only. Done when it has run once.

## 4. A blocked page

Ask the user which way:

1. They save the page from their browser and give you the file. Run step 2 again with `--html "<file>"` added.
2. You read the page from the user's own Chrome, as the `web-clipper` skill describes. Write the result to a file outside `raw/`, then run step 2 again with `--html "<file>"`.

Another exit `2` on the rerun: stop.

Done when step 2 exits `0` or `5`.

## 5. Scripted blocks

Run on `<C>` before anything reads it.

`cd "<V>" && web-clipper --widgets "<C>" --dry-run --vault "<V>" --json`

Read `widgets.found`.

- `0`: go on. No edit was made.
- `1` or more: run it again without `--dry-run`.
  - `0`: go on. Keep `<E>` = `<n> widget → static snapshot` (`<n> widgets → static snapshot` from two up), `<n>` being `widgets.rendered`. Keep every `warnings` line. `<C>` changed: track it again.
  - `4`: stop. Report each failed block from `blocks`. `<C>` is unchanged.
  - `1`: stop. Show the message.
- Dry run exit `1`: stop. Show the message.

A clip whose `owner` is `user` gets this step too. The snapshot replaces only the scripted block, and the note names it.

Done when `widgets.found` is `0`, or the second run exited `0`.

## 6. Facts

Read them from `<C>`'s frontmatter: `source` is `url`, then `title`, `author`, `published`. Leave out a row that is missing or empty. Write `author` without its `[[ ]]`.

Done when every fact that the frontmatter states is listed.

## 7. Place

Used when the calling command moves the clip into the vault.

`cd "<V>" && web-clipper --adopt "<C>" --to "<D>" --vault "<V>" --dry-run --json`, then the same without `--dry-run`. `<D>` is the destination; the calling command gives it.

- `0`: go on. `assets_dir` is the note's own image folder, or none when it does not exist. `<A>` stays the capture's.
- `3` or `4`: stop. Nothing was written.
- `1`: stop. Show the message.

Done when the second run exits `0`.

## 8. Remove

Only when the calling command says the capture is no longer needed:

- `owner` is `run`: once the note is written and has no lint issue.
- `owner` is `user`: only after the note has landed, so that a discard loses nothing. Never when git tracks `<C>`: it
  stays in `raw/`, and the report says so.

First `NL forget <slug> "<C>"` while the run is open, and `"<A>"` too when there is one: the capture's folder, never the note's own. Then:

`cd "<V>" && web-clipper --release "<C>" --vault "<V>" --json`

- `0`: go on.
- other: stop. Show the message.

Done when it exits `0`.

## 9. Undo a placement

`cd "<V>" && web-clipper --unadopt "<C>" --vault "<V>" --json`

It deletes only the placed copy. `<C>` stays.

- `0`: go on.
- other: stop. Show the message.

Done when it exits `0`.
