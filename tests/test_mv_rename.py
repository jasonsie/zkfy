"""The mv skill's rename and move, through mv.py's command line only.
Run: python3 -B -m unittest discover -s tests -p 'test_mv_rename.py' -v"""
import json
import os
import signal
from pathlib import Path
import subprocess
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import agent_flow  # noqa: E402
from vault_case import ROOT, VaultCase  # noqa: E402

SCOPE = {"version": 1, "domains": {"cs": "111.cs", "tools": "555.tools"}, "maps": ["000.Index"]}
OLD, NEW = "111.cs/CS-Old-Name.md", "111.cs/CS-New-Name.md"
USER, MAP = "111.cs/CS-User.md", "000.Index/CS-Map.md"


def page(body="Body.", mode="atom"):
    return (f"---\nDate: 2026-11-01\nType: literature\nMode: {mode}\nCategories: [CS]\nAliases: [Older]\n---\n"
            f"### Definition\n{body}\n### Links\n")


FILES = {
    "docs/knowledge/scope.json": json.dumps(SCOPE),
    OLD: page("It is [[CS-User]]'s. ![[pic.png]]"),
    USER: page("See [[CS-Old-Name]], [[CS-Old-Name#Definition|the old one]], `[[CS-Old-Name]]` and [[CS-Old-Name]].\n"
               "| [[CS-Old-Name\\|cell]] |\n[CS-Old-Name.md](CS-Old-Name.md) and [[Older]]."),
    MAP: "---\nType: structure\n---\n- [[CS-Old-Name]] old words\n",
    "111.cs/CS-Taken.md": page(),
    "555.tools/CS-Elsewhere.md": page(),
    "555.tools/Tools-Folder.md": page(),
    "raw/pic.png": b"\x89PNG\r\n",
}


