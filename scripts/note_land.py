#!/usr/bin/env python3
"""The mechanical steps of the note-land skill: a new note stays in the vault's primary checkout as
uncommitted files, where the user's editor shows it, until the user approves or discards it.

  open SLUG                      start a run: an empty run record under refs/note-land/SLUG
  track SLUG PATH ... [--note | --user-file]
                                 record files the run created, as they are now (again after a revision);
                                 a folder stands for every file under it; --note marks the one path as
                                 the run's note; --user-file marks files the user put there (a source
                                 dropped into raw/): they land with the note and no discard deletes them
                                 unless --only names them
  forget SLUG PATH ...           drop files from the record and leave them where they are; a folder stands
                                 for the recorded files under it, here and in discard
  pending                        every run not yet landed or discarded: its note, its stage, and each
                                 file as same, changed (since it was last tracked) or missing
  propose SLUG --file JSON       replace the run's proposed edits of existing notes: a list of {path, kind
                                 (backlink or map), text (one line), and heading (append to that section)
                                 or after (insert below that exact line)}. Nothing is written to the notes
  plan SLUG ...                  what the review gate shows: each file's state and lines, each proposal and
                                 whether its place was found, the commit's size against the 300-line limit,
                                 the branch a landing would push, the base branch against origin's, and
                                 `problems`: every reason a landing would stop
  discard SLUG [--only PATH ... | --keep PATH ...] [--force]
                                 delete the run's files and drop its record; --only deletes just those and
                                 keeps the run open, --keep leaves those in the vault. A file changed since
                                 it was last tracked needs --force
  land --run SLUG MESSAGE-FILE [--run ...] [--edits SLUG IDS] [--seen SLUG SHA256] [--title T]
       --body-file F [--allow-large REASON] [--reviewer LOGIN]
                                 after the user's approve: bring the base branch level with origin, write
                                 the ticked proposals (IDS: all, none, or 1,3), commit each run's files as
                                 one commit, push the commits through a pull request that is reviewed,
                                 tagged and merged at once, and drop the records. Several --run land as
                                 one pull request. One landing runs at a time in a vault; a second is
                                 refused until the first ends. After a stop with `commits`, the same
                                 command goes on

A run is one note being made. Its record lists the files it created and keeps each as the agent last
wrote it, in a tree under the ref, so it outlives the session and git never prunes it.

--vault is the primary checkout, never inferred from the current folder. Each subcommand prints one
JSON object on stdout; a stop also prints its reason on stderr.

Exit codes: 0 ok · 1 usage, git or environment · 2 refused ("error" says why; a land refused after a
commit says what it left: "commits", "branch", "pr").
Python 3.9+: the standard library, note_update.py (git and record storage) and knowledge.py; git; when
landing, agent-flow (`agent-flow land`, through landing.py) and gh, which agent-flow calls.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import note_update as NU  # noqa: E402  (same folder: git and the record's storage)
import landing  # noqa: E402  (same folder: the landing's git steps, which agent-flow does)

K, Refused = NU.K, NU.Refused
RECORD = "refs/note-land"  # refs/note-land/<slug>: a tree holding the run's manifest and its files' blobs
SLUG = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
SLUG_MAX = 40
NEVER_OWNED = (".git", ".claude")  # the repo's own records and its generated catalogs


# --- the run record -----------------------------------------------------------------------------------

def record_ref(slug):
    if not SLUG.fullmatch(slug) or len(slug) > SLUG_MAX:
        raise Refused(f"{slug!r} is not a run name: lowercase letters, digits and single hyphens, "
                      f"{SLUG_MAX} characters at most")
    return f"{RECORD}/{slug}"


def read_run(root, slug):
    """(manifest, {entry: blob id}) of a pending run. The manifest is {slug, opened, note, files:
    {path: {entry, sha256, user?}}, proposals, landing}."""
    manifest, entries = NU.read_tree(root, record_ref(slug))
    if manifest is None:
        raise Refused(f"no run named {slug} is pending")
    return manifest, entries


def write_run(root, manifest, entries):
    NU.write_tree(root, record_ref(manifest["slug"]), manifest, entries)


def runs(root):
    """Every pending run's name."""
    refs = NU.out(root, "for-each-ref", "--format=%(refname)", RECORD).splitlines()
    return [ref[len(RECORD) + 1:] for ref in refs]


def entry_of(path):
    return "file-" + hashlib.sha1(path.encode("utf-8")).hexdigest()[:16]


