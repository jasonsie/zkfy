"""The vault's primary checkout, as the note scripts use it: git, the paths they may touch, atomic writes,
and records kept under a git ref. Nothing here moves a branch; landing.py has agent-flow do that.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile

PLUGIN = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PLUGIN / folder) for folder in ("git", "tools/links", "scripts")]
import knowledge as K  # noqa: E402  (the scope policy and safe paths)
from landing import Refused  # noqa: E402

COMMIT_LINE_LIMIT = 300  # the small-commits hook's limit on one commit's changed lines
SNAPSHOT = "refs/note-update"  # refs/note-update/<id>: a tree holding the run's manifest and kept blobs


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


def head_bytes(root, path):
    return git(root, "show", f"HEAD:{path}").stdout


def status_of(root, note):
    """The two-letter porcelain status of `note` in the primary checkout, '' when clean."""
    entries = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--", note).stdout.split(b"\0")
    return entries[0][:2].decode() if entries and entries[0] else ""


# --- the vault and its notes -------------------------------------------------------------------------------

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
    """Why an update never edits the vault-relative path `name`; None for an eligible note path."""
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


def profile_of(scope, note):
    return "map" if scope.is_map(note.path) else str(note.meta.get("Mode", "legacy"))


# --- files ---------------------------------------------------------------------------------------------------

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


def difference(old, new, old_name, new_name):
    return "".join(difflib.unified_diff(old.decode("utf-8", "replace").splitlines(keepends=True),
                                        new.decode("utf-8", "replace").splitlines(keepends=True), old_name, new_name))


def changed_lines(old, new):
    """Lines added plus lines deleted between two versions, as a diff counts them."""
    a, b = old.decode("utf-8", "replace").splitlines(), new.decode("utf-8", "replace").splitlines()
    return sum((i2 - i1) + (j2 - j1) for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False)
               .get_opcodes() if op != "equal")


class Proposed:
    """A snapshot of the vault with `files` in place of what it holds; None stands for a deleted file."""

    def __init__(self, snapshot, files):
        self.snapshot, self.files = snapshot, files
        self.root, self.scope = snapshot.root, snapshot.scope

    def paths(self):
        kept = set(self.snapshot.paths()) - set(self.files)
        return sorted(kept | {path for path, data in self.files.items() if data is not None and self.scope.eligible(path)})

    def read(self, name):
        return self.files[name] if name in self.files else self.snapshot.read(name)


# --- a record: a tree under a ref, holding a manifest and kept files --------------------------------------------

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


def kept(root, entries, name):
    return git(root, "cat-file", "blob", entries[name]).stdout


# --- the snapshot of an update, which a delete asks for too ----------------------------------------------

def snapshot_ref(note):
    return f"{SNAPSHOT}/{hashlib.sha1(note.encode('utf-8')).hexdigest()[:16]}"


def read_snapshot(root, note):
    """(manifest, {entry: blob id}) of the run under way for `note`, or (None, {}). The manifest is
    {note, head, tools, proposals} and:
      files: {path: entry} as the run found them;  wrote: {path: entry} as the run last left them;
      agent: the sha256 of the note as edit-check last saw it, kept as the entry `agent`, or None, and
      edit_problems: what it found;
      typed: what the user typed on top of those during the run (typed_during);
      rename: the path the note lands at, or None;
      pictures: {path: sha256} of what the run drew and placed in the vault;
      adding: {path: [entry or None, sha256 or None]} of what a landing is writing, and
      attempt: the commit it is about to make, or None (attempt.py); proposals.settle reads both."""
    manifest, entries = read_tree(root, snapshot_ref(note))
    if manifest is not None:  # a snapshot of an older version lacks the newer keys
        manifest = {"tools": [], "proposals": [], "edit_problems": [], "wrote": {}, "typed": [], "adding": {}, "attempt": None, "rename": None,
                    "pictures": {}, **manifest}
    return manifest, entries
