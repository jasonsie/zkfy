#!/usr/bin/env python3
"""The mechanical steps of the rm skill: one note leaves the vault, with every link to it, as one
commit pushed to the base branch. Nothing in the vault changes before the user's approve.

  deleted                            `deleted`: the notes the user deleted in the primary checkout and has
                                     not committed; `unfinished`: those a stopped landing committed, which
                                     `land NOTE` alone finishes
  plan NOTE [choices]                what the gate shows: each line that links NOTE and what it becomes, the
                                     images only NOTE shows, `ambiguous` links that could mean it, the
                                     commit's size, `problems` that would stop the landing, and a
                                     `fingerprint` of the whole change
  land NOTE [choices] --approved FINGERPRINT --message-file F [--allow-large REASON]
                                     after the user's approve: bring the base branch level with origin,
                                     refuse when the change is no longer the one approved, make it, commit
                                     it and push. A refused commit puts every file back. After a stop with
                                     `commits`, `land NOTE` goes on, in any session

The choices, each naming a link by its `id` in `plan`; a link with none gets the outcome `plan` shows:
  --drop ID              the line goes; a frontmatter field stays, empty
  --unlink ID            the line stays, with the link's words in its place
  --repoint ID OTHER     the link leads to the note OTHER; a heading OTHER lacks is left out, and
                         `repeats` says that the file links OTHER already
  --text ID LINE         LINE takes the line's place
  --images               the images only NOTE shows go too

NOTE is the exact vault-relative path, there or already deleted by the user. --vault is the primary
checkout, never inferred from the current folder. Each subcommand prints one JSON object on stdout; a stop
also prints its reason on stderr.

Exit codes: 0 ok · 1 usage, git or environment · 2 refused ("error" says why).
Python 3.9+: the standard library, checkout.py, knowledge.py and relink.py; git; agent-flow
(`agent-flow land`, through landing.py) when landing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
from urllib.parse import quote, unquote

PLUGIN = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(PLUGIN / folder) for folder in ("git", "tools/links", "scripts")]
import attempt  # noqa: E402  (whether a killed landing made its commit)
import checkout as C  # noqa: E402  (git, the note's path rules, the records' storage)
import landing  # noqa: E402  (the landing's git steps, which agent-flow does)
import proposals  # noqa: E402  (taking a killed landing's files out of the index)
from relink import leads_to, link_target, links_in, with_links  # noqa: E402  (where a note's links are)

K, Refused = C.K, C.Refused
RECORD = "refs/note-delete"  # refs/note-delete/<id>: the commit of a delete that is not on origin yet
NAVIGATION = re.compile(r"\s*(Before|Next):")


# --- the note -------------------------------------------------------------------------------------------

def spelled(root, value):
    """The note's path as the vault has it, for a note that may be gone already."""
    return C.note_path(root, K.Snapshot(root).scope, value)


def target(root, value):
    """(note, its bytes) of the committed note `value`, a map left out."""
    scope = K.Snapshot(root).scope
    note = spelled(root, value)
    if scope.is_map(note) or note in scope.files:
        raise Refused(f"{note} is a map, which the vault's scope policy names; delete it by hand")
    if C.status_of(root, note) == "??":
        raise Refused(f"{note} has not landed yet; discard it with the land skill")
    if not C.blob(root, "HEAD", note):
        raise Refused(f"no note at {note}")
    return note, held(root, note)


def held(root, path):
    """The bytes of a file git tracks, from HEAD once the user has deleted it."""
    return K.read_file(root, path) if K.safe_path(root, path).is_file() else C.head_bytes(root, path)


def cmd_deleted(root, args):
    scope = K.Snapshot(root).scope
    refs = C.out(root, "for-each-ref", "--format=%(refname)", RECORD).splitlines()
    runs = [C.read_tree(root, ref)[0]["note"] for ref in refs]

    def unfinished(note):
        try:
            settle(root, note)
            return bool(commits_of(root, note))
        except Refused:  # on another branch: `land` says what to do about it
            return True

    left = sorted(filter(unfinished, runs))  # first, since it may put a note back
    gone = C.git(root, "ls-files", "--deleted", "-z").stdout.decode("utf-8").split("\0")
    return {"deleted": sorted(path for path in gone if path and scope.eligible(path) and not scope.is_map(path)),
            "unfinished": left}


