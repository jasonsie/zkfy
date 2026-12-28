#!/usr/bin/env python3
"""The mechanical steps of the mv skill: one eligible note, edited in place in the vault's
primary checkout, reviewed in the user's editor, then committed and pushed to the base branch.

  resolve NOTE                       the eligible note NOTE names (an exact path, else a basename, else an
                                     alias) and its profile; several matches list the candidates
  edited                             the eligible notes (maps left out) the primary checkout holds modified
                                     in place, those holding `<r:` instruction markers first: each with its
                                     profile, status, marker count, the sections that differ from HEAD and
                                     the links the edit breaks
  state NOTE [--instruction-given]   the case: A (an instruction, a named tool, or `<r:` markers in the
                                     note), B (a hand edit with no markers), C (nothing was asked yet, with
                                     the note's own structural defects); the snapshot, if a run is under
                                     way, with its tools and proposals; and `next_step`
  plan NOTE                          the profile, size-budget warnings, the inbound links (line, text, the
                                     heading each targets), the links the uncommitted edit breaks, and
                                     `landing`: the base branch and the problems a landing would stop at
  snapshot NOTE [--tools T,...]      keep the note's bytes as they are now, before any edit, under
                                     refs/note-update/<id> (a tree, so git never prunes it), and the tools
                                     the user asked for: links, lint, diagram, metadata, or all
  edit-check NOTE [--adds KEY ...]   the note now against its snapshot: each section same, changed, added or
  [--tools T,...]                    removed; frontmatter keys; Src and Link; a clip body; markers left; the
                                     budget after. Records the note as the agent left it, and tools the user
                                     named since the snapshot. `problems` lists rule breaks
  links NOTE                         the inbound links the update breaks, from the ratchet's own issues;
                                     `new` marks one HEAD does not break
  repoint NOTE --rename OLD NEW ...  rewrite the anchor of each broken link to heading OLD as NEW, the
                                     note's own links included (an empty NEW links the note itself,
                                     except from the note); every file it writes is tracked first
  propose NOTE --file JSON           replace the lines the run would add to other notes: a list of {path, kind
                                     (backlink or map), text (one line)} with heading (append to that
                                     section), after (insert below that exact line) or, on a map, replace
                                     (that exact line, whose links the new one keeps). Each line links the
                                     note, and every link in it resolves. Nothing is written
  picture NOTE --file SVG | --clear  copy a picture drawn for the note into raw/assets/<note>/ and return its embed.
                                     It lands in the note's commit, and goes when the run is dropped
  rename NOTE --to PATH | --clear    hold a new name or folder for the note; a bare filename keeps its folder.
                                     Nothing is renamed until the landing. Refuses a name that is taken or
                                     breaks the naming rule, a folder that is not there, and a move that would
                                     break a relative link
  review NOTE                        what the review gate shows: the user's own edit (`typed`) and the run's
                                     (`changes`) as two differences, here and in each other file it changed;
                                     the proposed lines, the lint, the commit's size, `problems` (every
                                     reason a landing would stop), `edit_problems` (the rule breaks the last
                                     edit-check found, which do not stop it) and the `fingerprint` of it all
  restore NOTE [--force]             put back every file the snapshot holds, byte for byte, and drop it;
                                     refuses when the user typed in one during the run, unless --force
  land NOTE --approved FINGERPRINT --message-file F [--edits IDS] [--allow-large REASON]
                                     after the user's approve: bring the base branch level with origin,
                                     refuse when the change is no longer the one approved, add
                                     the ticked lines (IDS: all, none, or 1,3), commit them with the note and
                                     the files the run changed as one commit, push it straight to the base
                                     branch, and drop the snapshot. A refused commit takes the ticked lines
                                     out again. After a stop with `commits`, the same command goes on

--vault is the primary checkout, never inferred from the current folder. Each subcommand prints one
JSON object on stdout; a stop also prints its reason on stderr (and a difference, when it has one).

Exit codes: 0 ok · 1 usage, git or environment · 2 refused ("error" says why; a land refused after its
commit says what it left) · 3 resolve found several notes ("candidates"; pick one by its path).
Python 3.9+: the standard library, checkout.py, picture.py, proposals.py, relink.py and knowledge.py (scope policy, eligible
notes, search); git;
agent-flow (`agent-flow land`, through landing.py) when landing.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path, PurePosixPath
import re
import sys
from urllib.parse import quote, unquote

PLUGIN = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(PLUGIN / folder) for folder in ("git", "tools/links", "tools/diagram", "scripts")]
from checkout import (  # noqa: E402  (git, paths, atomic writes, the snapshot's storage)
    COMMIT_LINE_LIMIT, GitError, Proposed, blob, changed_lines, difference, git, head_bytes, keep_bytes, kept, note_path, out,
    primary, profile_of, read_snapshot, read_tree, refusal, sha256, SNAPSHOT, snapshot_ref, status_of, vault_relative, write_atomic, write_tree)
import knowledge as K  # noqa: E402
import landing  # noqa: E402  (the landing's git steps, which agent-flow does)
import picture as pictures  # noqa: E402  (a picture drawn for the note)
import proposals  # noqa: E402  (the lines a run would add to other notes)
import relink  # noqa: E402  (a renamed note's links)

Refused = landing.Refused

MARKER = re.compile(rb"^[ \t]*<r:", re.M)  # a line the user typed as an instruction to the run
TOOLS = ("links", "lint", "diagram", "metadata")  # what a run does to a note only when the user names it


# --- the vault and the note -----------------------------------------------------------------------

def note_of(root, value):
    """The eligible note at the exact path `value` (vault-relative, or absolute inside the vault)."""
    scope = K.Snapshot(root).scope
    name = note_path(root, scope, value)
    if not K.safe_path(root, name).is_file() and not gone_in_a_landing(root, name):
        raise Refused(f"no note at {name}; an update never creates one")
    return name, scope


def gone_in_a_landing(root, note):
    """Whether a rename's landing, killed or stopped, has taken the note from its old path already."""
    manifest = read_snapshot(root, note)[0]
    return bool(manifest and manifest["rename"] and (manifest["adding"] or commits_of(manifest)))