def created_paths(root, value):
    """`value` as the vault-relative paths of files this run may own: there, and unknown to git. A
    folder gives every file under it."""
    path = NU.vault_relative(root, value)
    if path.split("/")[0] in NEVER_OWNED:
        raise Refused(f"{path} is the repo's own; a run never owns it")
    target = K.safe_path(root, path)
    found = sorted(f.relative_to(root).as_posix() for f in target.rglob("*") if f.is_file()) if target.is_dir() \
        else [path] if target.is_file() else []
    if not found:
        raise Refused(f"no file at {path}")
    for name in found:
        if NU.git(root, "ls-files", "--error-unmatch", "--", name, check=False).returncode == 0:
            raise Refused(f"git already tracks {name}; a run owns only the files it created")
    return found


def recorded(root, manifest, values):
    """The record's files that `values` name: a file itself, or every one under a folder."""
    found = []
    for value in values:
        path = NU.vault_relative(root, value)
        under = [name for name in sorted(manifest["files"]) if name == path or name.startswith(path.rstrip("/") + "/")]
        if not under:
            raise Refused(f"{path} is not in the run's record")
        found += under
    return list(dict.fromkeys(found))


def state_of(root, path, entry):
    """A recorded file now: same as it was last tracked, changed, or missing."""
    target = K.safe_path(root, path)
    if not target.is_file():
        return "missing"
    return "same" if NU.sha256(target.read_bytes()) == entry["sha256"] else "changed"


def stage_of(progress):
    for key, stage in (("pr", "pr open"), ("branch", "pushed"), ("commit", "committed")):
        if progress.get(key):
            return stage
    return "drafted"


def drop(manifest, entries, paths):
    for path in paths:
        entries.pop(manifest["files"].pop(path)["entry"], None)
    if manifest["note"] in paths:
        manifest["note"] = None


def cmd_open(root, args):
    ref = record_ref(args.slug)
    if NU.read_tree(root, ref)[0] is not None:
        raise Refused(f"a run named {args.slug} is pending already: land it, discard it, or pick another name")
    manifest = {"slug": args.slug, "opened": int(time.time()), "note": None, "files": {}, "proposals": [],
                "landing": {}}
    write_run(root, manifest, {})
    return {"slug": args.slug, "ref": ref}


def cmd_track(root, args):
    manifest, entries = read_run(root, args.slug)
    if manifest["landing"].get("commit"):
        raise Refused(f"{args.slug} is committed already; finish its landing")
    paths = list(dict.fromkeys(path for value in args.paths for path in created_paths(root, value)))
    if args.note and len(paths) != 1:
        raise Refused("--note marks one file: the run's note")
    for other in runs(root):
        taken = set(paths) & set(read_run(root, other)[0]["files"]) if other != args.slug else ()
        if taken:
            raise Refused(f"{sorted(taken)[0]} belongs to the pending run {other}")
    for path in paths:
        data = K.read_file(root, path)
        entries[entry_of(path)] = NU.keep_bytes(root, data)
        user = args.user_file or manifest["files"].get(path, {}).get("user", False)
        manifest["files"][path] = {"entry": entry_of(path), "sha256": NU.sha256(data), **({"user": True} if user else {})}
    if args.note:
        manifest["note"] = paths[0]
    write_run(root, manifest, entries)
    return {"slug": args.slug, "tracked": paths, "note": manifest["note"]}


def cmd_forget(root, args):
    manifest, entries = read_run(root, args.slug)
    paths = recorded(root, manifest, args.paths)
    drop(manifest, entries, paths)
    write_run(root, manifest, entries)
    return {"slug": args.slug, "forgotten": paths, "note": manifest["note"]}


def summary(root, slug):
    manifest, _ = read_run(root, slug)
    progress = manifest["landing"]
    return {"slug": slug, "note": manifest["note"], "opened": manifest["opened"], "stage": stage_of(progress),
            "files": {path: state_of(root, path, entry) for path, entry in sorted(manifest["files"].items())},
            **{key: progress[key] for key in ("branch", "pr") if progress.get(key)}}


def cmd_pending(root, args):
    return {"runs": [summary(root, slug) for slug in runs(root)]}


# --- proposals: edits of existing notes, written only at landing ----------------------------------------

KINDS = ("backlink", "map")
HEADING = re.compile(r"#{1,6} ")


