"""land.py through its command line only, the way the land skill runs it, against a temporary
vault (spaces and CJK in its path) with the real ratchet hook, a bare origin and the `agent-flow` of
agent_flow.py, whose pull requests are merged on that origin.
Run: python3 -B -m unittest discover -s tests -p 'test_land.py' -v"""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import agent_flow  # noqa: E402
from vault_case import kill_in  # noqa: E402

SCRIPT = Path(__file__).parents[1] / "skills/create/land/land.py"
NOTE, SOURCE = "111.cs/CS-New-Note.md", "raw/New Source.md"
OTHER = "555.tools/Tools-Other-Note.md"
HARNESS, MAP = "111.cs/CS-Harness.md", "000.Index/CS Map.md"
SCOPE = {"version": 1, "domains": {"cs": "111.cs", "tools": "555.tools"}, "maps": ["000.Index"]}


def page(body="Body."):
    return (f"---\nDate: 2026-11-01\nType: literature\nMode: thesis\nCategories: [CS]\nAliases: []\n---\n"
            f"### Abstract\n{body}\n### Map\n- a diagram\n### One Theme\nIts text.\n### Links\n")


FILES = {
    "docs/knowledge/scope.json": json.dumps(SCOPE),
    HARNESS: page(),
    MAP: "---\nType: structure\n---\n- [[CS-Harness]]\n",
    ".claude/index.md": "catalog\n",
}


class NoteLandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="note land 空間 ")
        self.base = base = Path(self.tmp.name).resolve()
        self.vault, self.origin = base / "CS 筆記 vault", base / "origin.git"
        ident = {f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER")
                 for what, value in (("NAME", "Note Land Test"), ("EMAIL", "test@example.invalid"))}
        self.env = {**agent_flow.install(base), **ident}
        self.git(base, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self.git(base, "init", "-q", "-b", "main", str(self.vault))
        for name, text in FILES.items():
            self.put(name, text)
        knowledge = Path(__file__).parents[1] / "scripts/knowledge.py"
        subprocess.run([sys.executable, "-B", str(knowledge), "--vault", str(self.vault), "build"], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.git(self.vault, "add", ".")
        self.git(self.vault, "commit", "-qm", "fixture")
        hook = self.vault / ".git/hooks/pre-commit"
        hook.write_text(f'#!/bin/sh\nexec "{sys.executable}" -B "{knowledge}" --vault "$(git rev-parse --show-toplevel)" '
                        f'hook --mode ratchet\n')
        hook.chmod(0o755)
        self.git(self.vault, "remote", "add", "origin", str(self.origin))
        self.git(self.vault, "push", "-q", "-u", "origin", "main")
        self.git(self.vault, "remote", "set-head", "origin", "main")
        self.git(self.vault, "config", "approve.reviewer", "second")

    def tearDown(self):
        self.tmp.cleanup()

    # --- helpers ---

    def put(self, name, text):
        p = self.vault / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def git(self, cwd, *args):
        p = subprocess.run(["git", "-C", str(cwd), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, env=getattr(self, "env", None))
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def run_script(self, *args):
        p = subprocess.run([sys.executable, "-B", str(SCRIPT), "--vault", str(self.vault), *args],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env)
        lines = p.stdout.splitlines()
        self.assertEqual(len(lines), 1, f"one JSON object expected: {p.stdout!r} {p.stderr!r}")
        return p.returncode, json.loads(lines[0]), p.stderr

    def ok(self, *args):
        code, result, err = self.run_script(*args)
        self.assertEqual(code, 0, err)
        return result

    def refused(self, *args, why=""):
        code, result, err = self.run_script(*args)
        self.assertEqual(code, 2, result)
        self.assertIn(why, result["error"])
        self.assertIn(result["error"], err)
        return result

    def draft(self, slug="new-note", note=NOTE, source=SOURCE):
        """What a note run leaves in the vault before its gate: a source and a note, both tracked."""
        self.ok("open", slug)
        self.put(source, "a source\n")
        self.put(note, page())
        self.ok("track", slug, source)
        self.ok("track", slug, note, "--note")

    def run_of(self, slug):
        return next(r for r in self.ok("pending")["runs"] if r["slug"] == slug)

    # --- the run record ---

    def test_open_refuses_a_pending_or_malformed_name(self):
        self.assertEqual(self.ok("open", "new-note")["ref"], "refs/note-land/new-note")
        self.refused("open", "new-note", why="pending already")
        self.refused("open", "New Note", why="lowercase")

    def test_track_records_the_files_a_run_created(self):
        self.draft()
        run = self.run_of("new-note")
        self.assertEqual((run["note"], run["stage"]), (NOTE, "drafted"))
        self.assertEqual(run["files"], {NOTE: "same", SOURCE: "same"})
        self.assertEqual(self.git(self.vault, "status", "--porcelain", "--", "111.cs"), f"?? {NOTE}")

    def test_track_refuses_what_the_run_does_not_own(self):
        self.ok("open", "new-note")
        self.refused("track", "new-note", "111.cs/CS-Harness.md", why="git already tracks")
        self.refused("track", "new-note", "111.cs/CS-Missing.md", why="no file at")
        self.put(".claude/stray.md", "x\n")
        self.refused("track", "new-note", ".claude/stray.md", why="never owns")
        self.draft("other", OTHER, "raw/Other.md")
        self.refused("track", "new-note", OTHER, why="pending run other")
        self.put(NOTE, page())
        self.refused("track", "new-note", NOTE, "raw/Other.md", "--note", why="one file")
        self.refused("track", "absent", NOTE, why="no run named absent")

    def test_a_folder_stands_for_the_files_under_it(self):
        self.draft()
        for name in ("a.png", "deep/b.png"):
            self.put(f"raw/assets/new/{name}", "image\n")
        images = ["raw/assets/new/a.png", "raw/assets/new/deep/b.png"]
        self.assertEqual(self.ok("track", "new-note", "raw/assets/new")["tracked"], images)
        self.assertEqual(self.ok("forget", "new-note", "raw/assets/new/deep")["forgotten"], images[1:])
        kept = self.ok("discard", "new-note", "--keep", "raw/assets")
        self.assertEqual((kept["deleted"], kept["left"]), ([NOTE, SOURCE], images[:1]))

    def test_a_revision_is_tracked_again(self):
        self.draft()
        self.put(NOTE, page("Revised."))
        self.assertEqual(self.run_of("new-note")["files"][NOTE], "changed")
        self.ok("track", "new-note", NOTE)
        run = self.run_of("new-note")
        self.assertEqual((run["files"][NOTE], run["note"]), ("same", NOTE))

    def test_forget_leaves_the_file_and_drops_it_from_the_record(self):
        self.draft()
        self.assertEqual(self.ok("forget", "new-note", SOURCE)["forgotten"], [SOURCE])
        self.assertEqual(self.run_of("new-note")["files"], {NOTE: "same"})
        self.assertTrue((self.vault / SOURCE).is_file())
        self.refused("forget", "new-note", SOURCE, why="not in the run's record")
        self.ok("forget", "new-note", NOTE)
        self.assertIsNone(self.run_of("new-note")["note"])

    def test_pending_lists_every_run_and_what_became_of_its_files(self):
        self.assertEqual(self.ok("pending"), {"runs": []})
        self.draft()
        self.draft("other", OTHER, "raw/Other.md")
        (self.vault / "raw/Other.md").unlink()
        runs = {r["slug"]: r for r in self.ok("pending")["runs"]}
        self.assertEqual(sorted(runs), ["new-note", "other"])
        self.assertEqual(runs["other"]["files"], {OTHER: "same", "raw/Other.md": "missing"})

    # --- proposals and the gate's data ---

    def propose(self, slug, *proposals):
        path = self.base / "proposals.json"
        path.write_text(json.dumps(list(proposals)), encoding="utf-8")
        return str(path)

    def test_propose_stores_edits_and_writes_none(self):
        held = "- see [[CS-New-Note]]"
        self.put(MAP, FILES[MAP] + held + "\n")
        self.git(self.vault, "commit", "-qnam", "a line that is there already")
        self.draft()
        links = {"path": HARNESS, "kind": "backlink", "heading": "### Links", "text": "- [[CS-New-Note]]"}
        line = {"path": MAP, "kind": "map", "after": "- [[CS-Harness]]", "text": "- [[CS-New-Note]]"}
        lost = {**line, "after": "- [[CS-Gone]]"}
        there = {**line, "text": held}
        found = self.ok("propose", "new-note", "--file", self.propose("new-note", links, line, lost, there))
        self.assertEqual([(p["id"], p["anchor"]) for p in found["proposals"][:2]], [(1, "ready"), (2, "ready")])
        self.assertIn("0 times, not once", found["proposals"][2]["anchor"])
        self.assertEqual(found["proposals"][3]["anchor"], "present")
        self.assertEqual(self.git(self.vault, "status", "--porcelain", "--", HARNESS, MAP), "")
        self.assertEqual(len(self.ok("plan", "new-note")["runs"][0]["proposals"]), 4)

    def test_propose_refuses_a_malformed_proposal(self):
        self.draft()
        good = {"path": MAP, "kind": "map", "after": "- [[CS-Harness]]", "text": "- [[CS-New-Note]]"}
        for bad, why in (({**good, "kind": "note"}, "needs a kind"), ({**good, "text": "a\nb"}, "one-line"),
                         ({**good, "heading": "### Links"}, "either"), ({**good, "path": NOTE}, "not a file git tracks"),
                         ({"path": MAP, "kind": "map", "replace": "- [[CS-Harness]]", "text": "- [[CS-Harness]] the loop"},
                          "adds a line")):
            self.refused("propose", "new-note", "--file", self.propose("new-note", bad), why=why)
        self.assertEqual(self.ok("plan", "new-note")["runs"][0]["proposals"], [])

    def test_plan_counts_the_commit_against_the_limit(self):
        self.draft()
        run = self.ok("plan", "new-note")["runs"][0]
        self.assertEqual((run["files"][NOTE], run["files"][SOURCE]),
                         ({"state": "same", "lines": 14}, {"state": "same", "lines": 1}))
        self.assertEqual((run["lines"], run["over_limit"], len(run["note_sha256"])), (15, False, 64))
        self.put(SOURCE, "line\n" * 300)
        run = self.ok("plan", "new-note")["runs"][0]
        self.assertEqual((run["files"][SOURCE]["state"], run["lines"], run["over_limit"]), ("changed", 314, True))

    # --- discard ---

    def test_discard_deletes_only_the_runs_own_files(self):
        self.draft()
        self.draft("other", OTHER, "raw/Other.md")
        gone = self.ok("discard", "new-note")
        self.assertEqual((gone["deleted"], gone["closed"]), ([NOTE, SOURCE], True))
        self.assertEqual(self.git(self.vault, "status", "--porcelain", "-uall"), f"?? {OTHER}\n?? raw/Other.md")
        self.assertEqual([r["slug"] for r in self.ok("pending")["runs"]], ["other"])

    def test_discard_can_drop_or_keep_a_part(self):
        self.draft()
        part = self.ok("discard", "new-note", "--only", SOURCE)
        self.assertEqual((part["deleted"], part["left"], part["closed"]), ([SOURCE], [NOTE], False))
        self.assertEqual(self.run_of("new-note")["files"], {NOTE: "same"})
        self.draft("other", OTHER, "raw/Other.md")
        kept = self.ok("discard", "other", "--keep", "raw/Other.md")
        self.assertEqual((kept["deleted"], kept["left"], kept["closed"]), ([OTHER], ["raw/Other.md"], True))
        self.assertTrue((self.vault / "raw/Other.md").is_file())
        self.assertEqual(kept["empty_folders"], ["555.tools"])
        self.refused("discard", "new-note", "--keep", "raw/Other.md", why="not in the run's record")

    def test_discard_leaves_the_users_own_file(self):
        self.ok("open", "new-note")
        self.put(SOURCE, "dropped in by the user\n")
        self.put(NOTE, page())
        self.ok("track", "new-note", SOURCE, "--user-file")
        self.ok("track", "new-note", NOTE, "--note")
        self.ok("track", "new-note", SOURCE)  # tracked again: still the user's
        gone = self.ok("discard", "new-note")
        self.assertEqual((gone["deleted"], gone["left"], gone["closed"]), ([NOTE], [SOURCE], True))
        self.assertTrue((self.vault / SOURCE).is_file())

    def test_discard_asks_before_dropping_a_later_change(self):
        self.draft()
        self.put(NOTE, page("Typed in the editor."))
        stop = self.refused("discard", "new-note", why="changed after it was last tracked")
        self.assertIn("+Typed in the editor.", stop["difference"])
        self.assertTrue((self.vault / SOURCE).is_file())
        self.assertEqual(self.ok("discard", "new-note", "--force")["deleted"], [NOTE, SOURCE])

    # --- landing ---

    def message(self, subject="docs(cs): add the New Note note", more=""):
        path = self.base / f"message-{len(list(self.base.glob('message-*')))}.txt"
        path.write_text(f"{subject}\n\nWhy: test.\nScope: a note\nVerified: by hand\n{more}", encoding="utf-8")
        return str(path)

    def land(self, *more, slug="new-note"):
        return ("land", "--run", slug, self.message(), "--body-file", self.message("the PR body"), *more)

    def calls(self, start):
        return agent_flow.calls(self.base, start)

    def hook(self, where, name, body="exit 1"):
        path = where / "hooks" / name
        path.write_text(f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)
        return path

    def origin_moves(self, name="docs/elsewhere.md"):
        """Another machine pushes one commit to origin's main."""
        clone = self.base / "clone"
        if not clone.exists():
            self.git(self.base, "clone", "-q", str(self.origin), str(clone))
        (clone / name).write_text("from another machine\n")
        self.git(clone, "add", name)
        self.git(clone, "commit", "-qm", "from another machine")
        self.git(clone, "push", "-q", "origin", "main")

    def with_proposals(self):
        links = {"path": HARNESS, "kind": "backlink", "heading": "### Links", "text": "- [[CS-New-Note]]"}
        line = {"path": MAP, "kind": "map", "after": "- [[CS-Harness]]", "text": "- [[CS-New-Note]]"}
        self.ok("propose", "new-note", "--file", self.propose("new-note", links, line))

    def test_land_commits_the_run_alone_and_merges_it_through_a_pull_request(self):
        self.draft()
        self.draft("other", OTHER, "raw/Other.md")
        self.with_proposals()
        done = self.ok(*self.land("--edits", "new-note", "1"))
        self.assertEqual((done["branch"], done["pr"], done["level"]),
                         ("docs/note-new-note", "https://github.com/o/r/pull/7", True))
        held = self.git(self.vault, "show", "--name-only", "--format=", done["commits"][0]).splitlines()
        self.assertEqual(sorted(p for p in held if not p.startswith(".claude/")), [HARNESS, NOTE, SOURCE])
        self.assertTrue(any(p.startswith(".claude/") for p in held), "the hook's catalogs ride along")
        self.assertEqual(self.git(self.vault, "status", "--porcelain", "-uall"), f"?? {OTHER}\n?? raw/Other.md")
        self.assertEqual(self.git(self.vault, "rev-parse", "HEAD"), self.git(self.origin, "rev-parse", "main"))
        self.assertEqual(self.git(self.vault, "branch", "--format=%(refname:short)"), "main")
        self.assertEqual(self.git(self.origin, "for-each-ref", "refs/heads/docs"), "")
        self.assertTrue((self.vault / HARNESS).read_text().endswith("### Links\n- [[CS-New-Note]]\n"))
        self.assertNotIn("CS-New-Note", (self.vault / MAP).read_text())  # proposal 2 was not ticked
        self.assertEqual([r["slug"] for r in self.ok("pending")["runs"]], ["other"])
        self.assertEqual(self.git(self.origin, "for-each-ref", "--format=%(refname:short)", "refs/tags"), "archive/note-new-note")
        self.assertIn("--pr docs/note-new-note", self.calls("agent-flow land push")[0])
        self.assertEqual(self.calls("gh"), [], "GitHub is agent-flow's to call")

    def test_a_refused_commit_leaves_the_vault_as_it_was(self):
        self.draft()
        self.put(SOURCE, "a line\n" * 310)
        self.ok("track", "new-note", SOURCE)
        self.with_proposals()
        before = (self.vault / HARNESS).read_bytes()
        self.refused(*self.land("--edits", "new-note", "all"), why="over 300")
        self.assertEqual((self.vault / HARNESS).read_bytes(), before)
        self.assertEqual(self.git(self.vault, "ls-files", "--others").splitlines(), [NOTE, SOURCE])
        self.assertEqual(self.git(self.vault, "status", "--porcelain", "-uno"), "")
        self.assertEqual(self.run_of("new-note")["stage"], "drafted")
        self.ok(*self.land("--edits", "new-note", "all", "--allow-large", "a long transcript"))

    def test_a_commit_over_the_wall_names_its_reason(self):
        self.draft()
        self.put(SOURCE, "a line\n" * 700)
        self.ok("track", "new-note", SOURCE)
        self.refused(*self.land("--allow-large", "one file"), why="small-commits")
        self.ok("land", "--run", "new-note", self.message(more="Large-commit: one source file\n"),
                "--body-file", self.message("the PR body"), "--allow-large", "one file")

    def test_a_commit_holding_a_file_nobody_approved_is_not_pushed(self):
        self.draft()
        self.hook(self.vault / ".git", "pre-commit", "echo x > stray.txt; git add stray.txt")
        stop = self.refused(*self.land(), why="stray.txt")
        self.assertEqual((len(stop["commits"]), self.calls("agent-flow land push")), (1, []))
        self.refused(*self.land(), why="stray.txt")

    def test_a_commit_that_lacks_a_file_is_reported_as_made(self):
        self.draft()
        self.hook(self.vault / ".git", "pre-commit", f'git rm -q --cached "{SOURCE}"')
        stop = self.refused(*self.land(), why="lacks raw/New Source.md")
        self.assertEqual(stop["commits"], [self.git(self.vault, "rev-parse", "HEAD")])

    def test_landing_needs_an_agent_flow_that_can_land(self):
        self.draft()
        def without_land(base, env):
            (base / "bin/agent-flow").write_text(
                "#!/bin/sh\necho '[ERR] Unknown command: land' >&2; echo 'its usage, at length' >&2; exit 2\n")
        for change, why in ((without_land, "Unknown command: land"), (agent_flow.outdate, "0.1.0 is too old"),
                            (agent_flow.remove, "not installed")):
            change(self.base, self.env)
            self.assertIn(why, self.ok("plan", "new-note")["problems"][0])
            self.refused(*self.land(), why=why)
        self.assertEqual(self.git(self.vault, "ls-files", "--others").splitlines(), [NOTE, SOURCE])

    def test_a_run_needs_agent_flow_to_open_but_never_to_be_dropped(self):
        self.draft("waiting")
        for change, why in ((agent_flow.outdate, "0.1.0 is too old"), (agent_flow.remove, "not installed")):
            change(self.base, self.env)
            self.refused("open", "another", why=why)
        self.assertEqual([run["slug"] for run in self.ok("pending")["runs"]], ["waiting"])
        self.ok("discard", "waiting")
        self.assertEqual(self.git(self.vault, "status", "--porcelain"), "")

    def test_land_refuses_what_the_user_did_not_approve(self):
        self.draft()
        self.with_proposals()
        self.put(NOTE, page("Typed in the editor."))
        stop = self.refused(*self.land(), why="changed after the agent's last write")
        self.assertIn("+Typed in the editor.", stop["difference"])
        seen = ("--seen", "new-note", stop["sha256"])
        self.put(SOURCE, "another source\n")
        self.refused(*self.land(*seen), why="track it again")
        self.ok("track", "new-note", SOURCE)
        self.put(HARNESS, page("An edit of the user's."))
        self.refused(*self.land(*seen, "--edits", "new-note", "1"), why="has uncommitted changes")
        self.refused(*self.land(*seen, "--edits", "new-note", "5"), why="ids are")
        self.git(self.vault, "add", HARNESS)
        self.refused(*self.land(*seen), why="already staged")
        self.git(self.vault, "restore", "--staged", "--worktree", HARNESS)
        self.put(MAP, "---\nType: structure\n---\n")
        self.git(self.vault, "commit", "-qam", "the map lost its line")
        self.git(self.vault, "push", "-q", "origin", "main")
        self.refused(*self.land(*seen, "--edits", "new-note", "2"), why="0 times, not once")
        self.assertEqual(self.calls("agent-flow land push"), [])
        self.assertEqual(self.ok(*self.land(*seen))["level"], True)

    def test_land_needs_the_base_branch_level_with_origin(self):
        self.draft()
        self.put("111.cs/CS-Local.md", page())
        self.git(self.vault, "add", "111.cs/CS-Local.md")
        self.git(self.vault, "commit", "-qm", "a commit origin lacks")
        self.refused(*self.land(), why="holds 1 commit(s) origin lacks")
        self.assertIn("origin lacks", self.ok("plan", "new-note")["problems"][0])
        self.git(self.vault, "push", "-q", "origin", "main")
        self.git(self.vault, "reset", "-q", "--hard", "HEAD~1")  # now behind origin
        self.assertEqual(self.ok(*self.land())["level"], True)
        self.assertTrue((self.vault / "111.cs/CS-Local.md").is_file())

    def test_a_stopped_landing_resumes_and_cannot_be_discarded(self):
        self.draft()
        self.git(self.vault, "push", "-q", "origin", "HEAD:refs/tags/archive/note-new-note")  # so the branch is dated
        (self.base / "fail-merge").touch()
        stop = self.refused(*self.land(), why="merge: ")
        self.assertRegex(stop["branch"], r"^docs/note-new-note-\d{8}$")
        self.assertEqual(stop["pr"], "https://github.com/o/r/pull/7")
        self.assertEqual(self.run_of("new-note")["stage"], "pr open")
        self.refused("discard", "new-note", why="committed already")
        (self.base / "fail-merge").unlink()
        done = self.ok("land", "--run", "new-note", self.message())
        self.assertEqual((done["commits"], done["branch"], done["pr"], done["level"]),
                         (stop["commits"], stop["branch"], stop["pr"], True))
        self.assertIn(f"--pr {stop['branch']} ", self.calls("agent-flow land push")[-1], "a later day must not date it anew")
        self.assertEqual(self.ok("pending"), {"runs": []})

    def test_one_landing_runs_at_a_time(self):
        self.draft()
        with open(self.vault / ".git/zkfy-land.lock", "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.refused(*self.land(), why="another landing is running")
        self.assertEqual(self.run_of("new-note")["stage"], "drafted")
        self.ok(*self.land())

    def test_several_runs_land_as_one_pull_request(self):
        self.draft()
        self.draft("other", OTHER, "raw/Other.md")
        plan = self.ok("plan", "new-note", "other")
        self.assertEqual((plan["branch"], plan["base"], plan["on"], plan["ahead"], plan["behind"]),
                         ("docs/notes-new-note-and-1-more", "main", "main", 0, 0))
        done = self.ok("land", "--run", "new-note", self.message(), "--run", "other",
                       self.message("docs(tools): add the Other note"), "--title", "docs: two notes",
                       "--body-file", self.message("body"))
        first, second = (self.git(self.vault, "show", "--name-only", "--format=", c) for c in done["commits"])
        self.assertIn(NOTE, first)
        self.assertNotIn(OTHER, first)
        self.assertIn(OTHER, second)
        self.assertEqual((done["branch"], done["level"]), (plan["branch"], True))
        self.assertEqual(plan["problems"], [])
        self.assertEqual(done["pr"][-2:], "/7")
        self.assertIn("--title docs: two notes", self.calls("agent-flow land push")[0])
        self.assertEqual(self.ok("pending"), {"runs": []})

    def test_a_name_origin_already_holds_gets_a_date(self):
        self.draft()
        self.git(self.vault, "push", "-q", "origin", "HEAD:refs/tags/archive/note-new-note")
        branch = self.ok("plan", "new-note")["branch"]
        self.assertRegex(branch, r"^docs/note-new-note-\d{8}$")
        self.assertEqual(self.ok(*self.land())["branch"], branch)

    def test_a_refused_push_keeps_the_commit_for_the_next_try(self):
        self.draft()
        self.draft("other", OTHER, "raw/Other.md")
        hook = self.hook(self.origin, "pre-receive")
        stop = self.refused(*self.land(), why="origin refused")
        self.assertEqual((len(stop["commits"]), stop["pr"], self.run_of("new-note")["stage"]), (1, None, "committed"))
        self.refused(*self.land(slug="other"), why="Finish landing new-note first")
        hook.unlink()
        done = self.ok(*self.land())
        self.assertEqual((done["commits"], done["level"]), (stop["commits"], True))
        self.ok(*self.land(slug="other"))

    def test_the_record_follows_a_commit_that_was_rebased(self):
        self.draft()
        hook = self.hook(self.origin, "pre-receive")
        first = self.refused(*self.land(), why="origin refused")["commits"]
        hook.unlink()
        self.origin_moves()
        self.hook(self.origin, "pre-receive")
        second = self.refused(*self.land(), why="origin refused")["commits"]
        self.assertNotEqual(first, second)
        hook.unlink()
        self.assertEqual(self.ok(*self.land())["commits"], second)

    # --- a landing killed halfway ---

    def killed(self, hook, *land, where=None):
        command = [sys.executable, "-B", str(SCRIPT), "--vault", str(self.vault), *land]
        self.assertEqual(kill_in(where or self.vault / ".git", hook, command, self.env), -9)

    def staged(self):
        return self.git(self.vault, "diff", "--cached", "--name-only")

    def test_a_landing_killed_before_its_commit_can_be_dropped(self):
        for edits in ("none", "all"):
            with self.subTest(edits=edits):
                self.draft()
                self.with_proposals()
                before = (self.vault / HARNESS).read_bytes(), (self.vault / MAP).read_bytes()
                self.killed("pre-commit", *self.land("--edits", "new-note", edits))
                self.assertEqual(self.run_of("new-note")["stage"], "drafted")
                self.ok("discard", "new-note")
                self.assertEqual(((self.vault / HARNESS).read_bytes(), (self.vault / MAP).read_bytes()), before)
                self.assertEqual((self.staged(), self.git(self.vault, "status", "--porcelain")), ("", ""))

    def test_a_run_is_not_dropped_while_the_commit_of_its_killed_landing_goes_on(self):
        self.draft()
        pid, go = self.base / "pid", self.base / "go"
        hook = self.vault / ".git/hooks/pre-commit"
        hook.write_text(f'#!/bin/sh\nwhile [ ! -s "{pid}" ]; do sleep 0.05; done\nkill -9 $(cat "{pid}")\n'
                        f'while [ ! -e "{go}" ]; do sleep 0.05; done\n')
        hook.chmod(0o755)
        p = subprocess.Popen([sys.executable, "-B", str(SCRIPT), "--vault", str(self.vault), *self.land()],
                             env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pid.write_text(str(p.pid))
        self.assertEqual(p.wait(), -9)
        self.refused("discard", "new-note", why="another landing")
        self.assertTrue((self.vault / NOTE).is_file())
        go.touch()
        for _ in range(100):
            if self.refused("discard", "new-note")["error"].startswith("new-note is committed already"):
                break
            time.sleep(0.1)
        else:
            self.fail("the commit that went on was not found")
        hook.unlink()

    def test_a_landing_killed_before_its_commit_can_be_run_again(self):
        self.draft()
        self.with_proposals()
        self.killed("pre-commit", *self.land("--edits", "new-note", "all"))
        self.ok(*self.land("--edits", "new-note", "1"))
        self.assertIn("[[CS-New-Note]]", (self.vault / HARNESS).read_text())
        self.assertNotIn("[[CS-New-Note]]", (self.vault / MAP).read_text())
        self.assertEqual(self.git(self.vault, "status", "--porcelain"), "")

    def test_a_landing_killed_after_its_commit_is_finished_and_never_dropped(self):
        for edits in ("none", "all"):
            with self.subTest(edits=edits):
                self.draft("run-" + edits, f"111.cs/CS-{edits.title()}-Note.md", f"raw/{edits}.md")
                land = self.land(slug="run-" + edits)
                if edits == "all":
                    self.ok("propose", "run-all", "--file", self.propose("run-all", {
                        "path": HARNESS, "kind": "backlink", "heading": "### Links", "text": "- [[CS-All-Note]]"}))
                    land = (*land, "--edits", "run-all", "all")
                self.killed("post-commit", *land)
                made = self.git(self.vault, "rev-parse", "HEAD")
                self.assertEqual(self.run_of("run-" + edits)["stage"], "committed")
                self.refused("discard", "run-" + edits, why="committed already")
                self.assertTrue((self.vault / f"raw/{edits}.md").is_file())
                self.assertEqual(self.ok(*land)["commits"], [made])

    def test_the_second_of_two_runs_killed_after_its_commit_is_found(self):
        self.draft()
        self.draft("other", OTHER, "raw/Other.md")
        both = ("land", "--run", "new-note", self.message(), "--run", "other", self.message("docs(tools): add Other"),
                "--title", "docs: two notes", "--body-file", self.message("body"))
        self.hook(self.vault / ".git", "commit-msg", 'grep -q "add Other" "$1" && exit 1; exit 0')
        self.refused(*both)
        (self.vault / ".git/hooks/commit-msg").unlink()
        self.killed("post-commit", *both)
        self.assertEqual([r["stage"] for r in self.ok("pending")["runs"]], ["committed", "committed"])
        self.assertEqual(len(self.ok(*both)["commits"]), 2)

    def test_a_landing_killed_while_it_pushes_on_a_moved_base_is_finished(self):
        self.draft()
        hook = self.hook(self.origin, "pre-receive")
        first = self.refused(*self.land(), why="origin refused")["commits"]
        hook.unlink()
        self.origin_moves()
        self.killed("pre-receive", *self.land(), where=self.origin)
        self.assertNotEqual(self.git(self.vault, "rev-parse", "HEAD"), first[0])
        self.assertEqual(self.ok(*self.land())["commits"], [self.git(self.vault, "log", "-1", "--format=%H", "--", NOTE)])

    def test_a_commit_that_holds_the_note_and_more_stops_the_run(self):
        self.draft()
        self.killed("pre-commit", *self.land())
        self.put("docs/more.md", "x\n")
        self.git(self.vault, "add", "-A")
        self.git(self.vault, "commit", "-qnm", "everything at once")
        self.refused("discard", "new-note", why="docs/more.md")
        self.refused(*self.land(), why="docs/more.md")
        self.ok("discard", "new-note", "--keep", NOTE, SOURCE)
        self.assertTrue((self.vault / NOTE).is_file())
        self.assertEqual(self.ok("pending"), {"runs": []})

    def test_a_note_the_user_changes_after_the_killed_commit_does_not_hide_that_commit(self):
        self.draft()
        self.killed("post-commit", *self.land())
        self.put(NOTE, page("Fixed by hand."))
        self.git(self.vault, "commit", "-qnm", "a fix by hand", "--", NOTE)
        self.assertEqual(self.run_of("new-note")["stage"], "committed")
        self.refused("discard", "new-note", why="committed already")

    def test_a_killed_landing_is_settled_on_its_own_branch_only(self):
        self.draft()
        self.killed("post-commit", *self.land())
        self.git(self.vault, "checkout", "-q", "-b", "elsewhere", "HEAD~1")
        self.refused("discard", "new-note", why="main")
        self.git(self.vault, "checkout", "-q", "main")
        self.refused("discard", "new-note", why="committed already")

    def test_a_commit_is_recognised_when_git_converts_line_endings(self):
        self.git(self.vault, "config", "core.autocrlf", "input")
        self.draft()
        (self.vault / SOURCE).write_bytes(b"one\r\ntwo\r\n")
        self.ok("track", "new-note", SOURCE)
        self.killed("post-commit", *self.land())
        self.refused("discard", "new-note", why="committed already")
        self.ok(*self.land())

    def test_another_run_learns_whose_killed_commit_is_in_the_way(self):
        self.draft()
        self.killed("post-commit", *self.land())
        self.draft("other", OTHER, "raw/Other.md")
        self.refused(*self.land(slug="other"), why="Finish landing new-note first")

    def test_a_run_of_an_older_version_still_lands(self):
        self.draft()
        ref = "refs/note-land/new-note"
        manifest = json.loads(self.git(self.vault, "cat-file", "blob", f"{ref}:manifest.json"))
        self.assertLessEqual({"adding", "attempt"}, set(manifest))
        for key in ("adding", "attempt"):
            del manifest[key]
        old = self.base / "manifest.json"
        old.write_text(json.dumps(manifest))
        blob = self.git(self.vault, "hash-object", "-w", str(old))
        rows = [r for r in self.git(self.vault, "ls-tree", ref).splitlines() if not r.endswith("manifest.json")]
        tree = subprocess.run(["git", "-C", str(self.vault), "mktree"], input="\n".join([*rows, f"100644 blob {blob}\tmanifest.json"]) + "\n",
                              stdout=subprocess.PIPE, text=True, check=True).stdout.strip()
        self.git(self.vault, "update-ref", ref, tree)
        self.ok(*self.land())

    def test_propose_refuses_a_line_that_would_not_link_the_note(self):
        self.draft()
        def lines(**more):
            return self.propose("new-note", {"path": HARNESS, "kind": "backlink", "heading": "### Links", "text": "- [[CS-New-Note]]", **more})
        self.refused("propose", "new-note", "--file", lines(text="- [[CS-No-Such-Note]]"), why="does not resolve")
        self.refused("propose", "new-note", "--file", lines(text="- [[CS-Harness]]"), why="does not link")
        self.refused("propose", "new-note", "--file", lines(kind="map"), why="is not a map")

    def test_runs_named_in_another_order_on_the_next_try_still_land(self):
        self.draft()
        self.draft("other", OTHER, "raw/Other.md")
        both = [("--run", "new-note", self.message()), ("--run", "other", self.message("not a commit subject"))]
        body = ("--title", "docs: two notes", "--body-file", self.message("body"))
        self.hook(self.vault / ".git", "commit-msg", 'grep -q "not a commit" "$1" && exit 1; exit 0')
        self.refused("land", *both[0], *both[1], *body)
        self.assertEqual([r["stage"] for r in self.ok("pending")["runs"]], ["committed", "drafted"])
        self.origin_moves()
        done = self.ok("land", "--run", "other", self.message("docs(tools): add the Other note"), *both[0], *body)
        self.assertEqual((len(done["commits"]), done["level"]), (2, True))


if __name__ == "__main__":
    unittest.main()
