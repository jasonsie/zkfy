#!/usr/bin/env python3
"""The mechanical steps of the note-update skill: one eligible note, edited in the primary checkout,
carried through a linked worktree and landed on main.

  resolve NOTE                       the eligible note NOTE names (an exact path, else a basename, else an
                                     alias) and its profile; several matches list the candidates
  state NOTE [--instruction-given]   the case: A (an instruction), B (the note has uncommitted edits in
                                     the primary checkout), C (neither, with the note's own structural
                                     defects to pick fixes from); no other file's status counts.
                                     Also where a stopped run stands, with no state file of its own: its
                                     worktree (git, worktree-guard's records), its owner, whether it is
                                     pushed, its PR (gh, run in the vault), and `next_step`; fetches
                                     origin's base only when a merged PR's commit is missing
  names NOTE                         the branch docs/update-<stem-kebab> (dated when origin has it), the
                                     commit scope, a subject stub
  plan NOTE                          what the plan gate shows: the profile, size-budget warnings, the
                                     inbound links (line, text, the heading each targets) and the links
                                     the primary copy's uncommitted edit already breaks
  edited                             the eligible notes (maps left out) the primary checkout holds modified
                                     in place, for note-refresh: each with its profile, status, the
                                     sections that differ from HEAD and the links the edit breaks
  carry NOTE WORKTREE                copy the primary copy into a linked worktree at the same path and
                                     check the two are byte-identical
  edit-check NOTE WORKTREE [--sha256 S] [--adds KEY ...]
                                     the worktree's copy against the edit's base (the carried copy, sha256
                                     S, or the worktree's HEAD): each section same, changed, added or
                                     removed; frontmatter keys; Src and Link; a clip body; the budget
                                     after. Facts only: `problems` lists rule breaks
  links NOTE WORKTREE                the inbound links the update breaks, from the ratchet's own issues;
                                     `new` marks one the worktree's HEAD does not break
  repoint NOTE WORKTREE --rename OLD NEW ...
                                     rewrite the anchor of each broken link to heading OLD as NEW, the
                                     note's own links included (an empty NEW links the note itself,
                                     except from the note); no link is added or sent to another note
  map-line NOTE WORKTREE --map M --line L --text T
                                     replace line L of map M, which links NOTE, with T: one line, no new link
  commits NOTE WORKTREE [--sha256 S] the edit's changed lines (note, links, map) and whether they pass
                                     the 300-line commit limit together; backlinks (other notes that
                                     gained a link to NOTE, note-refresh only) are a commit of their own
  stage-renames NOTE WORKTREE --rename OLD NEW ...
                                     over the limit, the first commit: HEAD's copy of the note and of each
                                     linking file (maps too) with only the broken links repointed and the
                                     renamed headings renamed; the ratchet's check must pass on it
  stage-carried NOTE WORKTREE --sha256 S [--rename OLD NEW ...]
                                     stage the primary copy, as carried (sha256 S), as the worktree's
                                     index entry, so the hand edit commits before the agent's edit;
                                     with --rename (note-refresh), the links the hand edit broke are
                                     repointed in that copy and in each linking file's HEAD copy, and
                                     the ratchet's check must pass on it
  land-check NOTE                    after the merge: fast-forward the primary checkout to origin's base,
                                     only when the primary copy is clean, byte-identical to the merged
                                     blob, or byte-identical to the note at a commit the merge brought
                                     (then it is updated to the merged blob); otherwise refuse and print
                                     the difference

--vault is the primary checkout, never inferred from the current folder. Each subcommand prints one
JSON object on stdout; a stop also prints its reason on stderr (a diverged land-check, the difference
too). The primary copy is read, never stashed or reset: land-check stages the merged blob so the
fast-forward keeps the file, and writes the file once, only to bring a superseded copy to the merged
blob, after checking it is still what merged.

Exit codes: 0 ok · 1 usage, git or environment · 2 refused, nothing changed ("error" says why) ·
3 resolve found several notes ("candidates"; pick one by its path).
Python 3.9+: the standard library and zkfy's knowledge.py (scope policy, eligible notes, search); git,
and for state, gh and ps, and ai-dotfiles worktree-guard's claim and sidecar records.
"""
from __future__ import annotations

