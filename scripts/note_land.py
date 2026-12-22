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
                                 the branch a landing would push, and the base branch against origin's
  discard SLUG [--only PATH ... | --keep PATH ...] [--force]
                                 delete the run's files and drop its record; --only deletes just those and
                                 keeps the run open, --keep leaves those in the vault. A file changed since
                                 it was last tracked needs --force
  land --run SLUG MESSAGE-FILE [--run ...] [--edits SLUG IDS] [--seen SLUG SHA256] [--title T]
       --body-file F [--allow-large REASON]
                                 after the user's approve: bring the base branch level with origin, write
                                 the ticked proposals (IDS: all, none, or 1,3), commit each run's files as
                                 one commit, verify HEAD's catalogs, push the commits to origin as a new
                                 branch, open the pull request, land it with `agent-flow approve`, and
                                 drop the records. Several --run land as one pull request. One landing
                                 runs at a time in a vault; a second is refused until the first ends

A run is one note being made. Its record lists the files it created and keeps each as the agent last
wrote it, in a tree under the ref, so it outlives the session and git never prunes it.

--vault is the primary checkout, never inferred from the current folder. Each subcommand prints one
JSON object on stdout; a stop also prints its reason on stderr.

Exit codes: 0 ok · 1 usage, git or environment · 2 refused ("error" says why; a land refused after a
commit says what it left: "commits", "branch", "pr").
Python 3.9+: the standard library, note_update.py (git and record storage) and knowledge.py; git; when
landing, agent-flow (`commit check`, `approve`) and gh.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import time

try:
    import fcntl
except ImportError:  # Windows: landings there are not kept apart
    fcntl = None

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
    landing = manifest["landing"]
    return {"slug": slug, "note": manifest["note"], "opened": manifest["opened"], "stage": stage_of(landing),
            "files": {path: state_of(root, path, entry) for path, entry in sorted(manifest["files"].items())},
            **{key: landing[key] for key in ("branch", "pr") if landing.get(key)}}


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
    base, slugs = NU.base_branch(root), [run["slug"] for run in found]
    fetched = NU.git(root, "fetch", "--quiet", "origin", base, check=False).returncode == 0
    ahead, behind = NU.out(root, "rev-list", "--left-right", "--count", f"HEAD...origin/{base}").split()
    return {"runs": found, "base": base, "on": NU.branch_of(root), "ahead": int(ahead), "behind": int(behind),
            "fetched": fetched, "branch": branch_for(root, slugs)}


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


# --- landing: one commit per run on the base branch, a pull request, merged at once ------------------

OVERRIDE = "ALLOW_LARGE_COMMIT"  # the small-commits rule's own switch for a commit over its wall
RETRY_TIER = re.compile(r"BLOCKED: [^:]+: over \d+\.( |$)")  # "over 300.": the rule passes the same commit on a retry