def proposal_of(root, raw, number):
    raw = raw if isinstance(raw, dict) else {}
    anchors = [key for key in ("heading", "after") if raw.get(key)]
    text = raw.get("text")
    if raw.get("kind") not in KINDS or not isinstance(text, str) or not text.strip() or "\n" in text \
            or len(anchors) != 1:
        raise Refused(f"proposal {number} needs a kind (backlink or map), a one-line text, and either "
                      f"heading or after")
    path = NU.vault_relative(root, str(raw.get("path") or ""))
    if NU.git(root, "ls-files", "--error-unmatch", "--", path, check=False).returncode:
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


def placed(root, proposal):
    """A proposal against its file now: ready, present (the line is there already), or why it cannot go in."""
    try:
        lines = K.read_file(root, proposal["path"]).decode("utf-8").split("\n")
        return "present" if locate(lines, proposal) is None else "ready"
    except (Refused, OSError, UnicodeDecodeError) as e:
        return getattr(e, "reason", None) or str(e)


def uncommitted(manifest):
    commit = manifest["landing"].get("commit")
    if commit:
        raise Refused(f"{manifest['slug']} is committed already ({commit[:7]}); finish its landing")


def cmd_propose(root, args):
    manifest, entries = read_run(root, args.slug)
    uncommitted(manifest)
    try:
        raw = json.loads(Path(args.file).read_text(encoding="utf-8"))
    except ValueError as e:
        raise Refused(f"{args.file} is not JSON: {e}") from None
    if not isinstance(raw, list):
        raise Refused(f"{args.file} must hold a list of proposals")
    manifest["proposals"] = [proposal_of(root, item, number) for number, item in enumerate(raw, 1)]
    write_run(root, manifest, entries)
    return {"slug": args.slug, "proposals": [{**p, "anchor": placed(root, p)} for p in manifest["proposals"]]}


# --- the review gate's data, and discard --------------------------------------------------------------

def lines_of(data):
    """What the small-commits check counts for a new file: its lines; a binary counts nothing."""
    return 0 if b"\0" in data else len(data.splitlines())


def cmd_plan(root, args):
    found = []
    for slug in dict.fromkeys(args.slugs):
        manifest, _ = read_run(root, slug)
        files = {}
        for path, entry in sorted(manifest["files"].items()):
            state = state_of(root, path, entry)
            files[path] = {"state": state, "lines": 0 if state == "missing" else lines_of(K.read_file(root, path))}
        note = manifest["note"]
        total = sum(f["lines"] for f in files.values()) + len(manifest["proposals"])
        found.append({"slug": slug, "note": note, "stage": stage_of(manifest["landing"]), "files": files,
                      "note_sha256": NU.sha256(K.read_file(root, note)) if note and files[note]["state"] != "missing"
                      else None,
                      "proposals": [{**p, "anchor": placed(root, p)} for p in manifest["proposals"]],
                      "lines": total, "limit": NU.COMMIT_LINE_LIMIT, "over_limit": total > NU.COMMIT_LINE_LIMIT})
    progress = [read_run(root, run["slug"])[0]["landing"] for run in found]
    paths = [path for run in found for path, file in run["files"].items() if file["state"] != "missing"]
    paths += [proposal["path"] for run in found for proposal in run["proposals"]]
    return {"runs": found, **landing.plan(root, paths, own=[p["commit"] for p in progress if p.get("commit")],
                                          branch=branch_name([run["slug"] for run in found], progress))}


def cmd_discard(root, args):
    manifest, entries = read_run(root, args.slug)
    uncommitted(manifest)
    named = recorded(root, manifest, args.only or args.keep or ())
    doomed = named if args.only else sorted(path for path, entry in manifest["files"].items()
                                            if path not in named and not entry.get("user"))
    changed = [path for path in doomed if state_of(root, path, manifest["files"][path]) == "changed"]
    if changed and not args.force:
        now, was = K.read_file(root, changed[0]), NU.kept(root, entries, manifest["files"][changed[0]]["entry"])
        raise Refused(f"{changed[0]} changed after it was last tracked; deleting it would drop that change. "
                      f"Nothing was deleted",
                      {"changed": changed, "difference": NU.difference(was, now, "last tracked", changed[0])})
    deleted = []
    for path in doomed:
        target = K.safe_path(root, path)
        if target.is_file():
            target.unlink()
            deleted.append(path)
    left = sorted(set(manifest["files"]) - set(doomed))
    closed = not (args.only and left)
    if closed:
        NU.git(root, "update-ref", "-d", record_ref(args.slug))
    else:
        drop(manifest, entries, doomed)
        write_run(root, manifest, entries)
    folders = {K.safe_path(root, path).parent for path in deleted}
    return {"slug": args.slug, "deleted": deleted, "left": left, "closed": closed,  # folders are the user's to remove
            "empty_folders": sorted(f.relative_to(root).as_posix() for f in folders if not any(f.iterdir()))}