class RenameTest(VaultCase):
    SCRIPT, FILES = "skills/update/mv/mv.py", FILES

    def started(self, to=NEW, note=OLD):
        self.ok("snapshot", note)
        self.ok("edit-check", note)
        return self.ok("rename", note, "--to", to)

    def approve(self, note=OLD, *options):
        review = self.ok("review", note)
        return ("land", note, "--approved", review["fingerprint"], "--message-file",
                self.message("docs(cs): rename the note"), *options)

    def test_nothing_is_renamed_before_the_approve_and_the_gate_shows_each_line(self):
        before = self.holds()
        self.started()
        review = self.ok("review", OLD)
        self.assertEqual(self.holds(), before)
        self.assertEqual((review["rename"]["from"], review["rename"]["to"]), (OLD, NEW))
        self.assertEqual({(l["from"], l["line"]) for l in review["rename"]["links"]},
                         {(USER, 9), (USER, 10), (USER, 11), (MAP, 4)})
        self.assertEqual(review["problems"], [])

    def test_land_moves_the_note_and_rewrites_each_link_where_it_stands(self):
        self.started()
        self.ok(*self.approve())
        self.assertFalse((self.vault / OLD).exists())
        self.assertEqual(self.read(NEW), FILES[OLD])
        self.assertIn("See [[CS-New-Name]], [[CS-New-Name#Definition|the old one]], `[[CS-Old-Name]]` and [[CS-New-Name]].",
                      self.read(USER))
        self.assertIn("| [[CS-New-Name\\|cell]] |", self.read(USER))
        self.assertIn(f"[CS-Old-Name.md]({NEW}) and [[Older]].", self.read(USER), "the label and an alias stay")
        self.assertIn("- [[CS-New-Name]] old words", self.read(MAP))
        self.assertEqual(self.git(self.vault, "status", "--porcelain"), "")
        self.assertEqual(self.origin_main(), self.git(self.vault, "rev-parse", "HEAD"))
        self.assertEqual(self.git(self.vault, "for-each-ref", "refs/note-update"), "")

    def test_a_move_to_another_folder_keeps_the_name_and_bare_links(self):
        self.started("555.tools/CS-Old-Name.md")
        self.ok(*self.approve())
        self.assertTrue((self.vault / "555.tools/CS-Old-Name.md").is_file())
        self.assertIn("[[CS-Old-Name]], [[CS-Old-Name#Definition", self.read(USER))

    def test_a_name_that_cannot_be_used_is_refused(self):
        self.ok("snapshot", OLD)
        for to, why in (("111.cs/CS-Taken.md", "already"), ("555.tools/CS-Taken.md", "already"),
                        ("111.cs/cs-old-name.md", "only the case"), ("111.cs/lowercase.md", "filename"),
                        ("111.cs/none/CS-New.md", "no folder"), ("raw/CS-New.md", "raw/"),
                        ("000.Index/CS-New.md", "map"), (OLD, "already")):
            with self.subTest(to=to):
                self.refused("rename", OLD, "--to", to, why=why)

    def test_a_move_that_breaks_a_relative_link_is_refused(self):
        self.put("111.cs/Shot.md", "x")
        self.put(OLD, page("![a](../raw/pic.png)"))
        self.ok("snapshot", OLD)
        self.refused("rename", OLD, "--to", "555.tools/deep/CS-Old-Name.md", why="no folder")
        (self.vault / "555.tools/deep").mkdir()
        self.refused("rename", OLD, "--to", "555.tools/deep/CS-Old-Name.md", why="../raw/pic.png")

    def add(self, files):
        """More notes on the base branch, on origin too."""
        for path, content in files.items():
            self.put(path, content)
        self.build(self.vault)
        self.git(self.vault, "add", ".")
        self.git(self.vault, "commit", "-qnm", "more")
        self.git(self.vault, "push", "-q")

    def test_each_way_to_write_a_link_follows(self):
        self.add({"555.tools/Tools-Rel.md": page("[a](../111.cs/CS-Old-Name.md#Definition) and [t](../111.cs/CS-Old-Name.md \"tip\")"),
                  "111.cs/CS-Dot.md": page("[a](./CS-Old-Name.md) [q](<CS-Old-Name.md>)"),
                  "111.cs/CS-Part.md": page("[[111.cs/CS-Old-Name|p]]")})
        self.started()
        self.ok(*self.approve())
        self.assertIn(f"[a]({NEW}#Definition) and [t]({NEW} \"tip\")", self.read("555.tools/Tools-Rel.md"))
        self.assertIn(f"[a]({NEW}) [q]({NEW})", self.read("111.cs/CS-Dot.md"))
        self.assertIn("[[111.cs/CS-New-Name|p]]", self.read("111.cs/CS-Part.md"))

    def test_embeds_and_labels_with_brackets_follow(self):
        self.add({"111.cs/CS-Odd.md": page("![x](../111.cs/CS-Old-Name.md) [a [b] c](CS-Old-Name.md) [[1]](CS-Old-Name.md) "
                                           "[![i](../raw/pic.png)](CS-Old-Name.md) [[../111.cs/CS-Old-Name]]"),
                  OLD: page("![a](./CS-User.md)")})
        (self.vault / "555.tools/deep").mkdir()
        self.started("555.tools/deep/CS-New-Name.md")
        self.ok(*self.approve())
        new = "555.tools/deep/CS-New-Name.md"
        self.assertIn(f"![x]({new}) [a [b] c]({new}) [[1]]({new}) [![i](../raw/pic.png)]({new}) [[{new[:-3]}]]",
                      self.read("111.cs/CS-Odd.md"))
        self.assertIn(f"![a]({USER})", self.read(new))

    def test_the_gate_lists_each_line_that_still_names_the_old_note(self):
        self.add({"111.cs/CS-Odd.md": page("```x```\n[late](CS-Old-Name.md)\n[ref]: CS-Old-Name.md\nCS-Old-Name-Two")})
        self.started()
        left = self.ok("review", OLD)["rename"]["left"]
        self.assertEqual([(l["from"], l["line"]) for l in left if l["from"] != USER],
                         [("111.cs/CS-Odd.md", 10), ("111.cs/CS-Odd.md", 11)])
        self.ok("rename", OLD, "--to", "555.tools/CS-Old-Name.md")
        left = self.ok("review", OLD)["rename"]["left"]
        self.assertEqual([(l["from"], l["line"]) for l in left if l["from"] != USER],
                         [("111.cs/CS-Odd.md", 10), ("111.cs/CS-Odd.md", 11)])

    def test_the_gate_lists_a_name_that_only_lost_its_first_word(self):
        self.add({"111.cs/CS-React-Hooks.md": page(), "111.cs/CS-Odd.md": page("```x```\n[[CS-React-Hooks]]")})
        self.started("React-Hooks", "111.cs/CS-React-Hooks.md")
        left = self.ok("review", "111.cs/CS-React-Hooks.md")["rename"]["left"]
        self.assertEqual([(l["from"], l["line"]) for l in left], [("111.cs/CS-Odd.md", 10)])

    def test_the_gate_lists_the_moved_notes_own_relative_lines(self):
        (self.vault / "111.cs/deep").mkdir()
        self.add({OLD: page('[r]: ./CS-User.md\n<img src="../raw/pic.png">\nand so on...')})
        self.started("111.cs/deep/CS-Old-Name.md")
        left = self.ok("review", OLD)["rename"]["left"]
        self.assertEqual([l["line"] for l in left if l["from"] == "111.cs/deep/CS-Old-Name.md"], [9, 10])
        self.ok("rename", OLD, "--to", NEW)
        self.assertEqual([l for l in self.ok("review", OLD)["rename"]["left"] if l["from"] == NEW], [])

    def test_a_link_that_waits_for_the_new_name_does_not_stop_the_rename(self):
        self.add({"555.tools/Tools-Folder.md": page("planned: [[CS-New-Name]]")})
        self.started()
        self.ok(*self.approve())

    def test_a_link_by_the_end_of_the_path_follows(self):
        self.add({"111.cs/deep/CS-Part.md": page(), USER: page("[[deep/CS-Part]]")})
        self.started("CS-Whole.md", "111.cs/deep/CS-Part.md")
        self.ok(*self.approve("111.cs/deep/CS-Part.md"))
        self.assertIn("[[111.cs/deep/CS-Whole]]", self.read(USER))

    def test_the_moved_notes_own_relative_links_follow(self):
        self.add({OLD: page("[a](./CS-User.md) [b](../555.tools/CS-Elsewhere.md)")})
        self.started("555.tools/CS-Old-Name.md")
        self.ok(*self.approve())
        self.assertIn(f"[a]({USER}) [b](../555.tools/CS-Elsewhere.md)", self.read("555.tools/CS-Old-Name.md"),
                      "the second still leads there")

    def test_a_rename_that_would_lead_a_link_elsewhere_is_refused(self):
        for files, line in (({"555.tools/CS-Old-Name.md": page("another")}, "CS-Old-Name"),
                            ({"555.tools/CS-Other.md": page().replace("[Older]", "[CS-New-Name]"),
                              "555.tools/CS-Third.md": page("[[CS-New-Name]]")}, "CS-New-Name")):
            with self.subTest(line=line):
                self.add(files)
                self.ok("snapshot", OLD)
                found = self.refused("rename", OLD, "--to", NEW, why="would lead elsewhere")
                self.assertIn(line, " ".join(link["link"] for link in found["links"]))
                self.ok("restore", OLD)
                for path in files:
                    self.git(self.vault, "rm", "-q", path)
                self.build(self.vault)
                self.git(self.vault, "add", ".")
                self.git(self.vault, "commit", "-qnm", "less")

    def test_a_link_that_turns_wrong_after_the_rename_was_asked_is_a_problem(self):
        self.started()
        self.add({"555.tools/CS-Old-Name.md": page("another")})
        self.assertIn("would lead elsewhere", " ".join(self.ok("review", OLD)["problems"]))
        self.refused(*self.approve(), why="would lead elsewhere")

    def test_a_folder_named_in_another_case_is_refused(self):
        self.add({"111.cs/Sub/CS-Keep.md": page()})
        self.ok("snapshot", OLD)
        self.refused("rename", OLD, "--to", "111.cs/sub/CS-New-Name.md", why="no folder")

    def test_a_link_the_user_took_out_without_committing_is_a_problem(self):
        self.put(MAP, self.read(MAP).replace("[[CS-Old-Name]]", "x"))
        self.started()
        self.assertIn(MAP, " ".join(self.ok("review", OLD)["problems"]))

    def test_clear_takes_the_rename_back_and_stop_leaves_everything(self):
        before = self.holds()
        self.started()
        self.ok("rename", OLD, "--clear")
        self.assertNotIn("rename", self.ok("review", OLD))
        self.ok("rename", OLD, "--to", NEW)
        self.ok("restore", OLD)
        self.assertEqual(self.holds(), before)

    def test_a_link_line_changed_after_the_approve_is_asked_again(self):
        self.started()
        land = self.approve()
        self.put(MAP, self.read(MAP).replace("old words", "new words"))
        self.refused(*land)
        self.assertTrue((self.vault / OLD).exists())

    def test_a_file_to_be_relinked_must_have_no_edit_of_the_users(self):
        self.started()
        self.put(USER, self.read(USER) + "typed\n")
        self.assertIn(USER, " ".join(self.ok("review", OLD)["problems"]))
        self.refused(*self.approve(), why=USER)

    def test_a_ticked_line_lands_with_the_new_name(self):
        self.ok("snapshot", OLD)
        self.ok("edit-check", OLD)
        lines = self.base / "lines.json"
        lines.write_text(json.dumps([{"path": "555.tools/Tools-Folder.md", "kind": "backlink",
                                      "text": "- [[CS-Old-Name]] too", "heading": "### Links"}]))
        self.ok("propose", OLD, "--file", str(lines))
        self.ok("rename", OLD, "--to", NEW)
        self.ok(*self.approve(OLD, "--edits", "all"))
        self.assertIn("- [[CS-New-Name]] too", self.read("555.tools/Tools-Folder.md"))

    def test_a_refused_commit_puts_everything_back(self):
        self.started()
        land = self.approve()
        before = self.holds()
        hook = self.vault / ".git/hooks/pre-commit"
        works = hook.read_text()
        hook.write_text("#!/bin/sh\nexit 1\n")
        self.refused(*land, why="commit")
        self.assertEqual(self.holds(), before)
        hook.write_text(works)
        self.ok(*land)

    def test_a_refused_push_is_finished_under_the_old_name(self):
        self.started()
        land = self.approve()
        hook = self.hook(self.origin / "hooks/pre-receive", "exit 1")
        (commit,) = self.refused(*land, why="origin refused")["commits"]
        self.assertEqual(self.ok("state", OLD)["next_step"], "land")
        hook.unlink()
        self.assertEqual(self.ok(*land)["commits"], [commit])
        self.assertEqual(self.origin_main(), commit)

    def test_an_edit_a_repointed_heading_a_rename_and_a_ticked_line_land_together(self):
        self.put(OLD, FILES[OLD].replace("### Links", "### Side\nAside.\n### Links"))
        self.put(USER, FILES[USER] + "[[CS-Old-Name#Side]]\n")
        self.git(self.vault, "commit", "-qnam", "side")
        self.git(self.vault, "push", "-q")
        self.ok("snapshot", OLD)
        self.put(OLD, self.read(OLD).replace("### Side", "### Aside"))
        self.ok("repoint", OLD, "--rename", "Side", "Aside")
        self.ok("edit-check", OLD)
        lines = self.base / "lines.json"
        lines.write_text(json.dumps([{"path": "555.tools/Tools-Folder.md", "kind": "backlink",
                                      "text": "- [[CS-Old-Name]] too", "heading": "### Links"}]))
        self.ok("propose", OLD, "--file", str(lines))
        self.ok("rename", OLD, "--to", "CS-New-Name")
        review = self.ok("review", OLD)
        self.assertEqual(review["proposals"][0]["lands_as"], "- [[CS-New-Name]] too")
        self.ok(*self.approve(OLD, "--edits", "all"))
        self.assertIn("[[CS-New-Name#Aside]]", self.read(USER))
        self.assertIn("### Aside", self.read(NEW))
        self.assertEqual(self.git(self.vault, "status", "--porcelain"), "")

    def test_a_link_origin_gained_after_the_approve_is_asked_again(self):
        self.started()
        land = self.approve()
        self.elsewhere({"555.tools/Tools-Folder.md": page("Also [[CS-Old-Name]].")})
        self.refused(*land, why="not what was approved")
        self.assertTrue((self.vault / OLD).exists())
        self.ok(*self.approve())
        self.assertIn("[[CS-New-Name]]", self.read("555.tools/Tools-Folder.md"))

    def killed(self, hook_name):
        """A landing killed while git runs `hook_name`."""
        self.started()
        land = self.approve()
        pid = self.base / "pid"
        hook = self.vault / ".git/hooks" / hook_name
        works = hook.read_text() if hook.exists() else None
        self.hook(hook, f'kill -9 $(cat "{pid}")\nsleep 1\nexit 1')
        p = subprocess.Popen([sys.executable, "-B", str(ROOT / self.SCRIPT), "--vault", str(self.vault), *land],
                             env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        pid.write_text(str(p.pid))
        self.assertEqual(p.wait(), -9)
        time.sleep(1.5)  # the hook outlives the script, and agent-flow's lock with it
        for _ in range(100):
            if not (self.vault / ".git/index.lock").exists() and not self.git(self.vault, "diff", "--cached", "--name-only"):
                break
            time.sleep(0.1)
        if works is None:
            hook.unlink()
        else:
            hook.write_text(works)
        return land

    def test_a_landing_that_stopped_is_found_again_by_any_of_its_names(self):
        for hook in ("pre-commit", "post-commit"):
            self.killed(hook)
            self.assertEqual(self.ok("edited")["unfinished"], [OLD])
            for name in (OLD, "CS-Old-Name", NEW, "CS-New-Name"):
                with self.subTest(hook=hook, name=name):
                    self.assertEqual(self.ok("resolve", name)["note"], OLD)
            if hook == "pre-commit":
                self.ok("restore", OLD)
                self.assertEqual(self.ok("edited")["unfinished"], [])

    def test_stop_brings_the_note_back_when_the_new_file_was_deleted_too(self):
        before = self.holds()
        self.killed("pre-commit")
        (self.vault / NEW).unlink()
        self.ok("restore", OLD)
        self.assertEqual(self.holds(), before)

    def test_text_typed_while_a_refused_landing_ran_is_kept(self):
        self.started()
        land = self.approve()
        hook = self.vault / ".git/hooks/pre-commit"
        self.hook(hook, f'echo "typed meanwhile" >> "{self.vault / NEW}"\nexit 1')
        self.assertEqual(self.refused(*land, why="commit")["typed_in"], [NEW])
        self.assertEqual(self.read(OLD), FILES[OLD])
        self.assertIn("typed meanwhile", self.read(NEW))
        self.assertIn("[[CS-Old-Name]]", self.read(USER))

    def test_a_landing_ended_with_everything_it_started_leaves_nothing_staged(self):
        hook = self.vault / ".git/hooks/pre-commit"
        def contents():  # not the modes: a rebuilt catalog may have another
            head, status, files = self.holds()
            return head, status, {path: data for path, (data, _) in files.items()}

        works, before = hook.read_text(), contents()
        real = self.hook(self.base / "real-hook", works.partition("\n")[2])
        for when in ("before the catalog", "after the catalog"):
            for then in ("restore", "land"):
                with self.subTest(when=when, then=then):
                    self.started()
                    land, ready = self.approve(), self.base / "ready"
                    pause = f'touch "{ready}"\nsleep 20\n'
                    hook.write_text("#!/bin/sh\n" + (f'"{real}" || exit 1\n' if when.startswith("after") else "") + pause)
                    p = subprocess.Popen([sys.executable, "-B", str(ROOT / self.SCRIPT), "--vault", str(self.vault), *land],
                                         env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                    for _ in range(200):
                        if ready.exists():
                            break
                        time.sleep(0.05)
                    os.killpg(p.pid, signal.SIGTERM)
                    p.wait()
                    ready.unlink()
                    hook.write_text(works)
                    self.assertEqual(self.ok("state", OLD)["next_step"], "review")
                    if then == "restore":
                        self.ok("restore", OLD)
                        self.assertEqual(contents(), before)
                    else:
                        self.ok(*self.approve())
                        self.assertEqual(self.git(self.vault, "status", "--porcelain"), "")
                        self.git(self.vault, "reset", "-q", "--hard", before[0])
                        self.git(self.vault, "push", "-qf", "origin", "HEAD:main")

    def test_a_landing_killed_before_its_commit_is_undone_by_stop(self):
        before = self.holds()
        self.killed("pre-commit")
        self.ok("restore", OLD)
        self.assertEqual(self.holds(), before)

    def test_a_rename_somebody_else_committed_can_be_ended(self):
        self.killed("pre-commit")
        self.put("docs/more.md", "x\n")
        self.git(self.vault, "add", "-A")
        self.git(self.vault, "commit", "-qnm", "everything at once")
        self.refused("restore", OLD, why="docs/more.md")
        self.ok("restore", OLD, "--keep")
        self.assertEqual(self.git(self.vault, "for-each-ref", "refs/note-update"), "")

    def test_a_landing_killed_before_its_commit_can_be_run_again(self):
        self.killed("pre-commit")
        self.ok(*self.approve())
        self.assertEqual(self.git(self.vault, "status", "--porcelain"), "")

    def test_a_landing_killed_after_its_commit_is_finished(self):
        land = self.killed("post-commit")
        self.assertEqual(self.ok("state", OLD)["next_step"], "land")
        self.ok(*land)
        self.assertEqual(self.origin_main(), self.git(self.vault, "rev-parse", "HEAD"))
        self.assertEqual(self.git(self.vault, "for-each-ref", "refs/note-update"), "")

    def test_a_bad_filename_is_something_mv_can_fix(self):
        self.put("111.cs/Badname.md", page())
        self.git(self.vault, "add", "111.cs/Badname.md")
        self.git(self.vault, "commit", "-qnm", "bad")
        self.git(self.vault, "push", "-q")
        (defect,) = [d for d in self.ok("state", "111.cs/Badname.md")["defects"] if d["rule"] == "filename"]
        self.assertTrue(defect["pickable"])


if __name__ == "__main__":
    unittest.main()