def unfinished(root):
    """{note: manifest} of each run whose rename is in a landing that was killed or stopped, by the old path."""
    refs = out(root, "for-each-ref", "--format=%(refname)", SNAPSHOT).splitlines()
    notes = [read_tree(root, ref)[0]["note"] for ref in refs]
    return {note: read_snapshot(root, note)[0] for note in sorted(notes) if gone_in_a_landing(root, note)}


def tracked_change(root, note):
    """Whether the primary copy of `note` has uncommitted edits; refuses what an update does not carry."""
    status = status_of(root, note)
    if status == "??":
        raise Refused(f"{note} is not tracked; an update changes notes already on the base branch")
    if "U" in status or status in ("AA", "DD"):
        raise Refused(f"{note} has merge conflicts; resolve them first")
    if "D" in status:
        raise Refused(f"{note} is deleted in the primary checkout")
    if status[:1] in ("A", "R", "C"):
        raise Refused(f"{note} is staged as {'added' if status[0] == 'A' else 'renamed or copied'}; "
                      f"an update changes one existing note in place")
    if not blob(root, "HEAD", note):
        raise Refused(f"{note} is not on the checked-out branch")
    return status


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
# The reserved headings of the lint skill's Check 11; the scope's thesis summaries and diagram headings join them (knowledge.py's defaults).
RESERVED = {"definition", "mental model", "map", "why it matters", "boundary", "code", "links", "執行摘要", "附錄", "appendix"}
SUMMARIES = K.THESIS_SUMMARIES
DIAGRAMS = K.DIAGRAM_HEADINGS


def budget_count(lines):
    """The lint skill's Check 9 count: CJK ideographs plus whitespace tokens holding an ASCII letter, over
    the lines outside fenced code (inline code, which K.prose_lines drops, is left out too)."""
    text = "\n".join(line for _, line in K.prose_lines(lines))
    return len(CJK.findall(text)) + sum(bool(re.search(r"[A-Za-z]", w)) for w in text.split())


def budget(note, scope):
    """The body budget of the note's profile (CLAUDE.md, ADR-0002 D5): warnings only, never a stop. A
    note with no Mode counts as atom, as the lint skill's Check 9 does."""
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
        return Refused(f"no eligible note matches {value!r}; an update never creates one",
                       {"suggestions": [{k: v for k, v in match(h["path"], "search").items() if k != "matched_by"}
                                        for h in hits]})

    by_path = re.search(r"[/\\]", value) or value.startswith((".", "~"))
    stopped = unfinished(root)  # its note may be at neither path, or at the new one, where no run is found
    for note, manifest in stopped.items():
        names = {note, manifest["rename"]}
        if (note_path(root, corpus.scope, value) in names if by_path else
                name_key(re.sub(r"\.md$", "", value, flags=re.I)) in {name_key(PurePosixPath(n).stem) for n in names}):
            _, entries = read_snapshot(root, note)
            found = K.Note.parse(note, kept(root, entries, manifest["files"][note]), corpus.scope)
            return {"note": note, "profile": profile_of(corpus.scope, found), "matched_by": "unfinished rename"}

    if by_path:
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


def defects_of(root, note):
    """The note's own structural defects, from knowledge.py's live lint of the primary checkout (what
    `.claude/QUALITY.md` is generated from, and may lag), each with its repair hint and whether this
    run can make it. Content length stays a judgement call, never a defect here."""
    found = []
    for issue in K.Corpus(K.Snapshot(root)).issues():
        if issue["path"] == note:
            found.append({"rule": issue["rule"], "detail": issue["detail"], "fix": issue["fix"], "pickable": True})
    return found


# --- the snapshot: what the run found, kept so that Stop puts it back -------------------------------

