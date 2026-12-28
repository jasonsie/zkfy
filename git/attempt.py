"""What tells a landing that was killed around its commit whether that commit was made.

A run records its attempt just before the commit: {head, branch, edits (the ids of the ticked lines), paths: {path: the
blob the commit gives it, or None for a file it removes}}. The commit itself carries no mark, since its message is the
user's.
"""
from __future__ import annotations

from pathlib import Path
import sys

PLUGIN = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PLUGIN / folder) for folder in ("git", "scripts")]
import checkout as C  # noqa: E402

K, Refused = C.K, C.Refused


class Elsewhere(Refused):
    """Another commit holds the run's work, so the run can neither be finished nor undone."""


def blob_at(root, commit, path):
    return C.blob(root, commit, path) or None


def blob_of(root, path, data):
    """The blob git would store for `data` at `path`, after its line-ending conversion and filters."""
    return None if data is None else C.git(root, "hash-object", "--stdin", "--path", path, data=data).stdout.decode().strip()


def branch_of(root):
    return C.out(root, "rev-parse", "--abbrev-ref", "HEAD")


def mark(root, files, edits=()):
    """The attempt to commit `files`, {path: bytes, or None to remove it}; what HEAD holds already is left out."""
    wanted = {path: blob_of(root, path, data) for path, data in files.items()}
    return {"head": C.out(root, "rev-parse", "HEAD"), "branch": branch_of(root), "edits": list(edits),
            "paths": {path: blob for path, blob in sorted(wanted.items()) if blob != blob_at(root, "HEAD", path)}}


def paths_of(root, commit):
    """The files a commit changed, without the catalogs a hook adds to it."""
    names = C.git(root, "diff-tree", "-r", "--root", "--no-commit-id", "--no-renames", "--name-only", "-z", commit).stdout
    return {path for path in names.decode("utf-8").split("\0") if path and not K.owned_path(path)}


def find(root, attempt):
    """The commit the attempt made, or None. Refuses when another commit carries the run's work: undoing the run would
    then change what is committed. Oldest first, since the user may have changed the run's files again after it."""
    paths = attempt["paths"]
    if branch_of(root) != attempt["branch"]:
        raise Refused(f"a landing of this run was killed on {attempt['branch']}; check that branch out first")
    for commit in C.out(root, "rev-list", "--reverse", "--no-merges", f"{attempt['head']}..HEAD").split() if paths else ():
        held = paths_of(root, commit)
        ours = held & set(paths)
        same = {path for path in ours if blob_at(root, commit, path) == paths[path]}
        if held == set(paths) == same:
            return commit
        created = {path for path in ours - same if blob_at(root, attempt["head"], path) is None}
        if (ours and ours == same) or created:
            more = ", ".join(sorted(held ^ set(paths)) or sorted(created))
            raise Elsewhere(f"commit {commit[:7]} holds this run's work, but not as the run made it ({more}); nothing was "
                            f"touched: look at it with git show --stat {commit[:7]}, then end the run with --keep")
    return None


def followed(root, commit):
    """The id `commit` has now: a landing killed while it pushed may have put it on a moved base."""
    if C.git(root, "merge-base", "--is-ancestor", commit, "HEAD", check=False).returncode == 0:
        return commit

    def identity(name):
        return C.out(root, "show", "-s", "--format=%an%n%ae%n%at%n%B", name), paths_of(root, name)

    was = identity(commit)
    for other in C.out(root, "rev-list", "--no-merges", f"{C.out(root, 'merge-base', commit, 'HEAD')}..HEAD").split():
        if identity(other) == was:
            return other
    raise Refused(f"commit {commit[:7]} of this run is not on the checked-out branch any more; bring it back with "
                  f"git cherry-pick {commit[:7]}, then land again")
