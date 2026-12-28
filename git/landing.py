"""zkfy's side of a landing. Every git step that commits, pushes, opens a pull request or moves the base
branch is agent-flow's (`agent-flow land`, docs/ADR/0010-landing-through-agent-flow.md); this module calls
it for land.py, mv.py and rm.py, and adds what only zkfy knows: the vault's own
check, which files the ratchet hook may add to a commit, and which run a commit belongs to.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

try:
    import fcntl
except ImportError:  # Windows: landings there are not kept apart
    fcntl = None

PLUGIN = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PLUGIN / folder) for folder in ("git", "tools/links", "scripts")]
import knowledge as K  # noqa: E402
import needs  # noqa: E402

RECORDS = ("refs/note-land", "refs/note-update", "refs/note-delete")  # each ref: a tree whose manifest.json may name its commits


class Refused(Exception):
    """A step's rule said no. `data` joins the JSON beside the reason."""

    def __init__(self, reason, data=None, code=2):
        super().__init__(reason)
        self.reason, self.data, self.code = reason, data or {}, code


_lock = []  # the open lock file of the landing this process does


@contextmanager
def one_at_a_time(root):
    """One landing in a vault at a time, a note's or an update's: each moves the base branch, over several
    agent-flow steps that lock only themselves. `step` hands the lock on, so it outlives a killed script for as
    long as the agent-flow it started still works."""
    with open(root / ".git" / "zkfy-land.lock", "w") as stream:
        try:
            if fcntl:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Refused("another landing is running in this vault; land again when it ends") from None
        _lock.append(stream)
        try:
            yield
        finally:
            _lock.remove(stream)


def require_agent_flow():
    """Refuses while agent-flow cannot land anything. A run asks this where it starts, so the refusal never comes
    after the writing; dropping a run never asks."""
    refusal = needs.refusal("agent-flow")
    if refusal:
        raise Refused(refusal)


def step(root, name, *args, own=()):
    """The result of one `agent-flow land` step; its refusal is raised with what exists by then."""
    require_agent_flow()
    owned = [word for commit in own for word in ("--own", commit)]
    p = subprocess.run([shutil.which("agent-flow"), "land", name, "--repo", str(root), *owned, *map(str, args)],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                       pass_fds=[stream.fileno() for stream in _lock] if fcntl else ())
    try:
        result = json.loads(p.stdout)
    except ValueError:
        said = (p.stderr.strip().splitlines() or [f"exit {p.returncode}"])[0]
        raise Refused(f"agent-flow land {name} gave no result ({said}); a landing needs an agent-flow with "
                      f"`agent-flow land`") from None
    if p.returncode:
        reason = result.pop("error")
        if "commit" in result:  # made, then found wrong: callers tell "nothing was written" by `commits` alone
            result["commits"] = [*own, result.pop("commit")]
        holders = runs_holding(root, result.get("foreign", ()))
        raise Refused(reason + (f". Finish landing {', '.join(holders)} first" if holders else ""), result)
    return result


def runs_holding(root, commits):
    """The pending runs, by name, that made any of `commits`."""
    import attempt  # it needs this module's Refused
    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], stdout=subprocess.PIPE, check=True).stdout.decode("utf-8")
    found = []
    for ref in git("for-each-ref", "--format=%(refname)", *RECORDS).splitlines() if commits else ():
        manifest = json.loads(git("cat-file", "blob", f"{ref}:manifest.json"))
        landing = manifest.get("landing") or {}
        made = {landing.get("commit"), *landing.get("commits", ())}
        if manifest.get("attempt"):
            try:
                made.add(attempt.find(root, manifest["attempt"]))
            except Refused:
                pass
        if made & set(commits):
            found.append(manifest.get("slug") or manifest["note"])
    return sorted(found)


def plan(root, paths, own=(), branch=None):
    """What a landing of `paths` would meet. An agent-flow that cannot land is a problem like any other."""
    try:
        return step(root, "plan", *(("--pr", branch) if branch else ()), "--", *paths, own=own)
    except Refused as e:
        return {"base": None, "branch": branch, "problems": [e.reason]}


def commit(root, paths, message_file, own=(), allow_large=None):
    """One commit of exactly `paths`; its id. The ratchet hook may add the catalogs it rebuilds, nothing else."""
    large = ("--allow-large", allow_large) if allow_large else ()
    made = step(root, "commit", "-F", message_file, *large, "--", *paths, own=own)
    stray = [path for path in made["by_hooks"] if not K.owned_path(path)]
    if stray:
        raise Refused(f"commit {made['commit'][:7]} also holds {', '.join(stray)}, which a hook added; nothing was "
                      f"pushed: look at it with git show --stat {made['commit'][:7]}", {"commits": [*own, made["commit"]]})
    return made["commit"]


def push(root, commits, *ending):
    """These commits to origin, `ending` saying how, after the vault's Verify on what is pushed."""
    check = shlex.join([sys.executable, "-B", str(Path(K.__file__).resolve()), "--vault", str(root),
                        "build", "--check", "--snapshot", "head"])
    return step(root, "push", *ending, "--check", check, "--", *commits)
