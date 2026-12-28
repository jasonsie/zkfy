"""Lines a run would add to existing notes: kept as text, shown at the review gate as tick boxes, and
written only when the run lands with the ones the user ticked.

A proposal is {id, path, kind (backlink or map), text (one line)} and its place: `heading` appends to that
section, `after` inserts below that exact line, `replace` puts the text in place of that exact map line.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys

PLUGIN = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(PLUGIN / folder) for folder in ("git", "tools/links", "scripts")]
import checkout as C  # noqa: E402  (git, paths, atomic writes)
import landing  # noqa: E402  (the commit, which agent-flow makes)

K, Refused = C.K, C.Refused
KINDS = ("backlink", "map")
PLACES = ("heading", "after", "replace")
HEADING = re.compile(r"#{1,6} ")


def read(root, file):
    """The proposals of the JSON list in `file`, numbered from 1."""
    try:
        raw = json.loads(Path(file).read_text(encoding="utf-8"))
    except ValueError as e:
        raise Refused(f"{file} is not JSON: {e}") from None
    if not isinstance(raw, list):
        raise Refused(f"{file} must hold a list of proposals")
    return [proposal_of(root, item, number) for number, item in enumerate(raw, 1)]


def proposal_of(root, raw, number):
    raw = raw if isinstance(raw, dict) else {}
    places = [key for key in PLACES if raw.get(key)]
    text = raw.get("text")
    if raw.get("kind") not in KINDS or not isinstance(text, str) or not text.strip() or "\n" in text \
            or len(places) != 1:
        raise Refused(f"proposal {number} needs a kind (backlink or map), a one-line text, and either "
                      f"heading, after or replace")
    if "replace" in places:
        if raw["kind"] != "map":
            raise Refused(f"proposal {number}: only a map line is replaced; a backlink is a line of its own")
        if linked(raw["replace"]) != linked(text):
            raise Refused(f"proposal {number}: a map line keeps the links it had, and gains none")
    path = C.vault_relative(root, str(raw.get("path") or ""))
    if C.git(root, "ls-files", "--error-unmatch", "--", path, check=False).returncode:
        raise Refused(f"proposal {number}: {path} is not a file git tracks; a proposal edits an existing note")
    return {"id": number, "path": path, "kind": raw["kind"], "text": text, places[0]: raw[places[0]]}


def linked(line):
    """The names of the notes `line` links, aliases and headings left out."""
    wiki = {m[1].partition("|")[0].rstrip("\\").partition("#")[0].strip() for m in K.WIKI.finditer(line)}
    return wiki | {m[1].partition("#")[0] for m in K.MDLINK.finditer(line)}


def locate(lines, proposal):
    """The index in `lines` where the proposal's text goes, or None when the line is there already."""
    if proposal["text"] in lines:
        return None
    anchor = next(proposal[key] for key in PLACES if key in proposal)
    found = [i for i, line in enumerate(lines) if line == anchor]
    if len(found) != 1:
        raise Refused(f"proposal {proposal['id']}: {proposal['path']} holds the line {anchor!r} "
                      f"{len(found)} times, not once")
    if "replace" in proposal:
        return found[0]
    if "after" in proposal:
        return found[0] + 1
    end = next((i for i in range(found[0] + 1, len(lines)) if HEADING.match(lines[i])), len(lines))
    while end > found[0] + 1 and not lines[end - 1].strip():  # above the section's trailing blank lines
        end -= 1
    return end


def shown(root, proposals):
    """Each proposal with its `anchor`: ready, present (the line is there already), or why it cannot go in."""
    def anchor(proposal):
        try:
            lines = K.read_file(root, proposal["path"]).decode("utf-8").split("\n")
            return "present" if locate(lines, proposal) is None else "ready"
        except (Refused, OSError, UnicodeDecodeError) as e:
            return getattr(e, "reason", None) or str(e)
    return [{**proposal, "anchor": anchor(proposal)} for proposal in proposals]


def chosen(proposals, spec):
    """The proposals the user ticked: `all`, `none`, or ids as 1,3."""
    known = {p["id"]: p for p in proposals}
    if spec in (None, "none"):
        return []
    if spec == "all":
        return list(known.values())
    ids = [int(x) for x in spec.split(",") if x.strip().isdigit()]
    if not ids or len(ids) != len(spec.split(",")) or any(i not in known for i in ids):
        raise Refused(f"--edits {spec}: ids are all, none, or numbers among {sorted(known)}")
    return [known[i] for i in dict.fromkeys(ids)]


def with_edits(root, ticked, ours=()):
    """{path: (bytes now, bytes with the ticked lines in)}; nothing is written. `ours` are files the run
    itself changed, whose uncommitted edits land with it anyway."""
    changed = {}
    for proposal in ticked:
        path = proposal["path"]
        if path not in changed and path not in ours and C.status_of(root, path):
            raise Refused(f"{path} has uncommitted changes, which proposal {proposal['id']} would carry into "
                          f"the commit; commit or restore them, or leave the proposal out")
        first, current = changed.get(path) or (K.read_file(root, path),) * 2
        lines = current.decode("utf-8").split("\n")
        at = locate(lines, proposal)
        if at is not None:
            lines[at:at + ("replace" in proposal)] = [proposal["text"]]
            changed[path] = (first, "\n".join(lines).encode("utf-8"))
    return changed


def on_disk(root, path):
    target = K.safe_path(root, path)
    return target.read_bytes() if target.is_file() else None


def put(root, path, data, like):
    """Write `data` to the file, or remove it for None; a new file takes the mode of `like`."""
    target = K.safe_path(root, path)
    if data is None:
        target.unlink(missing_ok=True)
    else:
        C.write_atomic(target, data, mode_from=target if target.is_file() else like)


def put_all(root, files, side, like):
    """Each file of `files`, {path: (before, after)}, as its `side` has it: written first, then removed, so a
    moved note is never gone from both places."""
    for path, versions in sorted(files.items(), key=lambda item: item[1][side] is None):
        put(root, path, versions[side], like() if like else None)


def commit(root, paths, ticked, message, own, allow_large, ours=(), keep=lambda changed: None, also=None, like=None):
    """One commit: the run's `paths` and the ticked lines. A refusal puts the edited notes back, except a file
    that changed meanwhile: it stays, and the refusal names it in `typed_in`. `keep` is
    told what is about to be written (as with_edits gives it), and {} once that is put back."""
    changed, before = with_edits(root, ticked, ours), C.out(root, "rev-parse", "HEAD")
    changed = also(changed) if also else changed
    keep(changed)
    try:
        put_all(root, changed, 1, like)
        return landing.commit(root, sorted({*paths, *changed}), message, own, allow_large)
    except BaseException as e:
        typed = []
        if C.out(root, "rev-parse", "HEAD") == before:
            typed = sorted(path for path, versions in changed.items() if on_disk(root, path) not in versions)
            put_all(root, {path: versions for path, versions in changed.items() if path not in typed}, 0, like)
            keep({})
        if typed and isinstance(e, Refused):
            raise Refused(f"{e.reason}; {', '.join(typed)} changed meanwhile and stays as it is now, the rest was "
                          f"put back", {**e.data, "typed_in": typed}, e.code) from None
        raise