# --- the links to it ------------------------------------------------------------------------------------

def words(match):
    """What a reader sees of a link; an embedded note shows no words of its own."""
    if not match[0].endswith("]]"):
        return match[0][1:match[0].rindex("](")]
    name, _, alias = match[1].partition("|")
    if match[0].startswith("!"):
        return ""
    return alias or PurePosixPath(name.rstrip("\\").partition("#")[0].strip()).name.removesuffix(".md")


def link_name(corpus, note, other):
    """How a wiki link names `other` once `note` is gone: its filename, or its path when that is shared."""
    stem = PurePosixPath(other).stem
    return stem if corpus.names[stem.casefold()] - {note} == {other} else other.removesuffix(".md")


def pointed_at(corpus, note, other):
    """The text of a link to `note` once it leads to `other`; its alias or label stays."""
    headings = {K.anchor_slug(heading) for _, heading in corpus.notes[other].headings}

    def text(match):
        anchor = link_target(match).rstrip("\\").partition("#")[2]
        kept = anchor if K.anchor_slug(anchor) in headings else ""
        if not match[0].endswith("]]"):
            return f"{match[0][:match[0].rindex('](')]}]({quote(other)}{'#' + quote(kept) if kept else ''})"
        name, bar, alias = match[1].partition("|")
        escape = "\\" if name.endswith("\\") else ""  # a table cell's escaped pipe
        return (f"{match[0][:match[0].index('[[')]}[[{link_name(corpus, note, other)}{'#' + kept if kept else ''}"
                f"{escape}{bar}{alias}]]")
    return text


def usual_outcome(line, links, frontmatter, has_children):
    """drop for a line that is there only for the link, unlink for one that says more."""
    if frontmatter:
        return "drop" if NAVIGATION.match(line) or K.LIST.match(line) else "unlink"
    if has_children:
        return "unlink"
    if not with_links(line, links, lambda _: "").strip():
        return "drop"
    elsewhere = [m for pattern in (K.WIKI, K.MDLINK) for m in pattern.finditer(line) if not link_target(m).startswith("#")]
    return "drop" if K.LIST.match(line) and len(elsewhere) == 1 else "unlink"


def line_after(corpus, note, line, links, frontmatter, choice, value):
    """The line once `choice` is made; None when the line goes."""
    if choice == "text":
        return value
    if choice == "repoint":
        return with_links(line, links, pointed_at(corpus, note, value))
    if choice == "drop" and not (frontmatter and not K.LIST.match(line)):
        return None
    new = with_links(line, links, words if choice == "unlink" else lambda _: "")
    return new if new.strip() else None


def choices_of(root, corpus, note, args):
    """{link id: (choice, value)} as the command line gives them."""
    made = {}
    given = [(number, "drop", None) for number in args.drop] + [(number, "unlink", None) for number in args.unlink]
    given += [(number, "repoint", other) for number, other in args.repoint]
    given += [(number, "text", line) for number, line in args.text]
    for number, choice, value in given:
        if number in made:
            raise Refused(f"link {number} has more than one choice")
        if choice == "repoint":
            value = C.note_path(root, corpus.scope, value)
            if value == note:
                raise Refused(f"link {number}: {note} is being deleted")
            if value not in corpus.notes:
                raise Refused(f"link {number}: no note at {value}")
        if choice == "text" and re.search(r"[\r\n]", value):
            raise Refused(f"link {number}: --text takes one line")
        made[number] = (choice, value)
    return made


# --- the images only it shows ---------------------------------------------------------------------------

def mentions(root, name):
    """The files, drafts included, that hold the filename `name`, as typed or as a URL writes it; the
    catalogs and Obsidian's own settings do not show an image."""
    p = C.git(root, "grep", "--untracked", "-lzF", "-e", name, "-e", quote(name), check=False)
    if p.returncode > 1:
        raise C.GitError(f"git grep: {p.stderr.decode(errors='replace').strip()}")
    return {path for path in p.stdout.decode("utf-8").split("\0") if path and not path.startswith((".claude/", ".obsidian/"))}