def write_snapshot(root, note, manifest, entries):
    write_tree(root, snapshot_ref(note), manifest, entries)


def commits_of(manifest):
    """The commits a stopped landing of the run left on the base branch."""
    return manifest.get("landing", {}).get("commits", [])


def require_snapshot(root, note, landing_it=False):
    manifest, entries = read_snapshot(root, note)
    if manifest is None:
        raise Refused(f"no run is under way for {note}; take its snapshot first")
    if commits_of(manifest) and not landing_it:
        raise Refused(f"{note} is committed already ({commits_of(manifest)[0][:7]}); finish its landing")
    if manifest["adding"] and not landing_it:
        with landing.one_at_a_time(root):
            manifest, entries = read_snapshot(root, note)
            take_out_lines(root, note, manifest, entries)
    return manifest, entries


def unstage(root, paths):
    """Take what a killed landing staged out of the index, or the next commit would carry it: `paths`, which stay as
    they are on disk, and the catalogs its hook built, which go back to HEAD's."""
    staged = [p for p in git(root, "diff", "--cached", "--name-only", "--no-renames", "-z").stdout.decode("utf-8").split("\0") if p]
    catalogs = [path for path in staged if K.owned_path(path)]
    ours = [*(path for path in staged if path in paths), *catalogs]
    if ours:
        git(root, "reset", "-q", "HEAD", "--", *ours)
    for path in catalogs:
        proposals.put(root, path, head_bytes(root, path) if blob(root, "HEAD", path) else None, K.safe_path(root, K.POLICY))


def mode_like(root, note, rename=None):
    """A file whose permissions a note that is written anew takes: its own at either path, else the scope policy's."""
    places = [K.safe_path(root, path) for path in (note, rename) if path]
    return next((place for place in places if place.is_file()), K.safe_path(root, K.POLICY))


def take_out_lines(root, note, manifest, entries):
    """Put back what a killed landing wrote: the ticked lines, and for a rename every file it moved or
    relinked. A file that changed since stays as it is, and a change that was committed stands."""
    def now(path):
        target = K.safe_path(root, path)
        return sha256(target.read_bytes()) if target.is_file() else None

    def committed(path):
        return sha256(head_bytes(root, path)) if blob(root, "HEAD", path) else None

    adding = manifest["adding"]
    if not adding:
        return
    if manifest["rename"] and all(committed(path) == written for path, (_, written) in adding.items()):
        manifest["landing"] = {"commits": [out(root, "log", "-1", "--format=%H", "--", *adding)]}
    else:
        undo = {path: (None if entry is None else kept(root, entries, entry), None)
                for path, (entry, written) in adding.items() if now(path) == written != committed(path)}
        proposals.put_all(root, undo, 0, lambda: mode_like(root, note, manifest["rename"]))
        unstage(root, {*adding, *manifest["files"], *manifest["pictures"]})
    manifest["adding"] = {}
    write_snapshot(root, note, manifest, entries)


def typed_during(root, note, manifest, entries, paths=None):
    """What the user typed during the run, on top of the agent's last edit of each file (or of `paths`):
    [{path, since: that edit's blob, difference}]. It is recorded here, before the agent edits again and
    the two can no longer be told apart; Stop asks before it drops any of it."""
    left = {**manifest["wrote"], **({note: "agent"} if manifest["agent"] else {})}
    left = {path: entry for path, entry in left.items() if paths is None or path in paths}
    found = [t for t in manifest["typed"] if t["since"] != entries.get(left.get(t["path"]))]
    for path, entry in left.items():
        old, target = kept(root, entries, entry), K.safe_path(root, path)
        now = target.read_bytes() if target.is_file() else b""
        if now != old:
            found.append({"path": path, "since": entries[entry], "difference": difference(old, now, "agent's last edit", path)})
    if found != manifest["typed"]:
        manifest["typed"] = found
        write_snapshot(root, note, manifest, entries)
    return found


def keep_files(root, manifest, entries, paths):
    """Keep each of `paths`, as it is now, among the files of the run's snapshot, unless it is kept already."""
    for path in paths:
        if path not in manifest["files"]:
            name = f"file-{len(manifest['files'])}"
            entries[name] = keep_bytes(root, K.read_file(root, path))
            manifest["files"][path] = name


def cmd_snapshot(root, args):
    landing.require_agent_flow()
    note, _ = note_of(root, args.note)
    tracked_change(root, note)
    if read_snapshot(root, note)[0] is not None:
        raise Refused(f"a run for {note} is under way already: go on with it, or restore {note} to drop it")
    data, tools = K.read_file(root, note), tools_named(args.tools)
    manifest = {"note": note, "head": out(root, "rev-parse", "HEAD"), "tools": tools, "files": {note: "file-0"},
                "agent": None}
    write_snapshot(root, note, manifest, {"file-0": keep_bytes(root, data)})
    return {"note": note, "ref": snapshot_ref(note), "sha256": sha256(data), "markers": markers_in(data), "tools": tools}


