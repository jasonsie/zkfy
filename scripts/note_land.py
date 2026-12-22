#!/usr/bin/env python3
"""The mechanical steps of the note-land skill: a new note stays in the vault's primary checkout as
uncommitted files, where the user's editor shows it, until the user approves or discards it.

  open SLUG                      start a run: an empty run record under refs/note-land/SLUG
  track SLUG PATH ... [--note]   record files the run created, as they are now (again after a revision);
                                 --note marks the one path as the run's note
  forget SLUG PATH ...           drop files from the record and leave them where they are
  pending                        every run not yet landed or discarded: its note, its stage, and each
                                 file as same, changed (since it was last tracked) or missing

A run is one note being made. Its record lists the files it created and keeps each as the agent last
wrote it, in a tree under the ref, so it outlives the session and git never prunes it.

--vault is the primary checkout, never inferred from the current folder. Each subcommand prints one
JSON object on stdout; a stop also prints its reason on stderr.

Exit codes: 0 ok · 1 usage, git or environment · 2 refused ("error" says why).
Python 3.9+: the standard library, note_update.py (git and record storage) and knowledge.py; git.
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
import note_update as NU  # noqa: E402  (same folder: git, the record's storage, the landing steps)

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
    {path: {entry, sha256}}, proposals, landing}."""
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


def created_path(root, value):
    """`value` as the vault-relative path of a file this run may own: there, and unknown to git."""
    path = NU.vault_relative(root, value)
    if path.split("/")[0] in NEVER_OWNED:
        raise Refused(f"{path} is the repo's own; a run never owns it")
    if not K.safe_path(root, path).is_file():
        raise Refused(f"no file at {path}")
    if NU.git(root, "ls-files", "--error-unmatch", "--", path, check=False).returncode == 0:
        raise Refused(f"git already tracks {path}; a run owns only the files it created")
    return path


def state_of(root, path, entry):
    """A recorded file now: same as it was last tracked, changed, or missing."""
    target = K.safe_path(root, path)
    if not target.is_file():
        return "missing"
    return "same" if NU.sha256(target.read_bytes()) == entry["sha256"] else "changed"


def stage_of(landing):
    for key, stage in (("pr", "pr open"), ("pushed", "pushed"), ("commit", "committed")):
        if landing.get(key):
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
    paths = list(dict.fromkeys(created_path(root, value) for value in args.paths))
    if args.note and len(paths) != 1:
        raise Refused("--note marks one file: the run's note")
    for other in runs(root):
        taken = set(paths) & set(read_run(root, other)[0]["files"]) if other != args.slug else ()
        if taken:
            raise Refused(f"{sorted(taken)[0]} belongs to the pending run {other}")
    for path in paths:
        data = K.read_file(root, path)
        entries[entry_of(path)] = NU.keep_bytes(root, data)
        manifest["files"][path] = {"entry": entry_of(path), "sha256": NU.sha256(data)}
    if args.note:
        manifest["note"] = paths[0]
    write_run(root, manifest, entries)
    return {"slug": args.slug, "tracked": paths, "note": manifest["note"]}


def cmd_forget(root, args):
    manifest, entries = read_run(root, args.slug)
    paths = list(dict.fromkeys(NU.vault_relative(root, value) for value in args.paths))
    unknown = [path for path in paths if path not in manifest["files"]]
    if unknown:
        raise Refused(f"{unknown[0]} is not in the run's record")
    drop(manifest, entries, paths)
    write_run(root, manifest, entries)
    return {"slug": args.slug, "forgotten": paths, "note": manifest["note"]}


def summary(root, slug):
    manifest, _ = read_run(root, slug)
    landing = manifest["landing"]
    return {"slug": slug, "note": manifest["note"], "opened": manifest["opened"], "stage": stage_of(landing),
            "files": {path: state_of(root, path, entry) for path, entry in sorted(manifest["files"].items())},
            **{key: landing[key] for key in ("branch", "pr") if landing.get(key)}}


def cmd_pending(root, args):
    return {"runs": [summary(root, slug) for slug in runs(root)]}


# --- the command line ---------------------------------------------------------------------------------

COMMANDS = {"open": cmd_open, "track": cmd_track, "forget": cmd_forget, "pending": cmd_pending}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vault", required=True, help="the vault's primary checkout; never inferred from cwd")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("open").add_argument("slug", help="the run's name: kebab-case, 40 characters at most")
    track = sub.add_parser("track")
    track.add_argument("slug")
    track.add_argument("paths", nargs="+", help="files the run created, vault-relative or absolute")
    track.add_argument("--note", action="store_true", help="the one path is the run's note")
    forget = sub.add_parser("forget")
    forget.add_argument("slug")
    forget.add_argument("paths", nargs="+")
    sub.add_parser("pending")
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