def size_check(allowed):
    """note_update's small-commits check, knowing the user's go at the gate. The rule lets a commit over
    its first limit through when the same commit is tried again, which only a session's hook can see:
    `commit check` has no session and always blocks it. The user's go stands for that retry."""
    def check(root, message_file):
        exe = shutil.which("agent-flow")
        if not exe:
            return None, "agent-flow is not installed; the small-commits check was not run"
        env = {**os.environ, **({OVERRIDE: allowed} if allowed else {})}
        p = subprocess.run([exe, "commit", "check", "-F", str(message_file)], cwd=root, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        blocks = [line for line in p.stdout.splitlines() if line.startswith("BLOCKED: ")]
        retry_only = bool(blocks) and all(RETRY_TIER.match(line) for line in blocks)
        return p.returncode == 0 or bool(allowed and retry_only), p.stdout.strip()
    return check


def level(root, base, own):
    """Bring the base branch level with origin's before a commit is made on it. `own`: commits an
    earlier, stopped landing of these runs left here."""
    branch = NU.branch_of(root)
    if branch != base:
        raise Refused(f"the vault is on {branch or 'a detached HEAD'}, not {base}; a note lands from {base}")
    git_dir = Path(NU.out(root, "rev-parse", "--absolute-git-dir"))
    busy = [name for name in NU.IN_PROGRESS if (git_dir / name).exists()]
    if busy:
        raise Refused(f"a merge, cherry-pick, revert or rebase is in progress ({busy[0]}); finish it first")
    NU.git(root, "fetch", "--quiet", "origin", base)
    ahead = NU.out(root, "rev-list", f"origin/{base}..HEAD").split()
    behind = int(NU.out(root, "rev-list", "--count", f"HEAD..origin/{base}"))
    foreign = [commit for commit in ahead if commit not in own]
    if foreign:
        holders = sorted(s for s in runs(root) if read_run(root, s)[0]["landing"].get("commit") in foreign)
        hint = f"finish landing {', '.join(holders)} first" if holders else "push or drop them first"
        raise Refused(f"{base} holds {len(foreign)} commit(s) origin lacks; {hint}")
    if behind and ahead:
        raise Refused(f"origin/{base} moved after the run was committed; rebase {base} onto it by hand, then land again")
    if behind and NU.git(root, "merge", "--ff-only", "--quiet", f"origin/{base}", check=False).returncode:
        raise Refused(f"{base} is behind origin/{base} and git cannot fast-forward it past the vault's "
                      f"uncommitted files; pull it first")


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


def commit_run(root, manifest, entries, edits, message, done, check):
    """One commit: the run's files and the ticked edits. A refusal puts the edited notes back."""
    changed, before = with_edits(root, edits), NU.out(root, "rev-parse", "HEAD")
    try:
        for path, (_, new) in changed.items():
            NU.write_atomic(K.safe_path(root, path), new)
        sha, unchecked = NU.commit_paths(root, sorted(set(manifest["files"]) | set(changed)), message, done, check)
    except BaseException:
        if NU.out(root, "rev-parse", "HEAD") == before:
            for path, (old, _) in changed.items():
                NU.write_atomic(K.safe_path(root, path), old)
        raise
    manifest["landing"].update(commit=sha, edits=[p["id"] for p in edits])
    write_run(root, manifest, entries)
    return sha, unchecked


def branch_for(root, slugs):
    """The branch to push: named for the run, dated when origin has that name already, as a branch or
    as the archive tag an earlier landing left (approve would refuse to tag it twice)."""
    name = f"docs/note-{slugs[0]}" if len(slugs) == 1 else f"docs/notes-{slugs[0]}-and-{len(slugs) - 1}-more"
    day = time.strftime("%Y%m%d")
    for candidate in (name, f"{name}-{day}", f"{name}-{day}-{time.strftime('%H%M%S')}"):
        if not NU.out(root, "ls-remote", "origin", f"refs/heads/{candidate}", f"refs/tags/archive/{candidate}"):
            return candidate
    raise Refused(f"origin holds {name} and its dated names already; delete the stale branch or tag")


@contextmanager
def landing_lock(root):
    """One landing at a time: each commits on the base branch and moves it."""
    path = Path(NU.out(root, "rev-parse", "--absolute-git-dir")) / "note-land.lock"
    with open(path, "w") as stream:
        try:
            if fcntl:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Refused("another landing is running in this vault; land again when it ends") from None
        yield


def note_stage(root, loaded, **stage):
    for manifest, entries in loaded.values():
        manifest["landing"].update(stage)
        write_run(root, manifest, entries)


def cmd_land(root, args):
    with landing_lock(root):
        return land(root, args)


def land(root, args):
    slugs = [slug for slug, _ in args.run]
    if len(set(slugs)) != len(slugs):
        raise Refused("a run is named twice")
    messages = {slug: Path(file).resolve(strict=True) for slug, file in args.run}
    edits, seen = dict(args.edits or ()), dict(args.seen or ())
    loaded = {slug: read_run(root, slug) for slug in slugs}
    landing = {slug: manifest["landing"] for slug, (manifest, _) in loaded.items()}
    base = NU.base_branch(root)
    level(root, base, {state["commit"] for state in landing.values() if state.get("commit")})
    todo = [slug for slug in slugs if not landing[slug].get("commit")]
    if todo and NU.paths_of(root, "diff", "--cached", "--name-only", "-z", "--no-renames"):
        raise Refused("other changes are staged; unstage them first. Nothing was committed")
    ticked = {slug: chosen(loaded[slug][0], edits.get(slug)) for slug in todo}
    for slug in todo:
        ready(root, *loaded[slug], seen.get(slug))
        with_edits(root, ticked[slug])
    unchecked = []
    for slug in todo:
        done = [landing[s]["commit"] for s in slugs if landing[s].get("commit")]
        _, why = commit_run(root, *loaded[slug], ticked[slug], messages[slug], done, size_check(args.allow_large))
        unchecked += [why] if why else []
    commits = [landing[slug]["commit"] for slug in slugs]
    left = {"commits": commits, "branch": None, "pr": None}
    snap = K.Snapshot(root, "head")
    stale = K.write_outputs(snap, K.Corpus(snap).outputs(), check=True)  # the vault's Verify, on what is pushed
    if stale:
        raise Refused(f"the committed catalogs are stale ({', '.join(stale)}); nothing was pushed. Was the "
                      f"vault's pre-commit hook skipped?", left)
    branch = left["branch"] = next((s["branch"] for s in landing.values() if s.get("branch")), None) \
        or branch_for(root, slugs)
    if not NU.try_push(root, f"HEAD:refs/heads/{branch}"):
        raise Refused(f"origin refused the push to {branch}; the commits stay on {base} here, not pushed", left)
    note_stage(root, loaded, branch=branch, pushed=True)
    url = left["pr"] = next((s["pr"] for s in landing.values() if s.get("pr")), None)
    if not url:
        if not args.body_file:
            raise Refused(f"--body-file is needed to open the pull request; {branch} is pushed", left)
        title = args.title or messages[slugs[0]].read_text(encoding="utf-8").strip().splitlines()[0]
        url = left["pr"] = NU.gh(root, "pr", "create", "--base", base, "--head", branch, "--title", title,
                                 "--body-file", str(Path(args.body_file).resolve(strict=True)))
        note_stage(root, loaded, pr=url)
    exe = shutil.which("agent-flow")
    if not exe:
        raise Refused(f"agent-flow is not installed; {url} is open: land it, then run land again", left)
    p = subprocess.run([exe, "approve", url.rstrip("/").rsplit("/", 1)[-1]], cwd=root, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True)
    if p.returncode:
        raise Refused(f"agent-flow approve stopped; {url} is open. Fix what it names, then run land again",
                      {**left, "output": "\n".join(p.stdout.strip().splitlines()[-20:])})
    NU.git(root, "fetch", "--quiet", "origin", base)
    if any(NU.git(root, "merge-base", "--is-ancestor", c, f"origin/{base}", check=False).returncode for c in commits):
        raise Refused(f"{url} is not merged into {base}; land it, then run land again", left)
    NU.git(root, "merge", "--ff-only", "--quiet", f"origin/{base}", check=False)  # approve does this when it can
    for slug in slugs:
        NU.git(root, "update-ref", "-d", record_ref(slug))
    return {"runs": slugs, "commits": commits, "branch": branch, "pr": url, "base": base,
            "level": NU.out(root, "rev-parse", "HEAD") == NU.out(root, "rev-parse", f"origin/{base}"),
            "small_commits": unchecked[0] if unchecked else "checked"}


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