# --- landing: one commit per run, a pull request, merged at once --------------------------------------

def ready(root, manifest, entries, seen):
    """Refuse a run whose files are not what the user approved at the gate."""
    slug, note = manifest["slug"], manifest["note"]
    if not note:
        raise Refused(f"{slug} has no note; track it with --note")
    for path, entry in sorted(manifest["files"].items()):
        state = state_of(root, path, entry)
        if state == "missing":
            raise Refused(f"{path} of {slug} is gone; put it back or forget it")
        if state == "changed" and path != note:
            raise Refused(f"{path} changed after it was last tracked; track it again if the change is meant")
    now = K.read_file(root, note)
    if NU.sha256(now) not in (manifest["files"][note]["sha256"], seen):
        was = NU.kept(root, entries, manifest["files"][note]["entry"])
        raise Refused(f"{note} changed after the agent's last write; show the change and ask again",
                      {"changed_since_agent": True, "slug": slug, "sha256": NU.sha256(now),
                       "difference": NU.difference(was, now, "agent's last write", note)})


def chosen(manifest, spec):
    """The proposals the user ticked: `all`, `none`, or ids as 1,3."""
    known = {p["id"]: p for p in manifest["proposals"]}
    if spec in (None, "none"):
        return []
    if spec == "all":
        return list(known.values())
    ids = [int(x) for x in spec.split(",") if x.strip().isdigit()]
    if not ids or len(ids) != len(spec.split(",")) or any(i not in known for i in ids):
        raise Refused(f"--edits {manifest['slug']} {spec}: ids are all, none, or numbers among {sorted(known)}")
    return [known[i] for i in dict.fromkeys(ids)]


def with_edits(root, proposals):
    """{path: (bytes now, bytes with the ticked lines in)}; nothing is written."""
    changed = {}
    for proposal in proposals:
        path = proposal["path"]
        if path not in changed and NU.out(root, "status", "--porcelain", "--", path):
            raise Refused(f"{path} has uncommitted changes, which proposal {proposal['id']} would carry into "
                          f"the commit; commit or restore them, or leave the proposal out")
        first, current = changed.get(path) or (K.read_file(root, path),) * 2
        lines = current.decode("utf-8").split("\n")
        at = locate(lines, proposal)
        if at is not None:
            lines.insert(at, proposal["text"])
            changed[path] = (first, "\n".join(lines).encode("utf-8"))
    return changed


def commit_run(root, manifest, entries, edits, message, own, allow_large):
    """One commit: the run's files and the ticked edits. A refusal puts the edited notes back."""
    changed, before = with_edits(root, edits), NU.out(root, "rev-parse", "HEAD")
    try:
        for path, (_, new) in changed.items():
            NU.write_atomic(K.safe_path(root, path), new)
        commit = landing.commit(root, sorted(set(manifest["files"]) | set(changed)), message, own, allow_large)
    except BaseException:
        if NU.out(root, "rev-parse", "HEAD") == before:
            for path, (old, _) in changed.items():
                NU.write_atomic(K.safe_path(root, path), old)
        raise
    manifest["landing"].update(commit=commit, edits=[p["id"] for p in edits])
    write_run(root, manifest, entries)


def branch_name(slugs, progress):
    """The branch to push: the one a stopped landing pushed already, else named for the run. agent-flow
    dates a name origin holds for something else."""
    pushed = next((p["branch"] for p in progress if p.get("branch")), None)
    return pushed or (f"docs/note-{slugs[0]}" if len(slugs) == 1 else f"docs/notes-{slugs[0]}-and-{len(slugs) - 1}-more")


def cmd_land(root, args):
    with landing.one_at_a_time(root):
        return land(root, args)