import argparse
import datetime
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
WORK_NAME = re.compile(r"[a-z][a-z0-9]*/[a-z0-9][a-z0-9-]*")  # ai-dotfiles worktree-guard's <type>/<slug>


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


def run_slug(note):
    """The kebab-case stem a run for `note` is named by, or '' when the filename has no ASCII name."""
    return re.sub(r"[^a-z0-9]+", "-", PurePosixPath(note).stem.lower()).strip("-")


def run_branch_pattern(slug):
    """A run's work name: docs/update-<slug>, or the dated one `names` gives when origin had it taken
    (-YYYYMMDD, then -YYYYMMDD-2 ...)."""
    return re.compile(rf"docs/update-{re.escape(slug)}(?:-\d{{8}}(?:-\d+)?)?")


def on_origin(root, branch):
    return bool(out(root, "ls-remote", "--heads", "origin", f"refs/heads/{branch}"))


def process_start(pid):
    p = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else ""


def ancestors():
    """This process's parents up to init: the CLI session that runs the skill is one of them."""
    found, pid = set(), os.getpid()
    for _ in range(64):
        p = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True)
        parent = p.stdout.strip()
        if not parent.isdigit() or int(parent) <= 1:
            break
        pid = int(parent)
        found.add(pid)
    return found


def owner_of(worktree):
    """The live owner of a linked worktree, from ai-dotfiles worktree-guard's claim record (its
    WORKTREE_GUARD_STATE folder), or None. `mine` is true when the owner is the session running this."""
    state = Path(os.environ.get("WORKTREE_GUARD_STATE") or "~/.local/state/ai-dotfiles/worktree-guard").expanduser()
    try:
        claim = json.loads((state / "claims" / (hashlib.sha1(str(worktree).encode()).hexdigest()[:20] + ".json"))
                           .read_text())
    except (OSError, ValueError):
        return None
    pid = claim.get("pid") if isinstance(claim, dict) else None
    if not isinstance(pid, int) or pid <= 1:
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        pass
    if claim.get("started") and process_start(pid) != claim["started"]:
        return None
    return {"cli": str(claim.get("cli", "agent")), "session": str(claim.get("session", "?")), "pid": pid,
            "shared": bool(claim.get("shared")), "mine": pid in ancestors()}


def run_worktrees(root, slug):
    """[(path, work name)] of the linked worktrees under .claude/worktrees that hold a run for this note."""
    folder = (root / ".claude" / "worktrees").resolve()
    found = []
    for line in out(root, "worktree", "list", "--porcelain").splitlines():
        path = Path(line[len("worktree "):]).resolve() if line.startswith("worktree ") else None
        if path is None or path.parent != folder:
            continue
        try:
            work = json.loads((folder / f"{path.name}.json").read_text()).get("work")
        except (OSError, ValueError, AttributeError):
            work = None
        work = work or ("docs/" + path.name[len("docs-"):] if path.name.startswith("docs-") else path.name)
        if run_branch_pattern(slug).fullmatch(work):
            found.append((path, work))
    return found