def images_of(root, note, data):
    """The files git tracks that only `note` shows, each found by its filename as Obsidian does, and the
    assets.json of a clip's image folder once all its images are among them."""
    shown = {PurePosixPath(unquote(target.partition("|")[0].partition("#")[0])).name
             for target in re.findall(r"!\[\[([^\]\n]+)\]\]", data) + re.findall(r"!\[[^\]\n]*\]\(([^\s)]+)\)", data)}
    tracked = C.git(root, "ls-files", "-z").stdout.decode("utf-8").split("\0")
    found = []
    for name in sorted(shown):
        paths = [path for path in tracked if PurePosixPath(path).name == name]
        if len(paths) != 1 or PurePosixPath(name).suffix.lower() not in K.ASSETS:
            continue
        if mentions(root, name) <= {note, f"{PurePosixPath(paths[0]).parent}/assets.json"}:
            found += paths
    for folder in {PurePosixPath(path).parent for path in found}:
        listing, others = f"{folder}/assets.json", {p for p in tracked if PurePosixPath(p).parent == folder}
        if listing in others and others - {listing} <= set(found):
            found.append(listing)
    return sorted(found)


# --- the whole change -----------------------------------------------------------------------------------

def change_of(root, args):
    """(what the gate shows, {path: new bytes, or None when it goes}); nothing is written."""
    note, data = target(root, args.note)
    snapshot = K.Snapshot(root)
    before = K.Corpus(C.Proposed(snapshot, {note: data}))  # the note included when the user deleted it already
    choices, links, files = choices_of(root, before, note, args), [], {}
    for path in sorted(before.notes):
        found = [] if path == note else links_in(before, path, leads_to(note))
        if not found:
            continue
        lines = before.snapshot.read(path).decode("utf-8").splitlines(keepends=True)
        body = before.notes[path].lines[0][0] if before.notes[path].lines else len(lines) + 1
        for number, line, matches in found:
            below = lines[number] if number < len(lines) else ""
            indent = len(line) - len(line.lstrip())
            children = bool(K.LIST.match(line) and below.strip() and len(below) - len(below.lstrip()) > indent)
            choice, value = choices.pop(len(links) + 1, None) or (usual_outcome(line, matches, number < body, children), None)
            if choice == "repoint" and value == path:
                raise Refused(f"link {len(links) + 1} is in that note itself; it cannot lead to {value}")
            new = line_after(before, note, line, matches, number < body, choice, value)
            links.append({"id": len(links) + 1, "from": path, "line": number, "map": before.scope.is_map(path),
                          "outcome": choice, "old": line, "new": new,
                          "repeats": choice == "repoint" and bool(links_in(before, path, leads_to(value)))})
            lines[number - 1] = "" if new is None else new + lines[number - 1][len(line):]
        files[path] = "".join(lines).encode("utf-8")
    if choices:
        raise Refused(f"no link {', '.join(map(str, sorted(choices)))} to {note}; it has {len(links)}")
    images = images_of(root, note, data.decode("utf-8"))
    deletes = [note, *(images if args.images else [])]
    after = K.Corpus(C.Proposed(snapshot, {**files, note: None}))
    ambiguous = []
    for path in sorted(set(before.notes) - {note}):
        for _, _, matches in links_in(before, path, lambda status, hits: status == "ambiguous" and note in hits):
            for match in matches:
                status, hits = after.resolve(link_target(match), path)
                ambiguous.append({"from": path, "link": link_target(match), "then": hits[0] if status == "ok" else None})
    known = {K.issue_key(issue) for issue in before.issues()}
    broken = [f"{issue['path']}: {issue['rule']} {issue['detail']}" for issue in after.issues() if K.issue_key(issue) not in known]
    old = {path: held(root, path) for path in [*files, *deletes]}
    lines = sum(C.changed_lines(old[path], new) for path, new in files.items())
    lines += sum(0 if b"\0" in old[path] else len(old[path].splitlines()) for path in deletes)
    files.update(dict.fromkeys(deletes))
    print_of = [[path, C.sha256(old[path]), None if new is None else C.sha256(new)] for path, new in sorted(files.items())]
    shown = {"note": note, "profile": C.profile_of(before.scope, before.notes[note]), "links": links, "images": images,
             "ambiguous": ambiguous, "deletes": deletes, "edits": sorted(set(files) - set(deletes)),
             "lines": lines, "limit": C.COMMIT_LINE_LIMIT, "over_limit": lines > C.COMMIT_LINE_LIMIT,
             "fingerprint": C.sha256(json.dumps(print_of).encode("utf-8")),
             "problems": [*unkept(root, note, files), *broken]}
    return shown, files


