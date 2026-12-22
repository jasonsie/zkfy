#!/usr/bin/env python3
"""A stand-in for `agent-flow land`: the part of its contract zkfy uses, on real repositories, with GitHub
played on the bare origin. $FAKE_GH holds origin.git, prs.json, and `fail-merge`, which stops a landing
at its merge. tests/agent_flow.py puts it on PATH, or the real agent-flow when it is given one.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

HOME = Path(os.environ["FAKE_GH"])
PRS = HOME / "prs.json"
BASE = "main"


class Stop(Exception):
    pass


def run(*args):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return p.returncode, p.stdout.strip("\n"), p.stderr.strip()


def git(*args):
    code, out, err = run("git", "-c", "core.quotePath=false", *args)
    if code:
        raise Stop(f"git {args[0]}: {err}")
    return out


def origin(*args):
    return git("--git-dir", str(HOME / "origin.git"), "-c", "user.name=GitHub", "-c", "user.email=g@example.invalid", *args)


def paths(*args):
    return sorted(p for p in git(*args, "-z").split("\0") if p)


def ahead():
    return git("rev-list", "--reverse", f"origin/{BASE}..HEAD").split()


def behind():
    return int(git("rev-list", "--count", f"HEAD..origin/{BASE}"))


def landed(commits):
    return all(run("git", "merge-base", "--is-ancestor", c, f"origin/{BASE}")[0] == 0 for c in commits)


def refuse_off_base():
    on = git("branch", "--show-current")
    if on != BASE:
        raise Stop(f"base: the main checkout is on {on or 'a detached HEAD'}, not {BASE}; a landing starts from {BASE}")


def refuse_foreign(own, found):
    foreign = [c for c in ahead() if c not in (own or ())]
    if foreign:
        found["foreign"] = foreign
        raise Stop(f"base: {BASE} holds {len(foreign)} commit(s) origin lacks that are not this landing's")


def refuse_staged():
    staged = paths("diff", "--cached", "--name-only", "--no-renames")
    if staged:
        raise Stop(f"files: already staged: {', '.join(staged)}")


def branch_for(name, tip):
    for candidate in (name, f"{name}-{time.strftime('%Y%m%d')}"):
        tag = "refs/tags/archive/" + candidate.split("/", 1)[1]
        held = [line.split()[0] for line in
                git("ls-remote", "origin", f"refs/heads/{candidate}", tag, tag + "^{}").splitlines()]
        if not held or tip in held:
            return candidate
    raise Stop(f"branch: origin has {name} and its dated name")


def plan(args, found):
    git("fetch", "-q", "origin", BASE)
    found.update(base=BASE, on=git("branch", "--show-current"), ahead=len(ahead()), behind=behind(), fetched=True,
                 branch=branch_for(args.pr, (args.own or [""])[-1]) if args.pr else None, problems=[])
    for check in (refuse_off_base, lambda: refuse_foreign(args.own, found), refuse_staged):
        try:
            check()
        except Stop as stop:
            found["problems"].append(str(stop))


def sync(args, found):
    refuse_off_base()
    git("fetch", "-q", "origin", BASE)
    refuse_foreign(args.own, found)
    code, _, err = run("git", "merge", "-q", "--ff-only", f"origin/{BASE}")
    if code:
        raise Stop(f"sync: {BASE} stays behind origin/{BASE}: {err}")
    found.update(base=BASE, head=git("rev-parse", "HEAD"))


def commit(args, found):
    refuse_off_base()
    refuse_foreign(args.own, found)
    refuse_staged()
    git("add", "--", *args.names)
    ours = paths("diff", "--cached", "--name-only", "--no-renames")
    lines = sum(int(n) for row in git("diff", "--cached", "--numstat", "--no-renames").splitlines()
                for n in row.split("\t")[:2] if n != "-")
    allowed = args.allow_large and (lines <= 600 or "\nLarge-commit: " in Path(args.F).read_text(encoding="utf-8"))
    code, out, err = (1, "", "") if lines > 300 and not allowed else run("git", "commit", "-q", "-F", args.F)
    if code:
        git("restore", "--staged", "--", *paths("diff", "--cached", "--name-only", "--no-renames"))
        raise Stop(f"commit: git refused it: {err or out}" if err or out else f"small-commits: {lines} lines: over 300.")
    found["commit"] = git("rev-parse", "HEAD")
    held = paths("diff-tree", "--no-commit-id", "--name-only", "-r", "--no-renames", "HEAD")
    found.update(files=ours, by_hooks=[p for p in held if p not in ours])
    lost = [p for p in ours if p not in held]
    if lost:
        raise Stop(f"commit: {found['commit'][:7]} lacks {', '.join(lost)}; look at it before it is pushed")


def send(ref, check, found):
    if behind():
        before = ahead()
        if run("git", "rebase", "-q", "--autostash", f"origin/{BASE}")[0]:
            git("rebase", "--abort")
            raise Stop(f"rebase: origin/{BASE} moved and conflicts with the commits. The commits stay here, not pushed")
        moved = dict(zip(before, ahead()))
        found.update(commits=[moved[c] for c in found["commits"]], rebased=True)
    code, out, err = run("bash", "-c", check)
    if code:
        raise Stop(f"check: {err or out}")
    code, _, err = run("git", "push", "-q", "origin", f"HEAD:refs/heads/{ref}")
    if code:
        raise Stop(f"push: origin refused {ref}: {err}")


def through_pull_request(args, found):
    branch = branch_for(args.pr, found["commits"][-1])
    prs = json.loads(PRS.read_text()) if PRS.exists() else []
    pushed = git("ls-remote", "origin", f"refs/heads/{branch}")
    if not pushed and not landed(found["commits"]):
        if not args.title or not args.body_file:
            raise Stop("pr: --title and --body-file are needed to open the pull request (matt-pr skill)")
        send(branch, args.check, found)
    found["branch"] = branch
    pr = next((pr for pr in prs if pr["headRefName"] == branch), None)
    if not pr:
        pr = {"url": f"https://github.com/o/r/pull/{len(prs) + 7}", "headRefName": branch, "title": args.title}
        PRS.write_text(json.dumps([*prs, pr]))
    found["pr"] = pr["url"]
    if landed(found["commits"]):
        return
    if (HOME / "fail-merge").exists():
        raise Stop("merge: checks pending")
    tip = origin("rev-parse", branch)
    origin("tag", "-a", "-m", "archive", "archive/" + branch.split("/", 1)[1], tip)
    merge = origin("commit-tree", f"{tip}^{{tree}}", "-p", BASE, "-p", tip, "-m", "merge")
    origin("update-ref", f"refs/heads/{BASE}", merge)
    origin("update-ref", "-d", f"refs/heads/{branch}")


def push(args, found):
    found.update(base=BASE, commits=args.names, branch=None, pr=None, rebased=False)
    refuse_off_base()
    git("fetch", "-q", "origin", BASE)
    refuse_foreign(args.names, found)
    if args.pr:
        through_pull_request(args, found)
    elif not landed(args.names):
        send(BASE, args.check, found)
    git("fetch", "-q", "origin", BASE)
    run("git", "merge", "-q", "--ff-only", f"origin/{BASE}")
    found["level"] = git("rev-parse", "HEAD") == git("rev-parse", f"origin/{BASE}")


def main():
    step = sys.argv[2]  # after "land"
    parser = argparse.ArgumentParser()
    for flag in ("--repo", "-F", "--allow-large", "--pr", "--title", "--body-file", "--reviewer", "--check"):
        parser.add_argument(flag)
    parser.add_argument("--own", action="append")
    parser.add_argument("--direct", action="store_true")
    parser.add_argument("names", nargs="*")
    args = parser.parse_args(sys.argv[3:])
    os.chdir(args.repo)
    found = {}
    try:
        {"plan": plan, "sync": sync, "commit": commit, "push": push}[step](args, found)
    except Stop as stop:
        found["error"] = str(stop)
        print(f"land {step} stopped at {stop}", file=sys.stderr)
    print(json.dumps(found))
    return int("error" in found)


if __name__ == "__main__":
    sys.exit(main())
