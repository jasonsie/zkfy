#!/usr/bin/env python3
"""The mechanical steps of the note-update skill: one eligible note, edited in place in the vault's
primary checkout, reviewed in the user's editor, then committed and pushed to the base branch.

  resolve NOTE                       the eligible note NOTE names (an exact path, else a basename, else an
                                     alias) and its profile; several matches list the candidates
  edited                             the eligible notes (maps left out) the primary checkout holds modified
                                     in place, those holding `<r:` instruction markers first: each with its
                                     profile, status, marker count, the sections that differ from HEAD and
                                     the links the edit breaks
  state NOTE [--instruction-given]   the case: A (an instruction, or `<r:` markers in the note), B (a hand
                                     edit with no markers), C (neither, with the note's own structural
                                     defects to pick fixes from); the snapshot, if a run is under way; the
                                     branch and, off the base branch, the commits a landing would merge;
                                     and `next_step`
  plan NOTE                          the profile, size-budget warnings, the inbound links (line, text, the
                                     heading each targets) and the links the uncommitted edit breaks
  snapshot NOTE                      keep the note's bytes as they are now, before any edit, under
                                     refs/note-update/<id> (a tree, so git never prunes it)
  track NOTE PATH ...                add other files to the snapshot before the run writes them
  edit-check NOTE [--adds KEY ...]   the note now against its snapshot: each section same, changed, added or
                                     removed; frontmatter keys; Src and Link; a clip body; markers left; the
                                     budget after. Records the note as the agent left it. `problems` lists
                                     rule breaks
  links NOTE                         the inbound links the update breaks, from the ratchet's own issues;
                                     `new` marks one HEAD does not break
  repoint NOTE --rename OLD NEW ...  rewrite the anchor of each broken link to heading OLD as NEW, the
                                     note's own links included (an empty NEW links the note itself,
                                     except from the note); every file it writes is tracked first
  map-line NOTE --map M --line L --text T
                                     replace line L of map M, which links NOTE, with T: one line, no new link
  commits NOTE                       the run's changed lines (note, links, map, backlinks) against HEAD and
                                     whether one commit stays under the 300-line limit
  restore NOTE [--force]             put back every file the snapshot holds, byte for byte, and drop it;
                                     refuses when the note changed after the agent's last edit, unless --force
  land NOTE --message-file F [--backlinks PATH ... --backlinks-message-file G]
                                     commit the run's files (the note, the files it tracked; backlinks as a
                                     second commit) after the small-commits check, verify HEAD's catalogs,
                                     push, merge a side branch into the base branch, and drop the snapshot

--vault is the primary checkout, never inferred from the current folder. Each subcommand prints one
JSON object on stdout; a stop also prints its reason on stderr (and a difference, when it has one).

Exit codes: 0 ok · 1 usage, git or environment · 2 refused ("error" says why; a land refused after its
commit says what it left) · 3 resolve found several notes ("candidates"; pick one by its path).
Python 3.9+: the standard library and zkfy's knowledge.py (scope policy, eligible notes, search); git;
agent-flow (`commit check`) and gh (a side branch that cannot fast-forward) when landing.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import difflib
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import quote, unquote


def _load_knowledge():
    path = Path(__file__).with_name("knowledge.py")
    spec = importlib.util.spec_from_file_location("knowledge", path)
    assert spec and spec.loader, path
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(spec.name, module)
    spec.loader.exec_module(module)
    return module


K = sys.modules.get("knowledge") or _load_knowledge()

COMMIT_LINE_LIMIT = 300  # the small-commits hook's limit on one commit's changed lines
MARKER = re.compile(rb"^[ \t]*<r:", re.M)  # a line the user typed as an instruction to the run
SNAPSHOT = "refs/note-update"  # refs/note-update/<id>: a tree holding the run's manifest and kept blobs


class Refused(Exception):
    """A step's rule said no; nothing was changed. `data` joins the JSON beside the reason."""

    def __init__(self, reason, data=None, code=2):
        super().__init__(reason)
        self.reason, self.data, self.code = reason, data or {}, code


class GitError(Exception):
    pass