def unkept(root, note, files):
    """The uncommitted work a delete would meet: in the files it touches, where git could not bring it back,
    and in a file whose committed version still links the note, which the commit would leave as it is."""
    found = []
    if C.read_snapshot(root, note)[0] is not None:
        found.append(f"an update of {note} is under way; land or stop it first (the mv skill)")
    for path in sorted(files):
        gone_already = files[path] is None and not K.safe_path(root, path).exists()
        if C.status_of(root, path) and not gone_already:
            found.append(f"{path} has uncommitted edits; land or undo them first")
    differing = C.git(root, "diff", "--name-only", "--no-renames", "-z", "HEAD").stdout.decode("utf-8").split("\0")
    if set(differing) - {"", *files}:
        head = K.Corpus(K.Snapshot(root, "head"))
        found += [f"{path} has an uncommitted edit that took out a link to {note}; land or undo it first"
                  for path in sorted(set(differing) & set(head.notes) - set(files)) if links_in(head, path, leads_to(note))]
    return found


def cmd_plan(root, args):
    settle(root, spelled(root, args.note))
    made = commits_of(root, spelled(root, args.note))
    if made:
        raise Refused(f"{args.note} is committed already ({made[0][:7]}); land it again to finish")
    shown, files = change_of(root, args)
    ahead = landing.plan(root, sorted(files))
    return {**shown, "base": ahead["base"], "problems": [*shown["problems"], *ahead["problems"]]}


# --- the landing ----------------------------------------------------------------------------------------

def record_ref(note):
    return f"{RECORD}/{hashlib.sha1(note.encode('utf-8')).hexdigest()[:16]}"


def commits_of(root, note):
    """The commit a stopped or killed landing of this delete left on the base branch."""
    manifest = C.read_tree(root, record_ref(note))[0] or {}
    if manifest.get("attempt"):
        try:
            made = attempt.find(root, manifest["attempt"])
        except attempt.Elsewhere:  # another commit holds the delete: nothing of this run is left to push
            made = None
        return [made] if made else []
    return [attempt.followed(root, commit) for commit in (manifest.get("landing") or {}).get("commits", [])]


def record(root, note, commits=(), tried=None, gone=()):
    """`gone`: the files the user had deleted before the landing."""
    C.write_tree(root, record_ref(note), {"note": note, "landing": {"commits": list(commits)}, "attempt": tried,
                                          "gone": list(gone)}, {})


def settle(root, note, locked=False):
    """Undo a landing that was killed before its commit: every file it changed is as HEAD has it again, since a
    delete starts from committed files only. A file that changed since stays."""
    if not (C.read_tree(root, record_ref(note))[0] or {}).get("attempt"):
        return
    if not locked:
        with landing.one_at_a_time(root):
            return settle(root, note, locked=True)
    manifest = C.read_tree(root, record_ref(note))[0] or {}
    try:
        if not manifest.get("attempt") or attempt.find(root, manifest["attempt"]):
            return
        paths = manifest["attempt"]["paths"]
        undo = [path for path, blob in paths.items() if path not in manifest["gone"] and blob
                == attempt.blob_of(root, path, proposals.on_disk(root, path)) != attempt.blob_at(root, "HEAD", path)]
        if undo:  # git writes them, so a folder that went and a filtered file come back right
            C.git(root, "checkout", "-q", "HEAD", "--", *undo)
        proposals.unstage(root, paths)
    except attempt.Elsewhere:
        pass  # the user committed some of it: the rest is theirs to commit or undo
    C.git(root, "update-ref", "-d", record_ref(note))