def tools_named(value):
    """The tools in the comma-separated `value`, in TOOLS' order; `all` names every one."""
    named = {name.strip() for name in (value or "").split(",") if name.strip()}
    unknown = sorted(named - {*TOOLS, "all"})
    if unknown:
        raise Refused(f"no tool {', '.join(unknown)}; the tools are {', '.join(TOOLS)}, or all")
    return [name for name in TOOLS if name in named or "all" in named]


def cmd_restore(root, args):
    note, _ = note_of(root, args.note)
    manifest, entries = require_snapshot(root, note)
    typed = typed_during(root, note, manifest, entries)
    if typed and not args.force:
        paths = ", ".join(dict.fromkeys(t["path"] for t in typed))
        raise Refused(f"you typed in {paths} during the run; putting the snapshot back would drop that. "
                      f"Nothing was touched", {"difference": "".join(t["difference"] for t in typed)})
    drop_pictures(root, manifest, args.force)
    restored = []
    for path, name in sorted(manifest["files"].items()):
        old, target = kept(root, entries, name), K.safe_path(root, path)
        if not target.is_file() or target.read_bytes() != old:
            write_atomic(target, old, mode_from=target if target.is_file() else mode_like(root, note, manifest["rename"]))
            restored.append(path)
    git(root, "update-ref", "-d", snapshot_ref(note))
    return {"note": note, "restored": restored, "sha256": sha256(K.read_file(root, note))}


# --- the run's state --------------------------------------------------------------------------------