def land(root, args):
    slugs = [slug for slug, _ in args.run]
    if len(set(slugs)) != len(slugs):
        raise Refused("a run is named twice")
    messages = {slug: Path(file).resolve(strict=True) for slug, file in args.run}
    edits, seen = dict(args.edits or ()), dict(args.seen or ())
    loaded = {slug: read_run(root, slug) for slug in slugs}
    progress = {slug: manifest["landing"] for slug, (manifest, _) in loaded.items()}
    todo = [slug for slug in slugs if not progress[slug].get("commit")]
    history = NU.out(root, "rev-list", "--reverse", "HEAD").split() if len(todo) < len(slugs) else []
    order = sorted(set(slugs) - set(todo), key=lambda slug: history.index(progress[slug]["commit"]))
    if not order:  # the proposals go into the notes as origin has them; later, the push catches up with it
        landing.step(root, "sync")
    ticked = {slug: chosen(loaded[slug][0], edits.get(slug)) for slug in todo}
    for slug in todo:
        ready(root, *loaded[slug], seen.get(slug))
        with_edits(root, ticked[slug])
    for slug in todo:
        commit_run(root, *loaded[slug], ticked[slug], messages[slug], [progress[s]["commit"] for s in order], args.allow_large)
        order.append(slug)

    def record(found):
        for slug, commit in zip(order, found["commits"]):
            progress[slug].update(commit=commit, **{key: found[key] for key in ("branch", "pr") if found.get(key)})
            write_run(root, *loaded[slug])

    ending = ["--pr", branch_name(slugs, progress.values())]
    if args.body_file:
        title = args.title or messages[slugs[0]].read_text(encoding="utf-8").strip().splitlines()[0]
        ending += ["--title", title, "--body-file", Path(args.body_file).resolve(strict=True)]
    if args.reviewer:
        ending += ["--reviewer", args.reviewer]
    try:
        landed = landing.push(root, [progress[slug]["commit"] for slug in order], *ending)
    except Refused as e:
        if e.data.get("commits"):
            record(e.data)
        raise
    for slug in slugs:
        NU.git(root, "update-ref", "-d", record_ref(slug))
    return {"runs": order, **landed}


# --- the command line ---------------------------------------------------------------------------------

COMMANDS = {"open": cmd_open, "track": cmd_track, "forget": cmd_forget, "pending": cmd_pending,
            "propose": cmd_propose, "plan": cmd_plan, "discard": cmd_discard, "land": cmd_land}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vault", required=True, help="the vault's primary checkout; never inferred from cwd")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("open").add_argument("slug", help="the run's name: kebab-case, 40 characters at most")
    track = sub.add_parser("track")
    track.add_argument("slug")
    track.add_argument("paths", nargs="+", help="files the run created, vault-relative or absolute")
    kind = track.add_mutually_exclusive_group()
    kind.add_argument("--note", action="store_true", help="the one path is the run's note")
    kind.add_argument("--user-file", action="store_true", help="the user's own files: landed, never discarded")
    forget = sub.add_parser("forget")
    forget.add_argument("slug")
    forget.add_argument("paths", nargs="+")
    sub.add_parser("pending")
    propose = sub.add_parser("propose")
    propose.add_argument("slug")
    propose.add_argument("--file", required=True, help="a JSON list of proposals")
    sub.add_parser("plan").add_argument("slugs", nargs="+", metavar="slug")
    discard = sub.add_parser("discard")
    discard.add_argument("slug")
    which = discard.add_mutually_exclusive_group()
    which.add_argument("--only", nargs="+", metavar="PATH", help="delete just these; the run stays open")
    which.add_argument("--keep", nargs="+", metavar="PATH", help="delete the rest; these stay in the vault")
    discard.add_argument("--force", action="store_true", help="delete a file changed since it was last tracked")
    land = sub.add_parser("land")
    land.add_argument("--run", nargs=2, action="append", required=True, metavar=("SLUG", "MESSAGE-FILE"),
                      help="a run and its commit message; repeat to land several as one pull request")
    land.add_argument("--edits", nargs=2, action="append", metavar=("SLUG", "IDS"),
                      help="the proposals the user ticked for a run: all, none (the default), or 1,3")
    land.add_argument("--seen", nargs=2, action="append", metavar=("SLUG", "SHA256"),
                      help="the note as the user saw it at the gate, when it changed after the agent's last write")
    land.add_argument("--title", help="the pull request's title; the first run's subject by default")
    land.add_argument("--body-file", help="the pull request's body")
    land.add_argument("--allow-large", metavar="REASON", help="the user's go for a commit over the size limit")
    land.add_argument("--reviewer", metavar="LOGIN", help="the GitHub login that approves; agent-flow keeps it")
    args = parser.parse_args(argv)
    try:
        root = NU.primary(args.vault)
        code, result = 0, COMMANDS[args.command](root, args)
    except Refused as e:
        code, result = e.code, {**e.data, "error": e.reason}
    except (K.KnowledgeError, NU.GitError, OSError) as e:
        code, result = 1, {"error": str(e)}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    if code:
        print(f"note_land {args.command}: {result['error']}", file=sys.stderr)
        if result.get("difference"):
            sys.stderr.write(result["difference"])
    return code


if __name__ == "__main__":
    sys.exit(main())