def pull_requests(root, slug):
    """This note's runs' PRs on GitHub, newest first, asked of gh in the vault's own folder."""
    p = subprocess.run(["gh", "pr", "list", "--state", "all", "--limit", "100",
                        "--json", "number,state,headRefName,mergeCommit,url"],
                       cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode:
        raise GitError("gh pr list: " + ((p.stderr.strip().splitlines() or [f"exit {p.returncode}"])[-1]))
    found = [pr for pr in json.loads(p.stdout or "[]") if run_branch_pattern(slug).fullmatch(pr.get("headRefName", ""))]
    return sorted(found, key=lambda pr: -pr["number"])


def pr_summary(pr):
    return {"number": pr["number"], "state": pr["state"], "url": pr.get("url"),
            "merge_commit": (pr.get("mergeCommit") or {}).get("oid")}


def worktree_step(root, tree, work, note, case, change, slug, run):
    """The next step of a run whose worktree exists. Staging happens only after "approve", so a staged
    change, or a commit, means the diff gate was passed."""
    base = base_branch(root)
    staged = bool(out(tree, "diff", "--cached", "--name-only"))
    unstaged = bool(out(tree, "diff", "--name-only"))
    ahead = int(out(tree, "rev-list", "--count", f"origin/{base}..HEAD") or 0)
    if staged or (ahead and unstaged):
        return "commit", None, None
    if ahead:
        run["pushed"] = on_origin(root, work)
        pr = next((pr for pr in pull_requests(root, slug) if pr["headRefName"] == work), None)
        state = pr and pr["state"]
        return {"OPEN": "approve", "MERGED": "land-check"}.get(state, "ship"), pr, None
    copy, head = K.read_file(tree, note), git(tree, "show", f"HEAD:{note}").stdout
    if copy == head:
        return {"A": "plan-gate", "B": "carry"}.get(case, "fixes"), None, None
    if copy == K.read_file(root, note):  # the carried copy, not edited yet
        return ("plan-gate" if case == "A" else "diff-gate"), None, None
    if change and case == "A":  # stage-carried needs carry's sha256, which only the stopped session had
        return "stop", None, (f"the edit's base cannot be checked after a stop: your copy of {note} has uncommitted "
                              f"edits and the worktree's copy differs from it. Drop the worktree "
                              f"(ai-dotfiles worktree rm {tree.name} --force) and rerun")
    return "diff-gate", None, None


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


def start_step(case):
    """(next step, reason) of a run with nothing done yet: case C picks its fixes first."""
    return {"A": ("plan-gate", None), "B": ("worktree", None)}.get(case, ("fixes", None))


def fresh_step(root, note, case, change, slug):
    """The next step when no worktree holds a run: an open PR is approved; the newest merged one goes to
    the land check while its merge commit is not in HEAD (the land check lands it, or shows how the copy
    diverged); a run landed exactly at HEAD is done in case C; anything else starts anew."""
    for pr in pull_requests(root, slug):
        if pr["state"] == "OPEN":
            return "approve", pr, None
        oid = pr_summary(pr)["merge_commit"]
        if pr["state"] != "MERGED" or not oid:
            continue
        head = out(root, "rev-parse", "HEAD")
        if oid == head and case == "C":
            return "done", pr, None
        if git(root, "cat-file", "-e", f"{oid}^{{commit}}", check=False).returncode:
            git(root, "fetch", "--quiet", "origin", base_branch(root), check=False)  # the merge's objects
        if git(root, "merge-base", "--is-ancestor", oid, head, check=False).returncode:
            return "land-check", pr, None
        break  # landed already: a new run
    step, reason = start_step(case)
    return step, None, reason


def cmd_state(root, args):
    note, _ = note_of(root, args.note)
    change = tracked_change(root, note)
    case = "A" if args.instruction_given else ("B" if change else "C")
    result = {"note": note, "case": case, "dirty": bool(change), "status": change,
              "instruction_given": args.instruction_given}
    slug = run_slug(note)
    trees = run_worktrees(root, slug) if slug else []
    if len(trees) > 1:
        raise Refused(f"several worktrees hold a run for {note}: {', '.join(p.name for p, _ in trees)}; "
                      f"remove all but one (ai-dotfiles worktree rm <name>)")
    run, pr, reason = None, None, None
    if trees:
        tree, work = trees[0]
        owner = owner_of(tree)
        run = {"branch": work, "worktree": str(tree), "owner": owner}
        if owner and not owner["mine"] and not owner["shared"]:  # a shared worktree any session may use
            step = "owned"
            reason = (f"{owner['cli']} session {owner['session'][:8]} owns {tree.name}; finish the run there, "
                      f"or wait for that session to end. No takeover")
        else:
            step, pr, reason = worktree_step(root, tree, work, note, case, change, slug, run)
    elif slug:
        step, pr, reason = fresh_step(root, note, case, change, slug)
        if pr:
            run = {"branch": pr["headRefName"], "worktree": None, "owner": None}
    else:
        step, reason = start_step(case)
    if run is not None:
        run["pr"] = pr_summary(pr) if pr else None
        run.setdefault("pushed", bool(pr))
    if case == "C":  # the note's defects become the fixes to pick from, then the run goes on as case A
        result["defects"] = defects_of(root, note)
        if step == "fixes" and not any(d["pickable"] for d in result["defects"]):
            step = "stop"
            reason = f"{note} has no structural defects to fix here; give an instruction for what should change"
    return {**result, "run": run, "next_step": step, **({"reason": reason} if reason else {})}


def cmd_names(root, args):
    note, _ = note_of(root, args.note)
    parts = PurePosixPath(note).parts
    slug = run_slug(note)
    branch = f"docs/update-{slug}"
    if not slug or not WORK_NAME.fullmatch(branch):
        raise Refused(f"{note}: its filename gives no ASCII branch name; name the worktree by hand "
                      f"(ai-dotfiles worktree new docs/update-<slug>)")
    if on_origin(root, branch):  # another change already took the name
        today = datetime.date.today().strftime("%Y%m%d")
        dated = [f"{branch}-{today}", *(f"{branch}-{today}-{n}" for n in range(2, 10))]
        branch = next((b for b in dated if not on_origin(root, b)), None)
        if branch is None:
            raise Refused(f"docs/update-{slug} and its dated names for today are all taken on origin")
    top = parts[0] if len(parts) > 1 else ""
    scope = re.sub(r"[^a-z0-9]+", "-", re.sub(r"^\d+\.", "", top).lower()).strip("-") or "vault"
    return {"note": note, "branch": branch, "scope": scope, "subject_stub": f"docs({scope}): "}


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
                      "sections": changed, "broken_by_edit": broken_by_edit(now, head, note)})
    return {"edited": found}