def git(root, *args, data=None, check=True):
    p = subprocess.run(["git", "-C", str(root), "-c", "core.quotePath=false", "--literal-pathspecs", *args],
                       input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if check and p.returncode:
        raise GitError(f"git {args[0]}: " + (p.stderr.decode(errors="replace").strip() or f"exit {p.returncode}"))
    return p


def out(root, *args):
    return git(root, *args).stdout.decode().strip()


def blob(root, rev, note):
    """The blob id of `note` at `rev`, or '' when `rev` has no such file."""
    p = git(root, "rev-parse", "--verify", "--quiet", f"{rev}:{note}", check=False)
    return p.stdout.decode().strip() if p.returncode == 0 else ""


def file_blob(root, note):
    """The blob id git would store for the working copy of `note` (clean filters applied)."""
    return out(root, "hash-object", f"--path={note}", "--", str(K.safe_path(root, note)))


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def write_atomic(path, data, mode_from=None):
    """Replace the file at `path` with `data` in one rename, keeping its permissions."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".note-update-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        shutil.copymode(mode_from or path, tmp)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# --- the vault and the note -----------------------------------------------------------------------

def primary(value):
    """The primary checkout: a git repo's main working tree holding the scope policy."""
    root = Path(value).expanduser().resolve(strict=True)
    if not (root / K.POLICY).is_file():
        raise K.KnowledgeError(f"{root} has no {K.POLICY}; --vault must be the vault root")
    top = Path(out(root, "rev-parse", "--show-toplevel")).resolve()
    common = Path(out(root, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    if top != root or common != (root / ".git").resolve():
        raise K.KnowledgeError(f"{root} is not the primary checkout; pass the vault's main folder, not a worktree")
    return root


def vault_relative(root, value):
    """`value` as a vault-relative POSIX path: given relative, or absolute inside the vault."""
    raw = os.path.expanduser(value)
    if os.path.isabs(raw):
        p = Path(os.path.abspath(raw))
        try:
            return (p.parent.resolve() / p.name).relative_to(root).as_posix()
        except ValueError:
            raise Refused(f"{value} is outside the vault") from None
    try:
        return K.relative(value)
    except K.KnowledgeError as e:
        raise Refused(f"{value}: {e}") from None


def refusal(scope, name):
    """Why note-update never edits the vault-relative path `name`; None for an eligible note path."""
    parts = PurePosixPath(name).parts
    top = parts[0].casefold() if parts else ""
    if parts[:2] == (".claude", "worktrees"):
        rest = "/".join(parts[3:])
        return (f"{name} is a copy under the agents' worktree folder, not the vault's note"
                + (f"; name the vault's own, {rest}" if rest else ""))
    if K.owned_path(name):
        return f"{name} is a generated catalog; vault-knowledge build writes it"
    if top == ".obsidian":
        return f"{name} is Obsidian's settings, not a note"
    if top == "raw":
        return f"{name} is under raw/, which holds sources, not notes"
    if top == "docs":
        return f"{name} is under docs/, the vault's own documentation"
    if not scope.eligible(name):
        return f"{name} is outside the vault's scope policy"
    return None


def note_path(root, scope, value):
    """The eligible note path `value` spells, `.md` optional, or a refusal with its reason."""
    name = vault_relative(root, value)
    why = refusal(scope, name)
    if why and not name.endswith(".md") and not refusal(scope, name + ".md"):
        name, why = name + ".md", None
    if why:
        raise Refused(why)
    try:
        K.safe_path(root, name)
    except K.KnowledgeError as e:
        raise Refused(f"{name}: {e}") from None
    return name


def note_of(root, value):
    """The eligible note at the exact path `value` (vault-relative, or absolute inside the vault)."""
    scope = K.Snapshot(root).scope
    name = note_path(root, scope, value)
    if not K.safe_path(root, name).is_file():
        raise Refused(f"no note at {name}; note-update never creates one")
    return name, scope


def status_of(root, note):
    """The two-letter porcelain status of `note` in the primary checkout, '' when clean."""
    entries = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--", note).stdout.split(b"\0")
    return entries[0][:2].decode() if entries and entries[0] else ""


def tracked_change(root, note):
    """Whether the primary copy of `note` has uncommitted edits; refuses what note-update does not carry."""
    status = status_of(root, note)
    if status == "??":
        raise Refused(f"{note} is not tracked; note-update changes notes already on the base branch")
    if "U" in status or status in ("AA", "DD"):
        raise Refused(f"{note} has merge conflicts; resolve them first")
    if "D" in status:
        raise Refused(f"{note} is deleted in the primary checkout")
    if status[:1] in ("A", "R", "C"):
        raise Refused(f"{note} is staged as {'added' if status[0] == 'A' else 'renamed or copied'}; "
                      f"note-update changes one existing note in place")
    if not blob(root, "HEAD", note):
        raise Refused(f"{note} is not on the checked-out branch")
    return status


def index_entry(root, note):
    """[mode, blob id, stage] of `note` in the index of the checkout at `root`, [] when untracked."""
    return git(root, "ls-files", "--stage", "-z", "--", note).stdout.split(b"\t", 1)[0].decode().split()


def profile_of(scope, note):
    return "map" if scope.is_map(note.path) else str(note.meta.get("Mode", "legacy"))


PREAMBLE = "(preamble)"  # the title of the text before a note's first heading


def sections(note):
    """The body split at headings of level 1-3, fence-aware: [(title, [(number, line)])], heading line
    first; the PREAMBLE section is left out when blank."""
    raw = dict(note.lines)
    titles = {n: h for n, h in note.headings if re.match(r"#{1,3}\s", raw.get(n, ""))}
    found, title, lines = [], PREAMBLE, []
    for number, line in note.lines:
        if number in titles:
            found.append((title, lines))
            title, lines = titles[number], []
        lines.append((number, line))
    found.append((title, lines))
    return [(t, ls) for t, ls in found if t != PREAMBLE or any(x.strip() for _, x in ls)]


CJK = re.compile(r"[\u4e00-\u9fff]")
# vault-lint Check 11's reserved headings; the scope's thesis summaries and diagram headings join them (knowledge.py's defaults).
RESERVED = {"definition", "mental model", "map", "why it matters", "boundary", "code", "links", "執行摘要", "附錄", "appendix"}
SUMMARIES = K.THESIS_SUMMARIES
DIAGRAMS = K.DIAGRAM_HEADINGS


def budget_count(lines):
    """vault-lint Check 9's count: CJK ideographs plus whitespace tokens holding an ASCII letter, over
    the lines outside fenced code (inline code, which K.prose_lines drops, is left out too)."""
    text = "\n".join(line for _, line in K.prose_lines(lines))
    return len(CJK.findall(text)) + sum(bool(re.search(r"[A-Za-z]", w)) for w in text.split())


def budget(note, scope):
    """The body budget of the note's profile (CLAUDE.md, ADR-0002 D5): warnings only, never a stop. A
    note with no Mode counts as atom, as vault-lint's Check 9 does."""
    parts = [(title, lines[1:] if title != PREAMBLE else lines) for title, lines in sections(note)]
    profile = profile_of(scope, note)
    diagrams = {h.casefold() for h in scope.config.get("diagram_headings", DIAGRAMS)}
    if profile in ("atom", "legacy"):
        count = sum(budget_count(lines) for title, lines in parts
                    if title.casefold() not in (diagrams | {"links"}))
        return {"rule": "atom", "count": count, "limit": 500,
                "warnings": [f"atom body: {count} over the 500 ceiling"] if count > 500 else []}
    if profile == "thesis":
        skip = RESERVED | diagrams | {s.casefold() for s in scope.config.get("thesis_summaries", SUMMARIES)} | {PREAMBLE}
        themes = [{"heading": title, "count": budget_count(lines)} for title, lines in parts
                  if title.casefold() not in skip]
        return {"rule": "thesis", "themes": themes, "range": [200, 1500],
                "warnings": [f"theme {t['heading']!r}: {t['count']}, outside 200-1500" for t in themes
                             if not 200 <= t["count"] <= 1500]}
    return {"rule": None, "warnings": []}


# --- subcommands -----------------------------------------------------------------------------------

def name_key(text):
    """A name as the user may type it: case, spaces, underscores and hyphens do not count."""
    return re.sub(r"[\s_-]+", "-", text.strip().casefold())


def cmd_resolve(root, args):
    corpus = K.Corpus(K.Snapshot(root))  # the eligible notes, read once; nothing outside scope is seen
    value = args.note.strip()

    def match(path, how):
        return {"note": path, "profile": profile_of(corpus.scope, corpus.notes[path]), "matched_by": how}

    def no_match():
        hits = K.search(corpus, value, 5)
        return Refused(f"no eligible note matches {value!r}; note-update never creates one",
                       {"suggestions": [{k: v for k, v in match(h["path"], "search").items() if k != "matched_by"}
                                        for h in hits]})

    if re.search(r"[/\\]", value) or value.startswith((".", "~")):
        name = note_path(root, corpus.scope, value)
        if name in corpus.notes:
            return match(name, "path")
        raise no_match()
    stem = value[:-3] if value.casefold().endswith(".md") else value
    if stem + ".md" in corpus.notes:  # a note at the vault's root (the policy's include_files)
        return match(stem + ".md", "path")
    key = name_key(stem)
    for how, names in (("basename", lambda p, n: [PurePosixPath(p).stem]),
                       ("alias", lambda p, n: n.values("Aliases"))):
        hits = sorted(p for p, n in corpus.notes.items() if any(name_key(x) == key for x in names(p, n)))
        if len(hits) == 1:
            return match(hits[0], how)
        if hits:
            raise Refused(f"{len(hits)} notes match {value!r} by {how}; pick one by its path",
                          {"candidates": [match(p, how) for p in hits]}, code=3)
    raise no_match()


def markers_in(data):
    """How many lines of `data` the user typed as `<r:` instructions to the run."""
    return len(MARKER.findall(data))


def difference(old, new, old_name, new_name):
    return "".join(difflib.unified_diff(old.decode("utf-8", "replace").splitlines(keepends=True),
                                        new.decode("utf-8", "replace").splitlines(keepends=True), old_name, new_name))


def branch_of(root):
    """The checked-out branch, or None on a detached HEAD."""
    return git(root, "symbolic-ref", "--quiet", "--short", "HEAD", check=False).stdout.decode().strip() or None


UNPICKABLE = {"filename": "a rename belongs to the vault-reorg skill, never to note-update"}


def defects_of(root, note):
    """The note's own structural defects, from knowledge.py's live lint of the primary checkout (what
    `.claude/QUALITY.md` is generated from, and may lag), each with its repair hint and whether this
    run can make it. Content length stays a judgement call, never a defect here."""
    found = []
    for issue in K.Corpus(K.Snapshot(root)).issues():
        if issue["path"] == note:
            why = UNPICKABLE.get(issue["rule"])
            found.append({"rule": issue["rule"], "detail": issue["detail"], "fix": issue["fix"],
                          "pickable": why is None, **({"why": why} if why else {})})
    return found


# --- the snapshot: what the run found, kept so that Stop puts it back -------------------------------

def snapshot_ref(note):
    return f"{SNAPSHOT}/{hashlib.sha1(note.encode('utf-8')).hexdigest()[:16]}"


def keep_bytes(root, data):
    """Store `data` as a blob, exactly as given (no filters), and return its id."""
    return git(root, "hash-object", "-w", "--no-filters", "--stdin", data=data).stdout.decode().strip()


def read_tree(root, ref):
    """(manifest, {entry: blob id}) of the tree kept under `ref`, or (None, {})."""
    if git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{tree}}", check=False).returncode:
        return None, {}
    entries = {}
    for row in git(root, "ls-tree", "-z", ref).stdout.split(b"\0"):
        if row:
            meta, name = row.split(b"\t", 1)
            entries[name.decode("utf-8")] = meta.split()[2].decode()
    return json.loads(git(root, "cat-file", "blob", entries.pop("manifest.json")).stdout), entries


def write_tree(root, ref, manifest, entries):
    """The manifest and every kept blob as one tree under `ref`: reachable, so never pruned."""
    rows = {**entries, "manifest.json": keep_bytes(root, json.dumps(manifest, sort_keys=True).encode("utf-8"))}
    listing = "".join(f"100644 blob {oid}\t{name}\0" for name, oid in sorted(rows.items()))
    tree = git(root, "mktree", "-z", data=listing.encode("utf-8")).stdout.decode().strip()
    git(root, "update-ref", ref, tree)


def read_snapshot(root, note):
    """(manifest, {entry: blob id}) of the run under way for `note`, or (None, {}). The manifest is
    {note, head, files: {path: entry}, agent: sha256 or None}; the entry `agent` keeps the note as the
    agent last left it."""
    return read_tree(root, snapshot_ref(note))


def write_snapshot(root, note, manifest, entries):
    write_tree(root, snapshot_ref(note), manifest, entries)


def kept(root, entries, name):
    return git(root, "cat-file", "blob", entries[name]).stdout


def require_snapshot(root, note):
    manifest, entries = read_snapshot(root, note)
    if manifest is None:
        raise Refused(f"no run is under way for {note}; take its snapshot first")
    return manifest, entries


def keep_files(root, note, paths):
    """Keep each of `paths`, as it is now, in the run's snapshot, unless it is kept already."""
    manifest, entries = require_snapshot(root, note)
    added = [path for path in dict.fromkeys(paths) if path not in manifest["files"]]
    for path in added:
        name = f"file-{len(manifest['files'])}"
        entries[name] = keep_bytes(root, K.read_file(root, path))
        manifest["files"][path] = name
    if added:
        write_snapshot(root, note, manifest, entries)
    return added


def cmd_snapshot(root, args):
    note, _ = note_of(root, args.note)
    tracked_change(root, note)
    if read_snapshot(root, note)[0] is not None:
        raise Refused(f"a run for {note} is under way already: go on with it, or restore {note} to drop it")
    data = K.read_file(root, note)
    manifest = {"note": note, "head": out(root, "rev-parse", "HEAD"), "files": {note: "file-0"}, "agent": None}
    write_snapshot(root, note, manifest, {"file-0": keep_bytes(root, data)})
    return {"note": note, "ref": snapshot_ref(note), "sha256": sha256(data), "markers": markers_in(data)}


def cmd_track(root, args):
    note, scope = note_of(root, args.note)
    paths = []
    for value in args.paths:
        path = note_path(root, scope, value)
        if not K.safe_path(root, path).is_file():
            raise Refused(f"no file at {path}")
        tracked_change(root, path)
        paths.append(path)
    return {"note": note, "tracked": keep_files(root, note, paths)}


def cmd_restore(root, args):
    note, _ = note_of(root, args.note)
    manifest, entries = require_snapshot(root, note)
    data = K.read_file(root, note)
    if manifest["agent"] and sha256(data) != manifest["agent"] and not args.force:
        raise Refused(f"{note} changed after the agent's last edit; putting it back would drop that change. "
                      f"Nothing was touched",
                      {"difference": difference(kept(root, entries, "agent"), data, "agent's last edit", note)})
    restored = []
    for path, name in sorted(manifest["files"].items()):
        old, target = kept(root, entries, name), K.safe_path(root, path)
        if not target.is_file() or target.read_bytes() != old:
            write_atomic(target, old, mode_from=target if target.is_file() else K.safe_path(root, note))
            restored.append(path)
    git(root, "update-ref", "-d", snapshot_ref(note))
    return {"note": note, "restored": restored, "sha256": sha256(K.read_file(root, note))}


# --- the run's state --------------------------------------------------------------------------------

def cmd_state(root, args):
    note, _ = note_of(root, args.note)
    change = tracked_change(root, note)
    data = K.read_file(root, note)
    markers = markers_in(data)
    case = "A" if args.instruction_given or markers else ("B" if change else "C")
    base, branch = base_branch(root), branch_of(root)
    result = {"note": note, "case": case, "dirty": bool(change), "status": change, "markers": markers,
              "instruction_given": args.instruction_given, "base": base, "branch": branch, "snapshot": None}
    if branch and branch != base:  # a landing merges every commit the branch holds beyond the base
        result["ahead"] = out(root, "log", "--format=%h %s", f"origin/{base}..HEAD").splitlines()
    manifest, _ = read_snapshot(root, note)
    reason = None
    if manifest is not None:
        late = bool(manifest["agent"]) and sha256(data) != manifest["agent"]
        result["snapshot"] = {"ref": snapshot_ref(note), "files": sorted(manifest["files"]),
                              "agent_edited": bool(manifest["agent"]), "changed_since_agent": late}
        step = "edit" if markers or (args.instruction_given and not manifest["agent"]) else "review"
    elif case == "C":
        step = "fixes"
    else:
        step = "snapshot"
    if case == "C":  # the note's defects become the fixes to pick from, then the run goes on as case A
        result["defects"] = defects_of(root, note)
        if step == "fixes" and not any(d["pickable"] for d in result["defects"]):
            step = "stop"
            reason = f"{note} has no structural defects to fix here; give an instruction for what should change"
    return {**result, "next_step": step, **({"reason": reason} if reason else {})}


def inbound_sites(corpus, note, own=False):
    """Each link in another eligible note (and, with `own`, in `note` itself) that resolves to `note`:
    (from, (line, target, text), status)."""
    for path, other in sorted(corpus.notes.items()):
        if path == note and not own:
            continue
        for site in other.sites:
            status, hits = corpus.resolve(site[1], path)
            if hits == [note] and status in ("ok", "anchor"):
                yield path, site, status


def anchor_breaks(corpus, note):
    """{(from, link)} of the corpus's own link-anchor issues that point into `note`: what the ratchet sees."""
    return {(i["path"], i["detail"]) for i in corpus.issues()
            if i["rule"] == "link-anchor" and corpus.resolve(i["detail"], i["path"])[1] == [note]}


def cmd_plan(root, args):
    note, _ = note_of(root, args.note)
    corpus = K.Corpus(K.Snapshot(root))  # the link graph the ratchet hook validates
    inbound = [{"from": path, "line": line, "text": dict(corpus.notes[path].lines)[line].strip(),
                "map": corpus.scope.is_map(path), "heading": unquote(link).partition("#")[2] or None,
                "broken": status == "anchor"} for path, (line, link, _), status in inbound_sites(corpus, note)]
    target = corpus.notes[note]
    return {"note": note, "profile": profile_of(corpus.scope, target), "budget": budget(target, corpus.scope),
            "inbound": inbound, "broken_by_edit": broken_by_edit(corpus, K.Corpus(K.Snapshot(root, "head")), note)}


def broken_by_edit(now, head, note):
    """The inbound links to `note` that the primary copy's uncommitted edit breaks and HEAD does not."""
    return [{"from": path, "link": link} for path, link in sorted(anchor_breaks(now, note) - anchor_breaks(head, note))]


def modified_notes(root, scope):
    """The eligible notes, maps left out, that the primary checkout holds modified in place: no new,
    deleted, renamed or conflicted file, which a refresh has no HEAD copy to compare with."""
    entries = git(root, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=no").stdout
    found = []
    for entry in filter(None, entries.split(b"\0")):
        status, path = entry[:2].decode(), entry[3:].decode("utf-8")
        if set(status) <= {" ", "M"} and scope.eligible(path) and not scope.is_map(path) and not refusal(scope, path):
            found.append(path)
    return sorted(found)


def cmd_edited(root, args):
    now = K.Corpus(K.Snapshot(root))
    notes = modified_notes(root, now.scope)
    head = K.Corpus(K.Snapshot(root, "head")) if notes else None
    found = []
    for note in notes:
        new, new_data = now.notes[note], K.read_file(root, note)
        old_data = git(root, "show", f"HEAD:{note}").stdout
        changed = [s for s in section_changes(K.Note.parse(note, old_data, now.scope), old_data, new, new_data)
                   if s["status"] != "same"]
        found.append({"note": note, "profile": profile_of(now.scope, new), "status": status_of(root, note),
                      "markers": markers_in(new_data), "sections": changed,
                      "broken_by_edit": broken_by_edit(now, head, note)})
    found.sort(key=lambda entry: (not entry["markers"], entry["note"]))  # notes with instructions first
    return {"edited": found}


def frontmatter_block(data):
    lines = data.decode("utf-8-sig").splitlines(keepends=True)
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is not None:
            return "".join(lines[:end + 1])
    return ""


def section_texts(note, data):
    """{(title, occurrence): the section's exact text}, in order."""
    raw = data.decode("utf-8-sig").splitlines(keepends=True)
    seen, texts = Counter(), {}
    for title, lines in sections(note):
        seen[title] += 1
        texts[(title, seen[title])] = "".join(raw[n - 1] for n, _ in lines)
    return texts


def section_changes(old, old_data, new, new_data):
    """Each section of `old` as same, changed or removed in `new`, then the sections `new` adds."""
    old_texts, new_texts = section_texts(old, old_data), section_texts(new, new_data)
    found = []
    for key, text in old_texts.items():
        status = "removed" if key not in new_texts else "same" if new_texts[key] == text else "changed"
        found.append({"heading": key[0], "status": status})
    return found + [{"heading": key[0], "status": "added"} for key in new_texts if key not in old_texts]


def cmd_edit_check(root, args):
    note, scope = note_of(root, args.note)
    manifest, entries = require_snapshot(root, note)
    # The edit's base: the note as the run found it (the user's hand edit included), never HEAD.
    old_data, new_data = kept(root, entries, manifest["files"][note]), K.read_file(root, note)
    old, new = K.Note.parse(note, old_data, scope), K.Note.parse(note, new_data, scope)
    before, after = list(old.meta), list(new.meta)
    keys = {"added": [k for k in after if k not in before], "removed": [k for k in before if k not in after],
            "reordered": [k for k in before if k in after] != [k for k in after if k in before]}
    provenance = [k for k in ("Src", "Link") if old.meta.get(k) != new.meta.get(k)]
    found = section_changes(old, old_data, new, new_data)
    profile = {"before": profile_of(scope, old), "after": profile_of(scope, new)}
    # Mode is the profile: a conversion's new or changed Mode is reported once, as the profile change.
    # A key a picked case-C fix adds (--adds) is the user's repair, not a backfill.
    allowed = {"added": {"Mode", *(args.adds or [])}, "removed": {"Mode"}}
    problems = [f"frontmatter keys {how}: {', '.join(k for k in keys[how] if k not in allowed[how])}"
                for how in ("added", "removed") if [k for k in keys[how] if k not in allowed[how]]]
    problems += ["frontmatter keys reordered"] if keys["reordered"] else []
    problems += [f"{k} changed; provenance stays as it is" for k in provenance]
    if profile["before"] != profile["after"]:
        problems.append(f"profile changed from {profile['before']} to {profile['after']}")
    if profile["before"] == "clip" and any(s["status"] != "same" and s["heading"].casefold() != "links"
                                           for s in found):
        problems.append("a clip note's body changed; it stays verbatim (ADR-0004)")
    left = markers_in(new_data)
    problems += [f"{left} `<r:` marker line(s) left; carry each out and remove it"] if left else []
    entries["agent"] = keep_bytes(root, new_data)
    manifest["agent"] = sha256(new_data)
    write_snapshot(root, note, manifest, entries)
    return {"note": note,
            "frontmatter": "same" if frontmatter_block(old_data) == frontmatter_block(new_data) else "changed",
            "keys": keys, "provenance_changed": provenance, "sections": found, "profile": profile,
            "markers_left": left, "budget": budget(new, scope), "problems": problems}


# --- links, the map line and the commit's size --------------------------------------------------------

def cmd_links(root, args):
    note, _ = note_of(root, args.note)
    now = K.Corpus(K.Snapshot(root))
    before = anchor_breaks(K.Corpus(K.Snapshot(root, "head")), note)  # what the ratchet compares with
    broken = []
    for path, link in sorted(anchor_breaks(now, note)):
        anchor = unquote(link).partition("#")[2]
        lines = [line for line, target, _ in now.notes[path].sites if target == link]
        kind = "block" if anchor.startswith("^") else "heading" if lines else "frontmatter"
        broken += [{"from": path, "link": link, "heading": anchor, "kind": kind, "line": line,
                    "new": (path, link) not in before} for line in lines or [None]]
    return {"note": note, "broken": broken, "headings": [h for _, h in now.notes[note].headings]}


def anchor_renames(pairs):
    """{anchor slug of OLD: NEW} from --rename pairs; an empty NEW drops the anchor."""
    return {K.anchor_slug(old): new for old, new in pairs}


def rename_anchor(text, renames):
    """The link `text` with its heading anchor renamed by `renames` (anchor_renames), or None when no
    rename applies. Only the anchor changes: an alias or md-link label stays, and so does the target."""
    wiki = text.endswith("]]")
    start = text.index("[[") + 2 if wiki else text.rindex("(") + 1
    end = len(text) - (2 if wiki else 1)
    target, bar, alias = text[start:end].partition("|") if wiki else (text[start:end], "", "")
    escape = "\\" if target.endswith("\\") else ""  # a table cell's escaped pipe
    base, hashmark, anchor = target[:len(target) - len(escape)].partition("#")
    new = renames.get(K.anchor_slug(anchor if wiki else unquote(anchor))) if hashmark else None
    if new is None or not (base or new):  # the note's own `[[#Old]]` needs a heading to point at
        return None
    return text[:start] + base + (f"#{new if wiki else quote(new)}" if new else "") + escape + bar + alias + text[end:]


def cmd_repoint(root, args):
    note, _ = note_of(root, args.note)
    require_snapshot(root, note)
    corpus = K.Corpus(K.Snapshot(root))
    headings = {K.anchor_slug(h) for _, h in corpus.notes[note].headings}
    for _, new in args.rename:
        if new and K.anchor_slug(new) not in headings:
            raise Refused(f"{new!r} is not a heading of {note}")
    renames = anchor_renames(args.rename)
    edits, left = defaultdict(list), []
    for path, (line, link, text), status in inbound_sites(corpus, note, own=True):
        new_text = rename_anchor(text, renames) if status == "anchor" else None
        if new_text is not None:
            edits[path].append((line, text, new_text))
        elif status == "anchor":
            left.append({"from": path, "line": line, "link": link})
    keep_files(root, note, list(edits))  # Stop puts each back
    originals = {path: K.read_file(root, path) for path in edits}
    for path, changes in edits.items():
        raw = originals[path].decode("utf-8").splitlines(keepends=True)
        for line, old, new in changes:
            if old not in raw[line - 1]:
                raise Refused(f"{path}:{line}: the link {old!r} is not on that line as read; nothing was written")
            raw[line - 1] = raw[line - 1].replace(old, new, 1)
        write_atomic(K.safe_path(root, path), "".join(raw).encode("utf-8"))
    after = K.Corpus(K.Snapshot(root))

    def targets(c, path):
        return sorted(tuple(c.resolve(t, path)[1]) for t in c.notes[path].links)

    still = {(p, link) for p, link in anchor_breaks(after, note) if p in edits} - {(x["from"], x["link"]) for x in left}
    moved = [path for path in edits if targets(corpus, path) != targets(after, path)]
    if still or moved:
        for path, data in originals.items():
            write_atomic(K.safe_path(root, path), data)
        raise Refused(f"repointing would leave links broken or point them elsewhere ({sorted(still) or moved}); "
                      f"every file was put back")
    return {"note": note, "repointed": [{"from": path, "line": line, "old": old, "new": new}
                                        for path, changes in edits.items() for line, old, new in changes],
            "files": sorted(edits), "left": left}


def cmd_map_line(root, args):
    note, scope = note_of(root, args.note)
    require_snapshot(root, note)
    path = note_path(root, scope, args.map)
    if not scope.is_map(path):
        raise Refused(f"{path} is not a map; note-update changes one map line only")
    corpus = K.Corpus(K.Snapshot(root))
    if path not in corpus.notes:
        raise Refused(f"no map at {path}")
    data = K.read_file(root, path)
    raw = data.decode("utf-8").splitlines(keepends=True)
    if not 1 <= args.line <= len(raw) or "\n" in args.text or "\r" in args.text:
        raise Refused(f"--line must name one line of {path} and --text must be one line")

    def linked(parsed):
        return {tuple(corpus.resolve(t, path)[1]) for n, t, _ in parsed.sites
                if n == args.line and corpus.resolve(t, path)[0] in ("ok", "anchor")}

    before = linked(corpus.notes[path])
    if (note,) not in before:
        raise Refused(f"line {args.line} of {path} does not link {note}")
    old = raw[args.line - 1]
    raw[args.line - 1] = args.text + old[len(old.rstrip("\r\n")):]
    new_data = "".join(raw).encode("utf-8")
    after = linked(K.Note.parse(path, new_data, scope))
    if (note,) not in after:
        raise Refused(f"the new line must still link {note}")
    if after - before:
        raise Refused(f"the new line adds a new link ({', '.join(sorted(p for t in after - before for p in t))}); "
                      f"a map line keeps the links it had")
    keep_files(root, note, [path])
    write_atomic(K.safe_path(root, path), new_data)
    return {"note": note, "map": path, "line": args.line, "old": old.rstrip("\r\n"), "new": args.text}


def changed_lines(old, new):
    """Lines added plus lines deleted between two versions, as a diff counts them."""
    a, b = old.decode("utf-8", "replace").splitlines(), new.decode("utf-8", "replace").splitlines()
    return sum((i2 - i1) + (j2 - j1) for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False)
               .get_opcodes() if op != "equal")


def head_bytes(root, path):
    return git(root, "show", f"HEAD:{path}").stdout


def run_changes(root, note, manifest):
    """{path: changed lines against HEAD} of the files the run kept, the note left out, that it changed."""
    found = {}
    for path in manifest["files"]:
        if path != note:
            lines = changed_lines(head_bytes(root, path), K.read_file(root, path))
            if lines:
                found[path] = lines
    return found


def unanchored(link, text):
    """The link's text with its heading anchor dropped, which a repoint leaves as it was."""
    anchor = unquote(link).partition("#")[2]
    return (rename_anchor(text, {K.anchor_slug(anchor): ""}) if anchor else None) or text


def links_to(corpus, path, note):
    """Counter of (exact text, text without its anchor) for the links in `path` that reach `note`."""
    found = Counter()
    for _, link, text in corpus.notes[path].sites if path in corpus.notes else ():
        status, hits = corpus.resolve(link, path)
        if hits == [note] and status in ("ok", "anchor"):
            found[(text, unanchored(link, text))] += 1
    return found


def by_anchorless(links):
    """links_to's Counter, counted by the text without its anchor."""
    found = Counter()
    for (_, key), n in links.items():
        found[key] += n
    return found


def commit_groups(root, note, scope, manifest):
    """The run's changed files other than the note: maps, link fixes, and backlinks (a file that gained
    a link to `note`, compared link by link with anchors dropped). A backlink file that also holds a
    repoint goes with the link fixes, since its two changes cannot land apart."""
    others = run_changes(root, note, manifest)
    maps = sorted(p for p in others if scope.is_map(p))
    now, head = K.Corpus(K.Snapshot(root)), K.Corpus(K.Snapshot(root, "head"))
    backlinks = []
    for path in sorted(p for p in others if p not in maps):
        old, new = links_to(head, path, note), links_to(now, path, note)
        gained, lost = by_anchorless(new) - by_anchorless(old), by_anchorless(old) - by_anchorless(new)
        repointed = set(by_anchorless(old - new)) & set(by_anchorless(new - old))
        if gained and not repointed and not lost:
            backlinks.append(path)
    links = sorted(p for p in others if p not in maps and p not in backlinks)
    return others, {"links": links, "map": maps, "backlinks": backlinks}


def cmd_commits(root, args):
    note, scope = note_of(root, args.note)
    manifest, _ = require_snapshot(root, note)
    others, files = commit_groups(root, note, scope, manifest)
    lines = {"note": changed_lines(head_bytes(root, note), K.read_file(root, note)),
             **{group: sum(others[p] for p in paths) for group, paths in files.items()}}
    lines["total"] = sum(lines.values())
    return {"note": note, "lines": lines, "limit": COMMIT_LINE_LIMIT,  # backlinks are always a commit of their own
            "over_limit": lines["total"] - lines["backlinks"] > COMMIT_LINE_LIMIT, "files": files}


# --- landing: commit, verify, push -----------------------------------------------------------------

def base_branch(root):
    """Origin's default branch, as `origin/HEAD` names it (or origin itself says)."""
    p = git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD", check=False)
    name = p.stdout.decode().strip()
    if p.returncode == 0 and name.startswith("origin/"):
        return name[len("origin/"):]
    for line in out(root, "ls-remote", "--symref", "origin", "HEAD").splitlines():
        m = re.match(r"ref: refs/heads/(\S+)\tHEAD$", line)
        if m:
            return m[1]
    raise GitError("origin's default branch is unknown; run: git remote set-head origin --auto")


def paths_of(root, *args):
    return {os.fsdecode(x) for x in git(root, *args).stdout.split(b"\0") if x}


IN_PROGRESS = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")


def small_commits_check(root, message_file):
    """agent-flow's small-commits verdict on committing what is staged with this message: (passed, text),
    or (None, why) when agent-flow is not installed. A commit run from a script never meets its hook."""
    exe = shutil.which("agent-flow")
    if not exe:
        return None, "agent-flow is not installed; the small-commits check was not run"
    p = subprocess.run([exe, "commit", "check", "-F", str(message_file)], cwd=root,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return p.returncode == 0, p.stdout.strip()


def commit_paths(root, paths, message_file, done, check=small_commits_check):
    """Commit exactly `paths` (the vault's pre-commit hook adds its catalogs); the new commit's id."""
    git(root, "add", "--", *paths)
    passed, text = check(root, message_file)
    if passed is False:
        git(root, "restore", "--staged", "--", *paths)
        raise Refused("the small-commits check refused this commit; nothing more was committed",
                      {"commits": done, "check": text})
    p = git(root, "commit", "--quiet", "-F", str(message_file), check=False)
    if p.returncode:
        git(root, "restore", "--staged", "--", *paths, check=False)
        why = (p.stderr or p.stdout).decode(errors="replace").strip().splitlines()
        raise Refused(f"git commit refused: {why[-1] if why else p.returncode}; nothing more was committed",
                      {"commits": done, "output": "\n".join(why[-20:])})
    sha = out(root, "rev-parse", "HEAD")
    committed = paths_of(root, "diff-tree", "--no-commit-id", "--name-only", "-r", "-z", "--no-renames", "--root", sha)
    stray = sorted(p for p in committed - set(paths) if not K.owned_path(p))
    missing = sorted(set(paths) - committed)
    if stray or missing:  # the index changed under the run (iCloud has been seen to swap it)
        raise Refused(f"commit {sha[:7]} holds {stray or 'nothing'} it should not and lacks {missing or 'nothing'}; "
                      f"nothing was pushed: check it with git show --stat {sha[:7]}", {"commits": [*done, sha]})
    return sha, (None if passed else text)


def try_push(root, refspec):
    return git(root, "push", "--quiet", "origin", refspec, check=False).returncode == 0


def gh(root, *args):
    p = subprocess.run(["gh", *args], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode:
        raise GitError(f"gh {args[0]} {args[1]}: " + ((p.stderr.strip().splitlines() or [f"exit {p.returncode}"])[-1]))
    return p.stdout.strip()


def push(root, branch, base, title, commits):
    """Push the new commits and bring them onto the base branch on origin: on the base branch itself,
    rebased once onto origin when it moved; on a side branch, by a fast-forward of the base, or else a
    pull request merged at once with a merge commit."""
    left = {"commits": commits, "pushed": None}
    if branch == base:
        if try_push(root, f"HEAD:refs/heads/{base}"):
            return {"pushed": base, "merged_via": None, "rebased": False}
        if git(root, "pull", "--rebase", "--autostash", "--quiet", "origin", base, check=False).returncode:
            git(root, "rebase", "--abort", check=False)
            raise Refused(f"origin/{base} moved and the commits do not rebase onto it cleanly; they stay committed "
                          f"here, not pushed", left)
        if not try_push(root, f"HEAD:refs/heads/{base}"):
            raise Refused(f"origin refused the push to {base} after the rebase; the commits stay here, not pushed", left)
        return {"pushed": base, "merged_via": None, "rebased": True}
    if not try_push(root, f"HEAD:refs/heads/{branch}"):
        raise Refused(f"origin refused the push to {branch}; the commits stay here, not pushed", left)
    git(root, "fetch", "--quiet", "origin", base)
    if not git(root, "merge-base", "--is-ancestor", f"origin/{base}", "HEAD", check=False).returncode \
            and try_push(root, f"HEAD:refs/heads/{base}"):
        return {"pushed": branch, "merged_via": "fast-forward", "rebased": False}
    url = gh(root, "pr", "create", "--base", base, "--head", branch, "--title", title,
             "--body", f"Lands {branch} on {base}: {len(commits)} note-update commit(s) and every commit before them.")
    gh(root, "pr", "merge", url, "--merge")
    git(root, "fetch", "--quiet", "origin", base)
    return {"pushed": branch, "merged_via": url, "rebased": False}


def cmd_land(root, args):
    note, scope = note_of(root, args.note)
    manifest, entries = require_snapshot(root, note)
    branch, base = branch_of(root), base_branch(root)
    if not branch:
        raise Refused("the primary checkout is on a detached HEAD; check out a branch first")
    busy = [name for name in IN_PROGRESS if (Path(out(root, "rev-parse", "--absolute-git-dir")) / name).exists()]
    if busy:
        raise Refused(f"a merge, cherry-pick, revert or rebase is in progress ({busy[0]}); finish it first")
    data = K.read_file(root, note)
    if markers_in(data):
        raise Refused(f"{markers_in(data)} `<r:` marker line(s) are left in {note}; none may land")
    if manifest["agent"] and sha256(data) != manifest["agent"]:
        raise Refused(f"{note} changed after the agent's last edit; show the change and ask again",
                      {"changed_since_agent": True,
                       "difference": difference(kept(root, entries, "agent"), data, "agent's last edit", note)})
    messages = [Path(args.message_file).resolve(strict=True)]
    backlinks = [note_path(root, scope, p) for p in args.backlinks or []]
    if backlinks:
        if not args.backlinks_message_file:
            raise Refused("--backlinks needs --backlinks-message-file")
        messages.append(Path(args.backlinks_message_file).resolve(strict=True))
    untracked = [p for p in backlinks if p not in manifest["files"]]
    if untracked:
        raise Refused(f"{', '.join(untracked)} not kept in the run's snapshot; track it before editing it")
    others, _ = commit_groups(root, note, scope, manifest)
    edited = {note} if changed_lines(head_bytes(root, note), data) else set()
    main = sorted((edited | set(others)) - set(backlinks))
    back = sorted(p for p in backlinks if p in others)
    if not main and not back:
        raise Refused(f"{note} and the files the run kept are as HEAD has them; nothing to land")
    foreign = paths_of(root, "diff", "--cached", "--name-only", "-z", "--no-renames") - set(main) - set(back)
    if foreign:
        raise Refused(f"other changes are staged ({', '.join(sorted(foreign)[:3])}); unstage them first. "
                      f"Nothing was committed")
    commits, unchecked = [], []
    for paths, message in ((main, messages[0]), (back, messages[-1])):
        if paths:
            sha, why = commit_paths(root, paths, message, commits)
            commits.append(sha)
            unchecked += [why] if why else []
    snap = K.Snapshot(root, "head")
    stale = K.write_outputs(snap, K.Corpus(snap).outputs(), check=True)  # the vault's Verify, on what is pushed
    if stale:
        raise Refused(f"the committed catalogs are stale ({', '.join(stale)}); nothing was pushed. Was the vault's "
                      f"pre-commit hook skipped?", {"commits": commits, "pushed": None})
    title = messages[0].read_text(encoding="utf-8").strip().splitlines()[0]
    landed = push(root, branch, base, title, commits)
    git(root, "update-ref", "-d", snapshot_ref(note))
    return {"note": note, "commits": commits, "branch": branch, "base": base, **landed,
            "small_commits": unchecked[0] if unchecked else "checked"}


# --- the command line ------------------------------------------------------------------------------

COMMANDS = {"resolve": cmd_resolve, "edited": cmd_edited, "state": cmd_state, "plan": cmd_plan,
            "snapshot": cmd_snapshot, "track": cmd_track, "edit-check": cmd_edit_check, "links": cmd_links,
            "repoint": cmd_repoint, "map-line": cmd_map_line, "commits": cmd_commits, "restore": cmd_restore,
            "land": cmd_land}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vault", required=True, help="the vault's primary checkout; never inferred from cwd")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("resolve").add_argument("note", help="a path, a filename without its folder, or an alias")
    sub.add_parser("edited", help="the eligible notes, maps left out, modified in the primary checkout")
    for name in ("plan", "snapshot", "links", "commits"):
        sub.add_parser(name).add_argument("note", help="the note's exact vault-relative path, as resolve gives it")
    s = sub.add_parser("state")
    s.add_argument("note")
    s.add_argument("--instruction-given", action="store_true", help="the user gave an instruction (case A)")
    t = sub.add_parser("track")
    t.add_argument("note")
    t.add_argument("paths", nargs="+", help="other notes the run is about to edit (backlinks)")
    check = sub.add_parser("edit-check")
    check.add_argument("note")
    check.add_argument("--adds", action="append", metavar="KEY",
                       help="a frontmatter key a picked case-C fix adds; repeatable")
    command = sub.add_parser("repoint")
    command.add_argument("note")
    command.add_argument("--rename", nargs=2, action="append", required=True, metavar=("OLD", "NEW"),
                         help="a heading the edit renamed (NEW) or removed (NEW empty); repeatable")
    line = sub.add_parser("map-line")
    line.add_argument("note")
    line.add_argument("--map", required=True, help="the map's vault-relative path")
    line.add_argument("--line", required=True, type=int, help="the 1-based line that links NOTE")
    line.add_argument("--text", required=True, help="the line's new text")
    r = sub.add_parser("restore")
    r.add_argument("note")
    r.add_argument("--force", action="store_true", help="put the snapshot back even over a later change")
    land = sub.add_parser("land")
    land.add_argument("note")
    land.add_argument("--message-file", required=True, help="the commit message of the note's commit")
    land.add_argument("--backlinks", nargs="+", metavar="PATH", help="note-refresh: files that gained a link "
                      "to NOTE, committed after the note")
    land.add_argument("--backlinks-message-file", help="the backlinks commit's message")
    args = parser.parse_args(argv)
    try:
        root = primary(args.vault)
        code, result = 0, COMMANDS[args.command](root, args)
    except Refused as e:
        code, result = e.code, {**e.data, "error": e.reason}
    except (K.KnowledgeError, GitError, OSError) as e:
        code, result = 1, {"error": str(e)}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    if code:
        print(f"note_update {args.command}: {result['error']}", file=sys.stderr)
        if result.get("difference"):
            sys.stderr.write(result["difference"])
    return code


if __name__ == "__main__":
    sys.exit(main())
