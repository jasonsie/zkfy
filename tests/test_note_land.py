"""note_land.py through its command line only, the way the note-land skill runs it, against a temporary
vault (spaces and CJK in its path).
Run: python3 -B -m unittest discover -s tests -p 'test_note_land.py' -v"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).parents[1] / "scripts" / "note_land.py"
NOTE, SOURCE = "111.cs/CS-New-Note.md", "raw/New Source.md"
OTHER = "555.tools/Tools-Other-Note.md"
HARNESS, MAP = "111.cs/CS-Harness.md", "000.Index/CS Map.md"
SCOPE = {"version": 1, "domains": {"cs": "111.cs", "tools": "555.tools"}, "maps": ["000.Index"]}


def page(body="Body."):
    return (f"---\nDate: 2026-11-01\nType: literature\nMode: thesis\nCategories: [CS]\nAliases: []\n---\n"
            f"### Abstract\n{body}\n### Links\n")


FILES = {
    "docs/knowledge/scope.json": json.dumps(SCOPE),
    HARNESS: page(),
    MAP: "---\nType: structure\n---\n- [[CS-Harness]]\n",
    ".claude/index.md": "catalog\n",
}


class NoteLandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="note land 空間 ")
        self.base = Path(self.tmp.name).resolve()
        self.vault = self.base / "CS 筆記 vault"
        self.env = dict(os.environ)
        self.git(self.base, "init", "-q", "-b", "main", str(self.vault))
        for name, text in FILES.items():
            self.put(name, text)
        self.git(self.vault, "config", "user.email", "test@example.invalid")
        self.git(self.vault, "config", "user.name", "Note Land Test")
        self.git(self.vault, "add", ".")
        self.git(self.vault, "commit", "-qm", "fixture")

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
        self.draft()
        links = {"path": HARNESS, "kind": "backlink", "heading": "### Links", "text": "- [[CS-New-Note]]"}
        line = {"path": MAP, "kind": "map", "after": "- [[CS-Harness]]", "text": "- [[CS-New-Note]]"}
        lost = {**line, "after": "- [[CS-Gone]]"}
        there = {**line, "text": "- [[CS-Harness]]"}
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
                         ({**good, "heading": "### Links"}, "either"), ({**good, "path": NOTE}, "not a file git tracks")):
            self.refused("propose", "new-note", "--file", self.propose("new-note", bad), why=why)
        self.assertEqual(self.ok("plan", "new-note")["runs"][0]["proposals"], [])

    def test_plan_counts_the_commit_against_the_limit(self):
        self.draft()
        run = self.ok("plan", "new-note")["runs"][0]
        self.assertEqual((run["files"][NOTE], run["files"][SOURCE]),
                         ({"state": "same", "lines": 10}, {"state": "same", "lines": 1}))
        self.assertEqual((run["lines"], run["over_limit"], len(run["note_sha256"])), (11, False, 64))
        self.put(SOURCE, "line\n" * 300)
        run = self.ok("plan", "new-note")["runs"][0]
        self.assertEqual((run["files"][SOURCE]["state"], run["lines"], run["over_limit"]), ("changed", 310, True))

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

    def test_discard_asks_before_dropping_a_later_change(self):
        self.draft()
        self.put(NOTE, page("Typed in the editor."))
        stop = self.refused("discard", "new-note", why="changed after it was last tracked")
        self.assertIn("+Typed in the editor.", stop["difference"])
        self.assertTrue((self.vault / SOURCE).is_file())
        self.assertEqual(self.ok("discard", "new-note", "--force")["deleted"], [NOTE, SOURCE])


if __name__ == "__main__":
    unittest.main()