def linked_worktree(root, value):
    """`value` as a linked worktree of the primary checkout `root`."""
    try:
        path = Path(value).expanduser().resolve(strict=True)
        top = Path(out(path, "rev-parse", "--show-toplevel")).resolve()
        common = Path(out(path, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    except (OSError, GitError):
        raise Refused(f"{value} is not a git worktree") from None
    if top != path or path == root or common != (root / ".git").resolve():
        raise Refused(f"{value} is not a linked worktree of {root}")
    return path


def cmd_carry(root, args):
    note, _ = note_of(root, args.note)
    tree = linked_worktree(root, args.worktree)
    primary_head, tree_head = blob(root, "HEAD", note), blob(tree, "HEAD", note)
    if not primary_head:
        raise Refused(f"{note} is not on the primary checkout's branch")
    if primary_head != tree_head:
        raise Refused(f"{note} differs between the primary checkout's HEAD and the worktree's HEAD "
                      f"(it changed on the base branch since your copy's base); carrying would undo that change")
    source = K.safe_path(root, note)
    data = K.read_file(root, note)
    target = K.safe_path(tree, note)
    if target.is_file() and target.read_bytes() == data:
        carried = False
    else:
        if not target.is_file() or file_blob(tree, note) != tree_head:
            raise Refused(f"the worktree's copy of {note} has edits of its own; carry never overwrites them")
        write_atomic(target, data, mode_from=source)
        carried = True
    copy = target.read_bytes()
    result = {"note": note, "worktree": str(tree), "carried": carried, "identical": copy == data,
              "sha256": sha256(data)}
    if copy != data:
        raise Refused(f"the worktree's copy of {note} is not byte-identical to the primary copy", result)
    return result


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


def carried_copy(root, note, sha):
    """The primary copy, still as carried (sha256 `sha`), or a refusal."""
    data = K.read_file(root, note)
    if sha256(data) != sha:
        raise Refused(f"{note} in the primary checkout changed since the carry, so the edit no longer builds on "
                      f"it; nothing was staged. Drop the worktree and rerun", {"sha256": sha256(data)})
    return data


def edit_base(root, tree, note, sha):
    """The edit's base: the carried copy (checked by its sha256), or the note at the worktree's HEAD."""
    return carried_copy(root, note, sha) if sha else git(tree, "show", f"HEAD:{note}").stdout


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
    tree = linked_worktree(root, args.worktree)
    # The edit's base: the carried copy, or the note as the worktree's HEAD has it; never the primary copy
    # as it is now, which may hold typing done after the run began.
    old_data = edit_base(root, tree, note, args.sha256)
    new_data = K.read_file(tree, note)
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
    return {"note": note, "worktree": str(tree),
            "frontmatter": "same" if frontmatter_block(old_data) == frontmatter_block(new_data) else "changed",
            "keys": keys, "provenance_changed": provenance, "sections": found, "profile": profile,
            "budget": budget(new, scope), "problems": problems}


def cmd_stage_carried(root, args):
    note, scope = note_of(root, args.note)
    tree = linked_worktree(root, args.worktree)
    data = carried_copy(root, note, args.sha256)
    if not args.rename:
        oid = out(root, "hash-object", "-w", f"--path={note}", "--", str(K.safe_path(root, note)))
        entry = index_entry(tree, note)
        git(tree, "update-index", "--cacheinfo", entry[0] if entry else "100644", oid, note)
        return {"note": note, "worktree": str(tree), "staged": oid, "sha256": args.sha256}
    # note-refresh's first commit: the hand edit, with the links it broke repointed in it and in each linking
    # note's HEAD copy, so the ratchet passes it; the refresh and any backlink wait for later commits.
    corpus = K.Corpus(K.Snapshot(tree))
    renames = anchor_renames(args.rename)
    oid = stage_bytes(tree, note, "".join(repointed_lines(corpus, note, data, note, renames)[1]).encode("utf-8"))
    links = []
    for path in sorted(worktree_changes(tree, note, scope)):
        head = git(tree, "show", f"HEAD:{path}").stdout
        fixed = "".join(repointed_lines(corpus, path, head, note, renames)[1]).encode("utf-8")
        if fixed != head:
            stage_bytes(tree, path, fixed)
            links.append(path)
    refuse_unless_ratchet_passes(tree, [note, *links], "your edit and its link fixes")
    return {"note": note, "worktree": str(tree), "staged": oid, "sha256": args.sha256, "links": links}


def cmd_links(root, args):
    note, _ = note_of(root, args.note)
    tree = linked_worktree(root, args.worktree)
    now = K.Corpus(K.Snapshot(tree))
    before = anchor_breaks(K.Corpus(K.Snapshot(tree, "head")), note)  # what the ratchet compares with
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
    tree = linked_worktree(root, args.worktree)
    corpus = K.Corpus(K.Snapshot(tree))
    headings = {K.anchor_slug(h) for _, h in corpus.notes[note].headings}
    for _, new in args.rename:
        if new and K.anchor_slug(new) not in headings:
            raise Refused(f"{new!r} is not a heading of {note} in the worktree")
    renames = anchor_renames(args.rename)
    edits, left = defaultdict(list), []
    for path, (line, link, text), status in inbound_sites(corpus, note, own=True):
        new_text = rename_anchor(text, renames) if status == "anchor" else None
        if new_text is not None:
            edits[path].append((line, text, new_text))
        elif status == "anchor":
            left.append({"from": path, "line": line, "link": link})
    originals = {path: K.read_file(tree, path) for path in edits}
    for path, changes in edits.items():
        raw = originals[path].decode("utf-8").splitlines(keepends=True)
        for line, old, new in changes:
            if old not in raw[line - 1]:
                raise Refused(f"{path}:{line}: the link {old!r} is not on that line as read; nothing was written")
            raw[line - 1] = raw[line - 1].replace(old, new, 1)
        write_atomic(K.safe_path(tree, path), "".join(raw).encode("utf-8"))
    after = K.Corpus(K.Snapshot(tree))

    def targets(c, path):
        return sorted(tuple(c.resolve(t, path)[1]) for t in c.notes[path].links)

    still = {(p, link) for p, link in anchor_breaks(after, note) if p in edits} - {(x["from"], x["link"]) for x in left}
    moved = [path for path in edits if targets(corpus, path) != targets(after, path)]
    if still or moved:
        for path, data in originals.items():
            write_atomic(K.safe_path(tree, path), data)
        raise Refused(f"repointing would leave links broken or point them elsewhere ({sorted(still) or moved}); "
                      f"every file was put back")
    return {"note": note, "repointed": [{"from": path, "line": line, "old": old, "new": new}
                                        for path, changes in edits.items() for line, old, new in changes],
            "files": sorted(edits), "left": left}


def cmd_map_line(root, args):
    note, scope = note_of(root, args.note)
    tree = linked_worktree(root, args.worktree)
    path = note_path(root, scope, args.map)
    if not scope.is_map(path):
        raise Refused(f"{path} is not a map; note-update changes one map line only")
    corpus = K.Corpus(K.Snapshot(tree))
    if path not in corpus.notes:
        raise Refused(f"no map at {path}")
    data = K.read_file(tree, path)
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
    write_atomic(K.safe_path(tree, path), new_data)
    return {"note": note, "map": path, "line": args.line, "old": old.rstrip("\r\n"), "new": args.text}


def changed_lines(old, new):
    """Lines added plus lines deleted between two versions, as a diff counts them."""
    a, b = old.decode("utf-8", "replace").splitlines(), new.decode("utf-8", "replace").splitlines()
    return sum((i2 - i1) + (j2 - j1) for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False)
               .get_opcodes() if op != "equal")


def worktree_changes(tree, note, scope):
    """{path: changed lines} of the worktree's tracked changes to eligible notes other than `note`."""
    found = {}
    for row in git(tree, "diff", "--numstat", "-z", "--no-renames", "HEAD").stdout.split(b"\0"):
        if row:
            added, deleted, path = row.decode("utf-8").split("\t", 2)
            if path != note and scope.eligible(path):
                found[path] = (int(added) if added.isdigit() else 0) + (int(deleted) if deleted.isdigit() else 0)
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


def cmd_commits(root, args):
    note, scope = note_of(root, args.note)
    tree = linked_worktree(root, args.worktree)
    others = worktree_changes(tree, note, scope)
    maps = sorted(p for p in others if scope.is_map(p))
    now, head = K.Corpus(K.Snapshot(tree)), K.Corpus(K.Snapshot(tree, "head"))
    # A backlink file holds a link to `note` that HEAD lacks, compared link by link with anchors dropped,
    # not by count, so one link gained and another lost still counts. It stays in `links` too when it also
    # holds a repoint (a link whose anchor alone changed), which lands in an earlier commit.
    backlinks, repointed = [], set()
    for path in sorted(p for p in others if p not in maps):
        old, new = links_to(head, path, note), links_to(now, path, note)
        if by_anchorless(new) - by_anchorless(old):
            backlinks.append(path)
            if set(by_anchorless(old - new)) & set(by_anchorless(new - old)):
                repointed.add(path)
    links = sorted(p for p in others if p not in maps and (p not in backlinks or p in repointed))
    lines = {"note": changed_lines(edit_base(root, tree, note, args.sha256), K.read_file(tree, note)),
             "links": sum(others[p] for p in links if p not in backlinks), "map": sum(others[p] for p in maps),
             "backlinks": sum(others[p] for p in backlinks)}  # a shared file's lines count here
    lines["total"] = sum(lines.values())
    return {"note": note, "lines": lines, "limit": COMMIT_LINE_LIMIT,  # backlinks are always a commit of their own
            "split": lines["total"] - lines["backlinks"] > COMMIT_LINE_LIMIT,
            "files": {"links": links, "map": maps, "backlinks": backlinks}}


def cmd_stage_renames(root, args):
    note, scope = note_of(root, args.note)
    tree = linked_worktree(root, args.worktree)
    corpus = K.Corpus(K.Snapshot(tree))  # resolves HEAD's link targets against the edited note
    renames = anchor_renames(args.rename)
    staged, renamed = [], []
    for path in [note, *sorted(worktree_changes(tree, note, scope))]:
        head = git(tree, "show", f"HEAD:{path}").stdout
        # The first commit's copy: HEAD's, with each link the edit broke repointed as repoint did; an
        # approved map line and the rest of the edit wait for the second commit.
        parsed, raw = repointed_lines(corpus, path, head, note, renames)
        if path == note:  # a renamed heading takes its new name; a removed one stays until the second commit
            kept = {K.anchor_slug(h) for _, h in parsed.headings}
            for number, heading in parsed.headings:
                new = renames.get(K.anchor_slug(heading))
                if new and K.anchor_slug(new) not in kept:
                    line = raw[number - 1]
                    raw[number - 1] = re.match(r"#{1,6}\s+", line)[0] + new + line[len(line.rstrip("\r\n")):]
                    renamed.append({"old": heading, "new": new})
        data = "".join(raw).encode("utf-8")
        if path == note or data != head:
            stage_bytes(tree, path, data)
            staged.append(path)
    refuse_unless_ratchet_passes(tree, staged, "the renames and link fixes")
    return {"note": note, "staged": staged, "renamed": renamed}


def repointed_lines(corpus, path, data, note, renames):
    """`data`, a copy of `path`, parsed, and its lines with each link that reaches a heading `note` no
    longer has repointed by `renames` (anchor_renames), as repoint does; nothing else changes."""
    parsed = K.Note.parse(path, data, corpus.scope)
    raw = data.decode("utf-8").splitlines(keepends=True)
    for number, link, text in parsed.sites:
        status, hits = corpus.resolve(link, path)
        new_text = rename_anchor(text, renames) if hits == [note] and status == "anchor" else None
        if new_text is not None:
            raw[number - 1] = raw[number - 1].replace(text, new_text, 1)
    return parsed, raw


def stage_bytes(tree, path, data):
    """Stage `data` as `path` in the worktree's index, leaving its working copy as it is."""
    oid = git(tree, "hash-object", "-w", f"--path={path}", "--stdin", data=data).stdout.decode().strip()
    entry = index_entry(tree, path)
    git(tree, "update-index", "--cacheinfo", entry[0] if entry else "100644", oid, path)
    return oid


def refuse_unless_ratchet_passes(tree, staged, what):
    """The ratchet's own check of the index, without staging catalogs; a new issue unstages `staged`."""
    report, _ = K.run_hook(tree, "report-only")
    if report["new_issues"]:
        git(tree, "restore", "--staged", "--", *staged)
        raise Refused(f"{what} alone still break {len(report['new_issues'])} link(s); "
                      f"repoint them first. Nothing stays staged", {"new_issues": report["new_issues"]})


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


def cmd_land_check(root, args):
    note, _ = note_of(root, args.note)
    base = base_branch(root)
    git(root, "fetch", "--quiet", "origin", base)
    ref = git(root, "symbolic-ref", "--quiet", "HEAD", check=False).stdout.decode().strip()
    if ref != f"refs/heads/{base}":
        on = ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else "a detached HEAD"
        raise Refused(f"the primary checkout is on {on}, not {base}")
    head, tip = out(root, "rev-parse", "HEAD"), out(root, "rev-parse", f"origin/{base}")
    merged = blob(root, f"origin/{base}", note)
    if not merged:
        raise Refused(f"origin/{base} has no {note}")
    change = tracked_change(root, note)
    copy = file_blob(root, note)
    # A copy that matches the note at a commit the merge brought landed too, under later commits (the
    # hand edit's own commit in a case-A run on a dirty note): it is brought to the merged blob.
    landed = {blob(root, c, note) for c in out(root, "log", "--format=%H", f"{head}..{tip}", "--", note).split()}
    superseded = bool(change) and copy != merged and copy in landed
    result = {"note": note, "base": base, "from": head, "to": tip, "dirty": bool(change),
              "identical": copy == merged, "superseded": superseded}
    if change and copy != merged and not superseded:
        old = git(root, "cat-file", "blob", merged).stdout.decode("utf-8", "replace").splitlines(keepends=True)
        new = K.read_file(root, note).decode("utf-8", "replace").splitlines(keepends=True)
        diff = "".join(difflib.unified_diff(old, new, f"origin/{base}:{note}", f"{note} (primary copy)"))
        raise Refused(f"{note} in the primary checkout differs from what merged; nothing was touched",
                      {**result, "difference": diff})
    if head != tip and git(root, "merge-base", "--is-ancestor", head, tip, check=False).returncode:
        raise Refused(f"{base} has commits origin/{base} lacks; nothing was touched")
    incoming = paths_of(root, "diff", "--name-only", "-z", "--no-renames", head, tip)
    uncommitted = (paths_of(root, "diff", "--name-only", "-z", "--no-renames")
                   | paths_of(root, "diff", "--name-only", "-z", "--no-renames", "--cached")
                   | paths_of(root, "ls-files", "-z", "--others", "--exclude-standard"))
    clash = sorted((incoming & uncommitted) - {note})
    if clash:
        raise Refused(f"uncommitted changes in {', '.join(clash[:3])} would block the fast-forward; "
                      f"nothing was touched", {**result, "clash": clash})
    entry = None
    if change and head != tip:
        # Stage the merged blob: the fast-forward then keeps the file as it is instead of refusing.
        entry = index_entry(root, note)
        mode = out(root, "ls-tree", tip, "--", note).split()[0]
        git(root, "update-index", "--cacheinfo", mode, merged, note)
    if head != tip:
        p = git(root, "merge", "--ff-only", "--quiet", f"origin/{base}", check=False)
        if p.returncode:
            if entry:  # the index entry as the run found it, the user's own staging included
                git(root, "update-index", "--cacheinfo", entry[0], entry[1], note)
            why = (p.stderr or p.stdout).decode(errors="replace").strip().splitlines()
            raise GitError(f"git refused the fast-forward: {why[0] if why else p.returncode}; "
                           f"the primary copy is as it was")
    if superseded:
        path = K.safe_path(root, note)
        if file_blob(root, note) != copy:
            raise Refused(f"{note} changed during the land check; {base} is at the merge and your copy is "
                          f"left as it is", {**result, "fast_forwarded": head != tip})
        write_atomic(path, git(root, "cat-file", "--filters", f"{tip}:{note}").stdout)
    left = status_of(root, note)
    return {**result, "fast_forwarded": head != tip, "restored": bool(change) and not left, "status": left}


# --- the command line ------------------------------------------------------------------------------

COMMANDS = {"resolve": cmd_resolve, "state": cmd_state, "names": cmd_names, "plan": cmd_plan,
            "edited": cmd_edited,
            "carry": cmd_carry, "edit-check": cmd_edit_check, "links": cmd_links, "repoint": cmd_repoint,
            "map-line": cmd_map_line, "commits": cmd_commits, "stage-renames": cmd_stage_renames,
            "stage-carried": cmd_stage_carried, "land-check": cmd_land_check}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vault", required=True, help="the vault's primary checkout; never inferred from cwd")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("resolve").add_argument("note", help="a path, a filename without its folder, or an alias")
    sub.add_parser("edited", help="the eligible notes, maps left out, modified in the primary checkout")
    for name in ("names", "plan", "land-check"):
        sub.add_parser(name).add_argument("note", help="the note's exact vault-relative path, as resolve gives it")
    s = sub.add_parser("state")
    s.add_argument("note")
    s.add_argument("--instruction-given", action="store_true", help="the user gave an instruction (case A)")
    c = sub.add_parser("carry")
    c.add_argument("note")
    c.add_argument("worktree", help="the linked worktree the note is carried into")
    check = sub.add_parser("edit-check")
    check.add_argument("note")
    check.add_argument("worktree", help="the linked worktree holding the edited copy")
    check.add_argument("--sha256", help="carry's sha256, when the edit builds on a carried copy")
    check.add_argument("--adds", action="append", metavar="KEY",
                       help="a frontmatter key a picked case-C fix adds; repeatable")
    command = sub.add_parser("links")
    command.add_argument("note")
    command.add_argument("worktree")
    command = sub.add_parser("commits")
    command.add_argument("note")
    command.add_argument("worktree")
    command.add_argument("--sha256", help="carry's sha256 in case A on a dirty note: the user's commit comes first")
    for name in ("repoint", "stage-renames"):
        command = sub.add_parser(name)
        command.add_argument("note")
        command.add_argument("worktree")
        command.add_argument("--rename", nargs=2, action="append", required=True, metavar=("OLD", "NEW"),
                             help="a heading the edit renamed (NEW) or removed (NEW empty); repeatable")
    line = sub.add_parser("map-line")
    line.add_argument("note")
    line.add_argument("worktree")
    line.add_argument("--map", required=True, help="the map's vault-relative path")
    line.add_argument("--line", required=True, type=int, help="the 1-based line that links NOTE")
    line.add_argument("--text", required=True, help="the line's new text")
    stage = sub.add_parser("stage-carried")
    stage.add_argument("note")
    stage.add_argument("worktree")
    stage.add_argument("--sha256", required=True, help="the sha256 carry reported")
    stage.add_argument("--rename", nargs=2, action="append", metavar=("OLD", "NEW"),
                       help="note-refresh: a heading the hand edit renamed (NEW) or removed (NEW empty); "
                            "the links it broke are repointed in the same commit; repeatable")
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