def cmd_state(root, args):
    note, _ = note_of(root, args.note)
    manifest, _ = read_snapshot(root, note)
    if manifest is not None and manifest["rename"] and manifest["adding"] and not commits_of(manifest):
        manifest, _ = require_snapshot(root, note)  # undoes a killed landing, or finds that it did commit
    if manifest is not None and commits_of(manifest):
        return {"note": note, "commits": commits_of(manifest), "next_step": "land",
                "reason": f"{note} is committed and not on origin yet; land it again"}
    change = tracked_change(root, note)
    data = K.read_file(root, note)
    markers = markers_in(data)
    case = "A" if args.instruction_given or markers else ("B" if change else "C")
    result = {"note": note, "case": case, "dirty": bool(change), "status": change, "markers": markers,
              "instruction_given": args.instruction_given, "snapshot": None}
    if manifest is not None:
        manifest, entries = require_snapshot(root, note)
        late = bool(manifest["agent"]) and sha256(data) != manifest["agent"]
        typed_during(root, note, manifest, entries)
        result["snapshot"] = {"ref": snapshot_ref(note), "files": sorted(manifest["files"]),
                              "agent_edited": bool(manifest["agent"]), "changed_since_agent": late,
                              "tools": manifest["tools"]}
        result["proposals"] = offered(root, note, manifest)
        asked = args.instruction_given or manifest["tools"]
        step = "edit" if markers or (asked and not manifest["agent"]) else "review"
    else:
        step = "ask" if case == "C" else "snapshot"
    if case == "C":
        result["defects"] = defects_of(root, note)
    return {**result, "next_step": step}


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
    ahead = landing.plan(root, [note], own=commits_of(read_snapshot(root, note)[0] or {}))
    corpus = K.Corpus(K.Snapshot(root))  # the link graph the ratchet hook validates
    inbound = [{"from": path, "line": line, "text": dict(corpus.notes[path].lines)[line].strip(),
                "map": corpus.scope.is_map(path), "heading": unquote(link).partition("#")[2] or None,
                "broken": status == "anchor"} for path, (line, link, _), status in inbound_sites(corpus, note)]
    target = corpus.notes[note]
    return {"note": note, "profile": profile_of(corpus.scope, target), "budget": budget(target, corpus.scope),
            "inbound": inbound, "broken_by_edit": broken_by_edit(corpus, K.Corpus(K.Snapshot(root, "head")), note),
            "landing": {"base": ahead["base"], "problems": ahead["problems"]}}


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
    return {"edited": found, "unfinished": list(unfinished(root))}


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
    # A key the lint tool adds (--adds) is a repair the user asked for, not a backfill.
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
    manifest["agent"], manifest["edit_problems"] = sha256(new_data), problems
    manifest["tools"] = tools_named(",".join([*manifest["tools"], args.tools or ""]))
    write_snapshot(root, note, manifest, entries)
    return {"note": note, "tools": manifest["tools"],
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
    manifest, entries = require_snapshot(root, note)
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
    others = [path for path in edits if path != note]
    typed_during(root, note, manifest, entries, others)
    keep_files(root, manifest, entries, edits)  # Stop puts each back
    write_snapshot(root, note, manifest, entries)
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
    for path in others:
        manifest["wrote"][path] = f"wrote-{manifest['files'][path]}"
        entries[manifest["wrote"][path]] = keep_bytes(root, K.read_file(root, path))
    write_snapshot(root, note, manifest, entries)
    return {"note": note, "repointed": [{"from": path, "line": line, "old": old, "new": new}
                                        for path, changes in edits.items() for line, old, new in changes],
            "files": sorted(edits), "left": left}


def cmd_picture(root, args):
    note, _ = note_of(root, args.note)
    manifest, entries = require_snapshot(root, note)
    if args.clear:
        drop_pictures(root, manifest)
        write_snapshot(root, note, manifest, entries)
        return {"note": note, "picture": None}
    data = pictures.read_svg(root, args.file)
    path = pictures.place(root, note, args.file, manifest["pictures"])
    drop_pictures(root, manifest)
    manifest["pictures"] = {path: sha256(data)}
    write_snapshot(root, note, manifest, entries)  # before the file is there, so that Stop always knows of it
    pictures.write(root, path, data)
    return {"note": note, "picture": path, "embed": pictures.embed(path)}


def drop_pictures(root, manifest, force=False):
    """Take the run's pictures out of the vault, unless somebody changed one since."""
    changed = [path for path, was in manifest["pictures"].items() if picture_now(root, path) not in (was, None)]
    if changed and not force:
        raise Refused(f"{', '.join(changed)} was changed after the run placed it; dropping it would lose that. "
                      f"Nothing was touched")
    for path in manifest["pictures"]:
        pictures.remove(root, path)
    manifest["pictures"] = {}


def picture_now(root, path):
    target = K.safe_path(root, path)
    return sha256(target.read_bytes()) if target.is_file() else None


def destination(root, note, value):
    """The path `value` names for the note, or a refusal that says why it cannot go there."""
    scope = K.Snapshot(root).scope
    name = value if "/" in value else (PurePosixPath(note).parent / value).as_posix()
    name = name if name.casefold().endswith(".md") else name + ".md"
    name = vault_relative(root, name)
    why = refusal(scope, name)
    if why:
        raise Refused(why)
    if scope.is_map(note) or scope.is_map(name):
        raise Refused("a map is named by the vault's scope policy; rename it by hand")
    if name == note:
        raise Refused(f"{note} has that name already")
    if name.casefold() == note.casefold():
        raise Refused(f"{name} changes only the case of the name, which this filesystem does not tell apart")
    corpus = K.Corpus(K.Snapshot(root))
    stem = PurePosixPath(name).stem
    taken = sorted(p for p in corpus.notes if p != note and PurePosixPath(p).stem.casefold() == stem.casefold())
    if taken or K.safe_path(root, name).exists():
        raise Refused(f"there is a note named {stem} already: {(taken or [name])[0]}")
    if not is_folder(root, PurePosixPath(name).parent):
        raise Refused(f"there is no folder {PurePosixPath(name).parent}; an update makes none")
    if not K.FILENAME_RE.fullmatch(stem):
        raise Refused(f"{stem} breaks the filename rule: Domain-Concept-Name in Train-Case")
    broken = relink.broken_by_move(root, corpus, note, name)
    if broken:
        raise Refused(f"moving {note} would break its link to {', '.join(broken)}")
    files, _ = relink.relink(corpus, note, name)
    after = K.Corpus(Proposed(corpus.snapshot, {**files, note: None, name: files.get(note, K.read_file(root, note))}))
    misled = relink.misled(corpus, after, note, name)
    if misled:
        raise Refused("the rename would lead elsewhere: " + "; ".join(
            f"{link['from']}:{link['line']} {link['link']}" for link in misled), {"links": misled})
    return name


def is_folder(root, folder):
    """Whether the vault has `folder` under exactly this name; a filesystem may take another case for the same."""
    place = root
    for part in folder.parts:
        if not place.is_dir() or part not in {entry.name for entry in place.iterdir()}:
            return False
        place = place / part
    return place.is_dir()


def cmd_rename(root, args):
    note, _ = note_of(root, args.note)
    manifest, entries = require_snapshot(root, note)
    manifest["rename"] = None if args.clear else destination(root, note, args.to)
    write_snapshot(root, note, manifest, entries)
    return {"note": note, "to": manifest["rename"]}


def after_landing(root, note, manifest, changed):
    """(`changed` with the rename carried out on top of it, the lines it rewrites). `changed` and the result
    are {path: (bytes now or None, bytes then or None)}; nothing is written."""
    new = manifest["rename"]
    overlay = {path: then for path, (_, then) in changed.items()}
    corpus = K.Corpus(Proposed(K.Snapshot(root), overlay))
    files, lines = relink.relink(corpus, note, new)
    for path, data in files.items():
        changed[path] = (changed[path][0] if path in changed else K.read_file(root, path), data)
    moved = changed.pop(note, None)
    old = moved[0] if moved else K.read_file(root, note)
    changed[note] = (old, None)
    changed[new] = (None, moved[1] if moved else old)
    return changed, lines


def not_ours(root, manifest, lines):
    """Why the links of a rename cannot be rewritten: a file that holds one, now or as committed, has an edit the
    run did not make."""
    committed = inbound_sites(K.Corpus(K.Snapshot(root, "head")), manifest["note"]) if manifest["rename"] else ()
    return [f"{path} has uncommitted changes, which the rename would carry into the commit; commit or restore them"
            for path in sorted({*(line["from"] for line in lines), *(path for path, _, _ in committed)} - set(manifest["files"])) if status_of(root, path)]


def run_changes(root, note, manifest):
    """{path: changed lines against HEAD} of the files the run kept, the note left out, that it changed."""
    found = {path: changed_lines(head_bytes(root, path), K.read_file(root, path))
             for path in manifest["files"] if path != note}
    return {path: lines for path, lines in found.items() if lines}


def cmd_propose(root, args):
    note, scope = note_of(root, args.note)
    manifest, entries = require_snapshot(root, note)
    found, corpus = proposals.read(root, args.file), K.Corpus(K.Snapshot(root))
    for proposal in found:
        why = misplaced(scope, note, proposal) or dead_link(corpus, note, proposal)
        if why:
            raise Refused(f"proposal {proposal['id']}: {why}")
    manifest["proposals"] = found
    write_snapshot(root, note, manifest, entries)
    return {"note": note, "proposals": proposals.shown(root, found)}


def misplaced(scope, note, proposal):
    """Why the proposal's file is not one a line about `note` goes to, or None."""
    path = proposal["path"]
    if path == note:
        return f"it is a line for another note; {note} is the run's own, edit it in place"
    if proposal["kind"] == "map" and not scope.is_map(path):
        return f"{path} is not a map"
    return refusal(scope, path)


def dead_link(corpus, note, proposal):
    """What is wrong with the proposal's links, or None: its line links `note`, and each link in it
    resolves, or the ratchet hook would refuse the commit after the user's approve."""
    def links_of(line):
        parsed = K.Note.parse(proposal["path"], line.encode("utf-8"), corpus.scope)
        return [(target, *corpus.resolve(target, proposal["path"])) for _, target, _ in parsed.sites]

    links = links_of(proposal["text"])
    broken = [target for target, status, _ in links if status not in ("ok", "outside")]
    if broken:
        return f"its link to {', '.join(broken)} does not resolve"
    for line in filter(None, (proposal["text"], proposal.get("replace"))):
        if not any(hits == [note] for _, _, hits in links_of(line)):
            return f"the line {line!r} does not link {note}"
    return None


def offered(root, note, manifest):
    """The proposals as the gate shows them: `anchor` also says when a link in one stopped resolving."""
    if not manifest["proposals"]:
        return []
    corpus, new = K.Corpus(K.Snapshot(root)), manifest["rename"]
    return [{**proposal, "anchor": dead_link(corpus, note, proposal) or proposal["anchor"],
             **({"lands_as": relink.renamed_line(corpus, proposal["path"], proposal["text"], note, new)} if new else {})}
            for proposal in proposals.shown(root, manifest["proposals"])]


def unready(root, note, manifest, data):
    """Why the note as it stands may not land, whatever the user says: a list, empty when it may."""
    left, why = markers_in(data), []
    if left:
        why.append(f"{left} `<r:` marker line(s) are left in {note}; none may land")
    if not manifest["agent"]:
        why.append(f"{note} has not been checked in this run; run edit-check, then show the review gate")
    for path in manifest["pictures"]:
        if picture_now(root, path) is None:
            why.append(f"{path} is gone; draw it again, or run picture --clear")
        elif not pictures.shows(data.decode("utf-8"), path):
            why.append(f"{note} does not show {path}; put its embed in, or run picture --clear")
        why += [f"{other} has the same name as {path}, and the note may show either; draw it again"
                for other in pictures.namesakes(root, PurePosixPath(path).name) if other != path]
    return why


def fingerprint(root, manifest):
    """One hash of what the review gate shows and a landing commits: every file of the run as it is now, and
    the proposals."""
    files = {path: sha256(K.read_file(root, path)) for path in manifest["files"]}
    shown = [files, manifest["proposals"]]
    if manifest["rename"]:
        shown += [manifest["rename"], after_landing(root, manifest["note"], manifest, {})[1]]
    if manifest["pictures"]:
        shown.append({path: picture_now(root, path) for path in manifest["pictures"]})
    return sha256(json.dumps(shown, sort_keys=True).encode("utf-8"))


def lint_of(root, note, paths, changed):
    """The lint issues in the note and in what the run did to other notes: `new` marks one HEAD lacks, which
    the ratchet hook refuses. `changed` is after_landing's, empty without a rename."""
    overlay = {path: then for path, (_, then) in changed.items()}
    now, head = K.Corpus(Proposed(K.Snapshot(root), overlay)), K.Corpus(K.Snapshot(root, "head"))
    moved = next((path for path, (now_, _) in changed.items() if now_ is None), note)
    known = {K.issue_key({**issue, "path": moved if issue["path"] == note else issue["path"]}) for issue in head.issues()}
    broken = anchor_breaks(now, moved)
    found = [{**{key: issue[key] for key in ("path", "rule", "detail", "fix")}, "new": K.issue_key(issue) not in known}
             for issue in now.issues()]
    return [issue for issue in found if issue["path"] == moved
            or issue["new"] and (issue["path"] in paths or (issue["path"], issue["detail"]) in broken)]


def cmd_review(root, args):
    note, scope = note_of(root, args.note)
    manifest, entries = require_snapshot(root, note)
    data, found = K.read_file(root, note), kept(root, entries, manifest["files"][note])
    head, others = head_bytes(root, note), run_changes(root, note, manifest)
    rename = manifest["rename"]
    changed, relinked = after_landing(root, note, manifest, {}) if rename else ({}, [])
    linked = sorted({line["from"] for line in relinked} - {note})
    refused = []
    if rename:
        try:
            destination(root, note, rename)
        except Refused as e:
            refused = [e.reason]
    parsed, lint = K.Note.parse(note, data, scope), lint_of(root, note, {*others, *linked}, changed)

    def two_differences(path):
        before = kept(root, entries, manifest["files"][path])
        return {"typed": difference(head_bytes(root, path), before, "HEAD", "as the run found it"),
                "changes": difference(before, K.read_file(root, path), "as the run found it", "now")}

    moved = changed[rename][1] if rename else data
    lines = changed_lines(head, moved) + sum(n for path, n in others.items() if path not in linked)
    lines += sum(changed_lines(head_bytes(root, path), changed[path][1]) for path in linked)
    lines += sum(2 if "replace" in proposal else 1 for proposal in manifest["proposals"])
    placed = [path for path in manifest["pictures"] if picture_now(root, path)]
    lines += sum(changed_lines(b"", K.safe_path(root, path).read_bytes()) for path in placed)
    ahead = landing.plan(root, sorted({note, *others, *linked, *placed, *(proposal["path"] for proposal in manifest["proposals"])}))
    current = {entries[name] for name in ("agent", *manifest["wrote"].values()) if name in entries}
    late = [t["difference"] for t in typed_during(root, note, manifest, entries) if t["since"] in current]
    problems = unready(root, note, manifest, data) + refused + not_ours(root, manifest, relinked) + [f"a new lint issue in {issue['path']}: {issue['rule']} {issue['detail']}"
                                                for issue in lint if issue["new"]]
    return {"note": note, "profile": profile_of(scope, parsed), "tools": manifest["tools"],
            "typed": difference(head, found, "HEAD", "as the run found it"),
            "changes": difference(found, data, "as the run found it", "now"),
            "changed_since_agent": "".join(late), "files": {path: two_differences(path) for path in others},
            "fingerprint": fingerprint(root, manifest), "proposals": offered(root, note, manifest), "budget": budget(parsed, scope), "lint": lint,
            "lines": lines, "limit": COMMIT_LINE_LIMIT, "over_limit": lines > COMMIT_LINE_LIMIT,
            "base": ahead["base"], "problems": [*problems, *ahead["problems"]],
            "edit_problems": manifest["edit_problems"], "pictures": sorted(manifest["pictures"]),
            **({"rename": {"from": note, "to": rename, "links": relinked, "left": relink.left(
                K.Corpus(Proposed(K.Snapshot(root), {path: then for path, (_, then) in changed.items()})), note, rename)}}
               if rename else {})}


# --- landing ------------------------------------------------------------------------------------------

def cmd_land(root, args):
    with landing.one_at_a_time(root):
        return land(root, args)


def land(root, args):
    note, _ = note_of(root, args.note)
    manifest, entries = require_snapshot(root, note, landing_it=True)
    if not commits_of(manifest):
        take_out_lines(root, note, manifest, entries)  # may find that a killed landing did commit
    commits, rename = commits_of(manifest), manifest["rename"]

    def record(made):
        manifest["landing"], manifest["adding"] = {"commits": made}, {}
        write_snapshot(root, note, manifest, entries)

    def keep(changed):
        manifest["adding"] = {}
        for number, (path, (old, new)) in enumerate(sorted(changed.items())):
            if old is not None:
                entries[f"adding-{number}"] = keep_bytes(root, old)
            manifest["adding"][path] = [None if old is None else f"adding-{number}", None if new is None else sha256(new)]
        write_snapshot(root, note, manifest, entries)

    if not commits:
        # Before the commit, since one made behind origin would rebuild catalogs that origin rebuilt too, and
        # conflict; before the checks, since it takes a while and the user may type meanwhile.
        landing.step(root, "sync")
        data = K.read_file(root, note)
        why = unready(root, note, manifest, data)
        if why:
            raise Refused(why[0])
        if not (args.approved and args.message_file):
            raise Refused("--approved and --message-file are needed: this update has no commit yet")
        if fingerprint(root, manifest) != args.approved:
            typed = typed_during(root, note, manifest, entries)
            raise Refused(f"the update of {note} is not what was approved any more; show its review again",
                          {"difference": "".join(t["difference"] for t in typed)})
        message = Path(args.message_file).resolve(strict=True)
        ticked, corpus = proposals.chosen(manifest["proposals"], args.edits), K.Corpus(K.Snapshot(root))
        for proposal in ticked:
            why = dead_link(corpus, note, proposal)
            if why:
                raise Refused(f"proposal {proposal['id']}: {why}")
        also = None
        if rename:
            destination(root, note, rename)  # origin may have taken the name, or gained a link
            blocked = not_ours(root, manifest, after_landing(root, note, manifest, {})[1])
            if blocked:
                raise Refused(blocked[0])

            def also(changed):
                return after_landing(root, note, manifest, changed)[0]

        paths = [*([note] if changed_lines(head_bytes(root, note), data) else []), *run_changes(root, note, manifest), *manifest["pictures"]]
        if not paths and not ticked and not rename:
            raise Refused(f"{note} and the files the run kept are as HEAD has them; nothing to land")
        commits = [proposals.commit(root, paths, ticked, message, (), args.allow_large,
                                    ours=manifest["files"], keep=keep, also=also,
                                    like=(lambda: mode_like(root, note, rename)) if rename else None)]
        record(commits)
    try:
        landed = landing.push(root, commits, "--direct")
    except Refused as e:
        record(e.data.get("commits") or commits)  # a push that put them on a moved base gave them new ids
        raise
    git(root, "update-ref", "-d", snapshot_ref(note))
    return {"note": rename or note, **{key: landed[key] for key in ("base", "commits", "rebased", "level")}}


# --- the command line ------------------------------------------------------------------------------

COMMANDS = {"resolve": cmd_resolve, "edited": cmd_edited, "state": cmd_state, "plan": cmd_plan,
            "snapshot": cmd_snapshot, "edit-check": cmd_edit_check, "links": cmd_links, "repoint": cmd_repoint,
            "propose": cmd_propose, "picture": cmd_picture, "rename": cmd_rename, "review": cmd_review, "restore": cmd_restore, "land": cmd_land}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vault", required=True, help="the vault's primary checkout; never inferred from cwd")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("resolve").add_argument("note", help="a path, a filename without its folder, or an alias")
    sub.add_parser("edited", help="the eligible notes, maps left out, modified in the primary checkout")
    for name in ("plan", "links", "review"):
        sub.add_parser(name).add_argument("note", help="the note's exact vault-relative path, as resolve gives it")
    snapshot = sub.add_parser("snapshot")
    snapshot.add_argument("note")
    snapshot.add_argument("--tools", metavar="T,...", help=f"what the user asked for by name: {', '.join(TOOLS)}, or all")
    s = sub.add_parser("state")
    s.add_argument("note")
    s.add_argument("--instruction-given", action="store_true", help="the user gave an instruction or named a tool (case A)")
    check = sub.add_parser("edit-check")
    check.add_argument("note")
    check.add_argument("--adds", action="append", metavar="KEY",
                       help="a frontmatter key the lint tool adds; repeatable")
    check.add_argument("--tools", metavar="T,...", help="tools the user named after the snapshot")
    command = sub.add_parser("repoint")
    command.add_argument("note")
    command.add_argument("--rename", nargs=2, action="append", required=True, metavar=("OLD", "NEW"),
                         help="a heading the edit renamed (NEW) or removed (NEW empty); repeatable")
    propose = sub.add_parser("propose")
    propose.add_argument("note")
    propose.add_argument("--file", required=True, help="a JSON list of proposals")
    draw = sub.add_parser("picture")
    draw.add_argument("note")
    how = draw.add_mutually_exclusive_group(required=True)
    how.add_argument("--file", help="the drawn SVG, outside the vault; it takes the place of an earlier one")
    how.add_argument("--clear", action="store_true", help="take the run's picture out again")
    rename = sub.add_parser("rename")
    rename.add_argument("note")
    how = rename.add_mutually_exclusive_group(required=True)
    how.add_argument("--to", metavar="PATH", help="the new path; a bare filename keeps the folder")
    how.add_argument("--clear", action="store_true", help="keep the name the note has")
    r = sub.add_parser("restore")
    r.add_argument("note")
    r.add_argument("--force", action="store_true", help="put the snapshot back even over a later change")
    land = sub.add_parser("land")
    land.add_argument("note")
    land.add_argument("--approved", metavar="FINGERPRINT", help="the review the user approved")
    land.add_argument("--message-file", help="the commit's message")
    land.add_argument("--edits", metavar="IDS", help="the proposals the user ticked: all, none (the default), or 1,3")
    land.add_argument("--allow-large", metavar="REASON", help="the user's go for a commit over the size limit")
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
        print(f"mv.py {args.command}: {result['error']}", file=sys.stderr)
        if result.get("difference"):
            sys.stderr.write(result["difference"])
    return code


if __name__ == "__main__":
    sys.exit(main())