def make(root, files):
    """Write and delete `files`; returns what puts every one of them back."""
    originals = {}
    for path in files:
        place = K.safe_path(root, path)
        originals[place] = (place.read_bytes(), place.stat().st_mode) if place.is_file() else None

    def put_back():
        for place, was in originals.items():
            if was and not (place.is_file() and place.read_bytes() == was[0]):
                place.parent.mkdir(parents=True, exist_ok=True)
                place.write_bytes(was[0])
                place.chmod(was[1])

    try:
        for path, new in files.items():
            place = K.safe_path(root, path)
            if new is not None:
                C.write_atomic(place, new)
            elif originals[place]:
                place.unlink()
                if not path.endswith(".md") and not any(place.parent.iterdir()):
                    place.parent.rmdir()  # a clip's image folder, once empty
    except BaseException:
        put_back()
        raise
    return put_back


def cmd_land(root, args):
    with landing.one_at_a_time(root):
        return land(root, args)


def land(root, args):
    note = spelled(root, args.note)
    settle(root, note, locked=True)
    commits = commits_of(root, note)
    if not commits:
        if not (args.approved and args.message_file):
            raise Refused("--approved and --message-file are needed: this delete has no commit yet")
        message = Path(args.message_file).resolve(strict=True)
        landing.step(root, "sync")
        shown, files = change_of(root, args)
        if shown["problems"]:
            raise Refused(shown["problems"][0], {"plan": shown})
        if shown["fingerprint"] != args.approved:
            raise Refused(f"deleting {note} is not what was approved any more: the note or a link to it changed; "
                          f"show the gate again", {"plan": shown})
        tried = attempt.mark(root, files)
        record(root, note, tried=tried, gone=[path for path in files if not K.safe_path(root, path).exists()])
        put_back = make(root, files)
        try:
            commits = [landing.commit(root, sorted(files), message, (), args.allow_large)]
        except BaseException as e:
            made = getattr(e, "data", {}).get("commits")
            if made:
                record(root, note, made)
                raise
            try:  # HEAD may have moved by a commit of the user's, which is not this delete
                made = attempt.find(root, tried)
            except attempt.Elsewhere:
                made = None
            else:
                if not made:
                    put_back()
            if not made:
                C.git(root, "update-ref", "-d", record_ref(note))
            raise
        record(root, note, commits)
    try:
        landed = landing.push(root, commits, "--direct")
    except Refused as e:
        record(root, note, e.data.get("commits") or commits)  # a push that put it on a moved base gave it a new id
        raise
    C.git(root, "update-ref", "-d", record_ref(note))
    return {"note": note, **{key: landed[key] for key in ("base", "commits", "rebased", "level")}}


# --- the command line -----------------------------------------------------------------------------------

COMMANDS = {"deleted": cmd_deleted, "plan": cmd_plan, "land": cmd_land}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vault", required=True, help="the vault's primary checkout; never inferred from cwd")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("deleted", help="the notes deleted in the primary checkout and not committed")
    for name in ("plan", "land"):
        command = sub.add_parser(name)
        command.add_argument("note", help="the note's exact vault-relative path")
        for choice in ("--drop", "--unlink"):
            command.add_argument(choice, action="append", type=int, default=[], metavar="ID")
        for choice, value in (("--repoint", "OTHER"), ("--text", "LINE")):
            command.add_argument(choice, nargs=2, action="append", default=[], metavar=("ID", value))
        command.add_argument("--images", action="store_true", help="delete the images only this note shows")
    command.add_argument("--approved", metavar="FINGERPRINT", help="the plan the user approved")
    command.add_argument("--message-file", help="the commit's message")
    command.add_argument("--allow-large", metavar="REASON", help="the user's go for a commit over the size limit")
    args = parser.parse_args(argv)
    try:
        for choice in ("repoint", "text"):
            pairs = getattr(args, choice, [])
            if not all(number.isdigit() for number, _ in pairs):
                parser.error(f"--{choice} takes a link's id first")
            setattr(args, choice, [(int(number), value) for number, value in pairs])
        code, result = 0, COMMANDS[args.command](C.primary(args.vault), args)
    except Refused as e:
        code, result = e.code, {**e.data, "error": e.reason}
    except (K.KnowledgeError, C.GitError, OSError) as e:
        code, result = 1, {"error": str(e)}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    if code:
        print(f"rm.py {args.command}: {result['error']}", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
