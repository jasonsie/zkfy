"""What tells a landing that was killed around its commit whether that commit was made.

A run records its attempt just before the commit: {head, edits (the ids of the ticked lines), paths: {path: sha256 of
what the commit gives it, or None for a file it removes}}. The commit itself carries no mark, since its message is the
user's.
"""
from __future__ import annotations

from pathlib import Path
import sys

PLUGIN = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PLUGIN / folder) for folder in ("git", "scripts")]
import checkout as C  # noqa: E402

K, Refused = C.K, C.Refused


def sha_at(root, commit, path):
    return C.sha256(C.git(root, "show", f"{commit}:{path}").stdout) if C.blob(root, commit, path) else None


def mark(root, files, edits=()):
    """The attempt to commit `files`, {path: bytes, or None to remove it}; what HEAD holds already is left out."""
    wanted = {path: None if data is None else C.sha256(data) for path, data in files.items()}
    return {"head": C.out(root, "rev-parse", "HEAD"), "edits": list(edits),
            "paths": {path: sha for path, sha in sorted(wanted.items()) if sha != sha_at(root, "HEAD", path)}}


def paths_of(root, commit):
    """The files a commit changed, without the catalogs a hook adds to it."""
    names = C.git(root, "diff-tree", "-r", "--root", "--no-commit-id", "--no-renames", "--name-only", "-z", commit).stdout
    return {path for path in names.decode("utf-8").split("\0") if path and not K.owned_path(path)}


def find(root, attempt):
    """The commit the attempt made, or None. Refuses when another commit carries the run's work: undoing the run would
    then change what is committed."""
    paths = attempt["paths"]
    for commit in C.out(root, "rev-list", "--no-merges", f"{attempt['head']}..HEAD").split() if paths else ():
        held = paths_of(root, commit)
        ours = held & set(paths)
        same = {path for path in ours if sha_at(root, commit, path) == paths[path]}
        if held == set(paths) == same:
            return commit
        created = {path for path in ours - same if sha_at(root, attempt["head"], path) is None}
        if (ours and ours == same) or created:
            more = ", ".join(sorted(held ^ set(paths)) or sorted(created))
            raise Refused(f"commit {commit[:7]} holds this run's work, but not as the run made it ({more}); nothing was "
                          f"touched: look at it with git show --stat {commit[:7]}")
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
