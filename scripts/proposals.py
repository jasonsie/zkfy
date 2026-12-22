"""Lines a run would add to existing notes: kept as text, shown at the review gate as tick boxes, and
written only when the run lands with the ones the user ticked.

A proposal is {id, path, kind (backlink or map), text (one line)} and its place: `heading` appends to that
section, `after` inserts below that exact line.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checkout as C  # noqa: E402  (same folder: git, paths, atomic writes)
import landing  # noqa: E402  (same folder: the commit, which agent-flow makes)

K, Refused = C.K, C.Refused
KINDS = ("backlink", "map")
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
    anchors = [key for key in ("heading", "after") if raw.get(key)]
    text = raw.get("text")
    if raw.get("kind") not in KINDS or not isinstance(text, str) or not text.strip() or "\n" in text \
            or len(anchors) != 1:
        raise Refused(f"proposal {number} needs a kind (backlink or map), a one-line text, and either "
                      f"heading or after")
    path = C.vault_relative(root, str(raw.get("path") or ""))
    if C.git(root, "ls-files", "--error-unmatch", "--", path, check=False).returncode:
        raise Refused(f"proposal {number}: {path} is not a file git tracks; a proposal edits an existing note")
    return {"id": number, "path": path, "kind": raw["kind"], "text": text, anchors[0]: raw[anchors[0]]}


def locate(lines, proposal):
    """The index in `lines` where the proposal's text goes, or None when the line is there already."""
    if proposal["text"] in lines:
        return None
    anchor = proposal.get("after") or proposal["heading"]
    found = [i for i, line in enumerate(lines) if line == anchor]
    if len(found) != 1:
        raise Refused(f"proposal {proposal['id']}: {proposal['path']} holds the line {anchor!r} "
                      f"{len(found)} times, not once")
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


def with_edits(root, ticked):
    """{path: (bytes now, bytes with the ticked lines in)}; nothing is written."""
    changed = {}
    for proposal in ticked:
        path = proposal["path"]
        if path not in changed and C.status_of(root, path):
            raise Refused(f"{path} has uncommitted changes, which proposal {proposal['id']} would carry into "
                          f"the commit; commit or restore them, or leave the proposal out")
        first, current = changed.get(path) or (K.read_file(root, path),) * 2
        lines = current.decode("utf-8").split("\n")
        at = locate(lines, proposal)
        if at is not None:
            lines.insert(at, proposal["text"])
            changed[path] = (first, "\n".join(lines).encode("utf-8"))
    return changed


def commit(root, paths, ticked, message, own, allow_large):
    """One commit: the run's `paths` and the ticked lines. A refusal puts the edited notes back."""
    changed, before = with_edits(root, ticked), C.out(root, "rev-parse", "HEAD")
    try:
        for path, (_, new) in changed.items():
            C.write_atomic(K.safe_path(root, path), new)
        return landing.commit(root, sorted({*paths, *changed}), message, own, allow_large)
    except BaseException:
        if C.out(root, "rev-parse", "HEAD") == before:
            for path, (old, _) in changed.items():
                C.write_atomic(K.safe_path(root, path), old)
        raise
