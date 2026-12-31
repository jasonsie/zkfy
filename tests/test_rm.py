"""rm.py through its command line only, the way the rm skill runs it.
Run: python3 -B -m unittest discover -s tests -p 'test_rm.py' -v"""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import agent_flow  # noqa: E402
import vault_case  # noqa: E402

NOTE = "111.cs/CS-Old-Idea.md"
TARGET = "111.cs/CS-New-Idea.md"
LINKING = "111.cs/CS-Linking.md"
FRONT = "111.cs/CS-Front.md"
MAP = "000.Index/CS Map.md"
CLIP = "111.cs/CS-Clip-Page.md"
IMAGES = "raw/assets/CS-Clip-Page"
SCOPE = {"version": 1, "domains": {"cs": "111.cs", "tools": "555.tools"}, "maps": ["000.Index"]}


def page(body="Body.", links="", mode=None, aliases="[]", front=""):
    mode_line = f"Mode: {mode}\n" if mode else ""
    return (f"---\nDate: 2026-11-01\nType: literature\n{mode_line}Categories: [CS]\nAliases: {aliases}\n{front}---\n"
            f"### Abstract\n{body}\n### Links\n{links}")


LINKING_TEXT = page(
    "Source: [[CS-Old-Idea|the old idea]], 2026.\n"
    "See [[CS-Old-Idea#Abstract]] and [[CS-New-Idea]].\n"
    "| [[CS-Old-Idea\\|old]] | a cell |\n"
    "Read [the page](111.cs/CS-Old-Idea.md#Abstract).\n"
    "Typed as `[[CS-Old-Idea]]`.\n"
    "```\n[[CS-Old-Idea]]\n```",
    "- [[CS-Old-Idea]] — why it matters\n- [[Old Idea]] and [[CS-New-Idea]]\n- [[CS-New-Idea]] stays\n")

FILES = {
    "docs/knowledge/scope.json": json.dumps(SCOPE),
    NOTE: page("Old.", "- [[CS-New-Idea]]\n", aliases="[Old Idea]"),
    TARGET: page("New."),
    LINKING: LINKING_TEXT,
    FRONT: page(front="Before: '[[CS-Old-Idea]]'\nNext: ''\n"),
    MAP: "---\nType: structure\n---\n- [[CS-Old-Idea]]\n- [[CS-New-Idea]]\n",
    CLIP: page("![[CS-Clip-Page-01-a.png]]\n![[CS-Clip-Page-02-b.png]]\n![[shared.png]]", mode="clip"),
    f"{IMAGES}/CS-Clip-Page-01-a.png": b"\x89PNG\0a",
    f"{IMAGES}/CS-Clip-Page-02-b.png": b"\x89PNG\0b",
    f"{IMAGES}/assets.json": "{}\n",
    "z.attachments/shared.png": b"\x89PNG\0s",
    "555.tools/Tools-Shows-Shared.md": page("![[shared.png]]"),
    "555.tools/Tools-Long.md": page("line\n" * 400),
    "555.tools/Same-Name.md": page(),
    "111.cs/Same-Name.md": page(),
    "555.tools/Tools-Says-Same.md": page("See [[Same-Name]]."),
}


class NoteDeleteTest(vault_case.VaultCase):
    SCRIPT, FILES = "skills/delete/rm/rm.py", FILES

    # --- helpers ---

    def lines(self, plan, path):
        """{the line as it is: the line as it would be, or None when it goes} of the plan's links in `path`."""
        return {link["old"]: link["new"] for link in plan["links"] if link["from"] == path}

    def id_of(self, plan, text):
        (found,) = [str(link["id"]) for link in plan["links"] if text in link["old"]]
        return found

    def land(self, note=NOTE, *choices, large=None):
        plan = self.ok("plan", note, *choices)
        return ("land", note, *choices, "--approved", plan["fingerprint"],
                "--message-file", self.message("docs(cs): remove a note", large or ""),
                *(("--allow-large", large) if large else ()))

    def refs(self):
        return self.git(self.vault, "for-each-ref", "refs/note-delete")

    def test_the_plan_says_so_when_agent_flow_cannot_land_it(self):
        for change, why in ((agent_flow.outdate, "0.1.0 is too old"), (agent_flow.remove, "not installed")):
            change(self.base, self.env)
            self.assertIn(why, " ".join(self.ok("plan", NOTE)["problems"]))

    # --- what the gate shows ---

    def test_plan_shows_the_line_each_link_becomes(self):
        plan = self.ok("plan", NOTE)
        self.assertEqual(self.lines(plan, LINKING), {
            "Source: [[CS-Old-Idea|the old idea]], 2026.": "Source: the old idea, 2026.",
            "See [[CS-Old-Idea#Abstract]] and [[CS-New-Idea]].": "See CS-Old-Idea and [[CS-New-Idea]].",
            "| [[CS-Old-Idea\\|old]] | a cell |": "| old | a cell |",
            "Read [the page](111.cs/CS-Old-Idea.md#Abstract).": "Read the page.",
            "- [[CS-Old-Idea]] — why it matters": None,
            "- [[Old Idea]] and [[CS-New-Idea]]": "- Old Idea and [[CS-New-Idea]]",
        })
        self.assertEqual(self.lines(plan, FRONT), {"Before: '[[CS-Old-Idea]]'": "Before: ''"})
        self.assertEqual(self.lines(plan, MAP), {"- [[CS-Old-Idea]]": None})
        self.assertEqual([link["from"] for link in plan["links"] if link["map"]], [MAP])
        self.assertEqual((plan["note"], plan["problems"], plan["base"]), (NOTE, [], "main"))

    def test_plan_writes_nothing(self):
        before = self.holds()
        self.ok("plan", NOTE)
        self.assertEqual((self.holds(), self.refs()), (before, ""))

    def test_a_link_can_be_pointed_at_another_note(self):
        first = self.ok("plan", NOTE)
        ids = [self.id_of(first, text) for text in ("Source:", "See ", "| [[", "Read ", "why it matters", "Before:")]
        plan = self.ok("plan", NOTE, *(word for i in ids for word in ("--repoint", i, TARGET)))
        self.assertEqual(self.lines(plan, LINKING), {
            "Source: [[CS-Old-Idea|the old idea]], 2026.": "Source: [[CS-New-Idea|the old idea]], 2026.",
            "See [[CS-Old-Idea#Abstract]] and [[CS-New-Idea]].": "See [[CS-New-Idea#Abstract]] and [[CS-New-Idea]].",
            "| [[CS-Old-Idea\\|old]] | a cell |": "| [[CS-New-Idea\\|old]] | a cell |",
            "Read [the page](111.cs/CS-Old-Idea.md#Abstract).": "Read [the page](111.cs/CS-New-Idea.md#Abstract).",
            "- [[CS-Old-Idea]] — why it matters": "- [[CS-New-Idea]] — why it matters",
            "- [[Old Idea]] and [[CS-New-Idea]]": "- Old Idea and [[CS-New-Idea]]",
        })
        self.assertEqual(self.lines(plan, FRONT), {"Before: '[[CS-Old-Idea]]'": "Before: '[[CS-New-Idea]]'"})
        self.assertEqual(plan["problems"], [])

    def test_a_heading_the_other_note_lacks_is_left_out(self):
        self.put(NOTE, page("Old.\n### Detail\nMore."))
        self.put(LINKING, page("See [[CS-Old-Idea#Detail]]."))
        self.git(self.vault, "commit", "-qam", "a heading link")
        self.git(self.vault, "push", "-q")
        plan = self.ok("plan", NOTE, "--repoint", self.id_of(self.ok("plan", NOTE), "See "), TARGET)
        self.assertEqual(self.lines(plan, LINKING), {"See [[CS-Old-Idea#Detail]].": "See [[CS-New-Idea]]."})

    def test_a_note_sharing_its_name_is_linked_by_path(self):
        first = self.ok("plan", NOTE)
        plan = self.ok("plan", NOTE, "--repoint", self.id_of(first, "why it matters"), "111.cs/Same-Name.md")
        self.assertIn("- [[111.cs/Same-Name]] — why it matters", self.lines(plan, LINKING).values())
        self.assertEqual(plan["problems"], [])

    def test_a_link_is_not_pointed_at_its_own_note(self):
        self.put(TARGET, page("New.", "- [[CS-Old-Idea]] — it replaces this\n"))
        self.git(self.vault, "commit", "-qam", "the new idea names the old one")
        self.git(self.vault, "push", "-q")
        plan = self.ok("plan", NOTE)
        own = self.id_of(plan, "it replaces this")
        self.refused("plan", NOTE, "--repoint", own, TARGET, why="is in that note itself")

    def test_a_link_the_file_has_already_is_marked(self):
        first = self.ok("plan", NOTE)
        in_map = next(str(link["id"]) for link in first["links"] if link["map"])
        plan = self.ok("plan", NOTE, "--repoint", in_map, TARGET, "--repoint", self.id_of(first, "Before:"), TARGET)
        self.assertEqual({link["from"]: link["repeats"] for link in plan["links"] if link["outcome"] == "repoint"},
                         {MAP: True, FRONT: False})

    def test_a_line_can_be_dropped_kept_as_words_or_rewritten(self):
        first = self.ok("plan", NOTE)
        plan = self.ok("plan", NOTE, "--drop", self.id_of(first, "See "), "--unlink", self.id_of(first, "why it matters"),
                       "--text", self.id_of(first, "Source:"), "Source: [the talk](https://example.com/talk), 2026.")
        found = self.lines(plan, LINKING)
        self.assertIsNone(found["See [[CS-Old-Idea#Abstract]] and [[CS-New-Idea]]."])
        self.assertEqual(found["- [[CS-Old-Idea]] — why it matters"], "- CS-Old-Idea — why it matters")
        self.assertEqual(found["Source: [[CS-Old-Idea|the old idea]], 2026."], "Source: [the talk](https://example.com/talk), 2026.")

    def test_choices_that_cannot_be_made_are_refused(self):
        for args, why in ((("--drop", "99"), "no link 99"), (("--drop", "1", "--unlink", "1"), "more than one choice"),
                          (("--repoint", "1", "111.cs/CS-Missing.md"), "no note at"),
                          (("--repoint", "1", NOTE), "being deleted"), (("--text", "1", "two\nlines"), "one line")):
            with self.subTest(why=why):
                self.refused("plan", NOTE, *args, why=why)

    def test_a_line_that_would_break_a_link_is_a_problem(self):
        first = self.ok("plan", NOTE)
        plan = self.ok("plan", NOTE, "--text", self.id_of(first, "Source:"), "Source: [[CS-Never-Written]].")
        self.assertIn("CS-Never-Written", " ".join(plan["problems"]))

    def test_a_reason_that_cites_its_own_note_goes_with_the_link(self):
        line = "- Related to [[CS-Old-Idea]] because it says the same ([[#Abstract]], [here](#links))."
        self.put(LINKING, page(links=line + "\n"))
        self.git(self.vault, "commit", "-qam", "a reason with sections")
        self.git(self.vault, "push", "-q")
        self.assertEqual(self.lines(self.ok("plan", NOTE), LINKING), {line: None})

    def test_a_parent_list_line_keeps_its_place(self):
        self.put(LINKING, page(links="- [[CS-Old-Idea]]\n  - a child line\n"))
        self.git(self.vault, "commit", "-qam", "a nested list")
        self.git(self.vault, "push", "-q")
        self.assertEqual(self.lines(self.ok("plan", NOTE), LINKING), {"- [[CS-Old-Idea]]": "- CS-Old-Idea"})

    def test_links_that_could_mean_this_note_are_named(self):
        plan = self.ok("plan", "555.tools/Same-Name.md")
        self.assertEqual(plan["links"], [])
        self.assertEqual(plan["ambiguous"], [{"from": "555.tools/Tools-Says-Same.md", "link": "Same-Name",
                                              "then": "111.cs/Same-Name.md"}])

    def test_images_only_this_note_shows(self):
        plan = self.ok("plan", CLIP)
        only = [f"{IMAGES}/CS-Clip-Page-01-a.png", f"{IMAGES}/CS-Clip-Page-02-b.png", f"{IMAGES}/assets.json"]
        self.assertEqual((plan["images"], plan["deletes"]), (only, [CLIP]))
        self.assertEqual(self.ok("plan", CLIP, "--images")["deletes"], [CLIP, *only])

    def test_an_image_another_file_names_is_not_only_this_notes(self):
        for name, text in (("raw/Kept Source.md", "![[CS-Clip-Page-01-a.png]]\n"),
                           ("z.attachments/board.canvas", '{"file": "CS-Clip-Page-02-b.png"}\n')):
            self.put(name, text)
        self.git(self.vault, "add", "raw", "z.attachments")
        self.assertEqual(self.ok("plan", CLIP)["images"], [])

    def test_a_draft_that_shows_the_same_image_keeps_it(self):
        self.put("555.tools/Tools-Draft.md", page("![[CS-Clip-Page-01-a.png]]\n![[CS-Clip-Page-02-b.png]]"))
        self.assertEqual(self.ok("plan", CLIP)["images"], [])

    def test_canvas_embed_with_height_and_subpath_is_found_for_delete(self):
        canvas_path = "raw/assets/CS-Old-Idea/CS-Old-Idea-map.canvas"
        self.put(canvas_path, '{"nodes":[],"edges":[]}\n')
        self.put(NOTE, self.read(NOTE) + "![[CS-Old-Idea-map.canvas#g1|380]]\n")
        self.git(self.vault, "add", canvas_path, NOTE)
        self.git(self.vault, "commit", "-qam", "add canvas diagram")
        self.git(self.vault, "push", "-q")
        self.assertEqual(self.ok("plan", NOTE)["images"], [canvas_path])

    # --- what stops a delete ---

    def test_plan_names_what_would_stop_the_landing(self):
        self.put(LINKING, LINKING_TEXT + "- typed just now\n")
        self.assertIn(LINKING, " ".join(self.ok("plan", NOTE)["problems"]))
        self.put(NOTE, page("Old, edited."))
        self.assertIn("uncommitted edits", " ".join(self.ok("plan", NOTE)["problems"]))
        before = self.holds()
        self.refused(*self.land(), why="uncommitted")
        self.assertEqual(self.holds(), before)

    def test_an_uncommitted_edit_that_took_a_link_out_is_named(self):
        (self.vault / NOTE).unlink()
        self.put(MAP, "---\nType: structure\n---\n- [[CS-New-Idea]]\n")
        (self.vault / FRONT).unlink()
        self.put("555.tools/Tools-Long.md", "an edit with no such link\n")
        problems = self.ok("plan", NOTE)["problems"]
        self.assertEqual([path for p in problems for path in (MAP, FRONT) if p.startswith(path)], [MAP, FRONT])
        self.assertEqual(len(problems), 2)
        before = self.holds()
        self.refused(*self.land(), why="a link to")
        self.assertEqual(self.holds(), before)

    def test_notes_that_are_not_for_this_command(self):
        self.refused("plan", MAP, why="is a map")
        self.refused("plan", "111.cs/CS-Missing.md", why="no note at")
        self.put("111.cs/CS-Draft.md", page())
        self.refused("plan", "111.cs/CS-Draft.md", why="land skill")

    # --- the landing ---

    def test_land_removes_the_note_and_its_links_in_one_commit(self):
        before = self.git(self.vault, "rev-parse", "HEAD")
        self.put("555.tools/Tools-Long.md", "typed meanwhile\n")
        result = self.ok(*self.land())
        self.assertEqual((result["note"], result["level"]), (NOTE, True))
        self.assertEqual(self.git(self.vault, "rev-list", f"{before}..HEAD").split(), result["commits"])
        self.assertEqual(self.origin_main(), result["commits"][-1])
        changed = self.git(self.vault, "diff", "--name-status", "--no-renames", before, "HEAD", "--", ".", ":!.claude")
        self.assertEqual(sorted(changed.splitlines()), sorted([f"D\t{NOTE}", f"M\t{LINKING}", f"M\t{FRONT}", f"M\t{MAP}"]))
        self.assertIn("`[[CS-Old-Idea]]`", self.read(LINKING), "a link shown as code is text")
        self.assertNotIn("why it matters", self.read(LINKING))
        self.assertIn("Before: ''", self.read(FRONT))
        self.assertEqual(self.read("555.tools/Tools-Long.md"), "typed meanwhile\n")
        self.assertNotIn("CS-Old-Idea", self.git(self.vault, "show", "HEAD:.claude/index/manifest.json"))
        self.assertEqual(self.refs(), "")

    def test_land_deletes_the_images_when_told_to(self):
        self.ok(*self.land(CLIP, "--images"))
        self.assertEqual(self.git(self.vault, "ls-files", "raw", "z.attachments"), "z.attachments/shared.png")
        self.assertFalse((self.vault / IMAGES).exists(), "no empty folder stays")

    def test_land_refuses_what_differs_from_the_gate(self):
        land = self.land()
        self.put(FRONT, page("See [[CS-Old-Idea]] too.", front="Before: '[[CS-Old-Idea]]'\nNext: ''\n"))
        self.git(self.vault, "commit", "-qam", "a new link")
        self.git(self.vault, "push", "-q")
        before = self.holds()
        result = self.refused(*land, why="not what was approved")
        self.assertIn("See [[CS-Old-Idea]] too.", self.lines(result["plan"], FRONT))
        self.assertEqual((self.holds(), self.refs()), (before, ""))

    def test_land_sees_a_link_origin_gained_after_the_gate(self):
        land = self.land()
        self.elsewhere({"555.tools/Tools-New-Link.md": page(links="- [[CS-Old-Idea]]\n")})
        self.refused(*land, why="not what was approved")
        self.assertTrue((self.vault / NOTE).is_file())
        self.ok(*self.land())
        self.assertNotIn("CS-Old-Idea", self.read("555.tools/Tools-New-Link.md"))

    def test_a_refused_commit_puts_every_file_back(self):
        (self.vault / NOTE).chmod(0o600)
        before = self.holds()
        self.hook(self.vault / ".git/hooks/pre-commit", "echo no >&2; exit 1")
        self.refused(*self.land(), why="commit")
        self.assertEqual((self.holds(), self.refs()), (before, ""))

    def test_a_delete_stopped_after_its_commit_is_finished_by_the_same_command(self):
        hook = self.hook(self.origin / "hooks/pre-receive", "exit 1")
        land = self.land()
        (commit,) = self.refused(*land, why="origin refused")["commits"]
        self.assertFalse((self.vault / NOTE).exists())
        for spelled in (NOTE, NOTE.removesuffix(".md"), str(self.vault / NOTE)):
            self.refused("plan", spelled, why="committed already")
        self.assertEqual(self.ok("deleted"), {"deleted": [], "unfinished": [NOTE]})
        hook.unlink()
        self.assertEqual(self.ok("land", NOTE)["commits"], [commit], "a later session needs only the note's name")
        self.assertEqual((self.origin_main(), self.refs()), (commit, ""))

    def test_a_delete_killed_after_its_commit_is_finished(self):
        land = self.land()
        command = [sys.executable, "-B", str(vault_case.ROOT / self.SCRIPT), "--vault", str(self.vault), *land]
        self.assertEqual(vault_case.kill_in(self.vault / ".git", "post-commit", command, self.env), -9)
        commit = self.git(self.vault, "rev-parse", "HEAD")
        self.assertEqual(self.ok("deleted"), {"deleted": [], "unfinished": [NOTE]})
        self.assertEqual((self.ok("land", NOTE)["commits"], self.refs()), ([commit], ""))

    def test_a_delete_killed_before_its_commit_is_undone(self):
        for gone in (False, True):
            with self.subTest(deleted_by_the_user=gone):
                if gone:
                    (self.vault / NOTE).unlink()
                before, land = self.holds(), self.land()
                command = [sys.executable, "-B", str(vault_case.ROOT / self.SCRIPT), "--vault", str(self.vault), *land]
                self.assertEqual(vault_case.kill_in(self.vault / ".git", "pre-commit", command, self.env), -9)
                self.assertNotEqual(self.holds(), before)
                self.assertEqual(self.ok("deleted"), {"deleted": [NOTE] if gone else [], "unfinished": []})
                self.assertEqual((self.holds(), self.refs()), (before, ""))
        self.ok(*land)

    def killed_before_its_commit(self, *land):
        command = [sys.executable, "-B", str(vault_case.ROOT / self.SCRIPT), "--vault", str(self.vault), *land]
        self.assertEqual(vault_case.kill_in(self.vault / ".git", "pre-commit", command, self.env), -9)

    def test_a_killed_delete_brings_an_emptied_image_folder_back(self):
        before = self.holds()
        self.killed_before_its_commit(*self.land(CLIP, "--images"))
        self.assertTrue(any(not (self.vault / path).parent.exists() for path in before[2]), "a folder must have gone")
        self.assertEqual(self.ok("deleted"), {"deleted": [], "unfinished": []})
        self.assertEqual(self.holds(), before)

    def test_a_killed_delete_the_user_committed_in_part_is_left_to_them(self):
        self.killed_before_its_commit(*self.land())
        self.git(self.vault, "commit", "-qnm", "just the note", "--", NOTE)
        before = self.holds()
        self.assertEqual(self.ok("deleted"), {"deleted": [], "unfinished": []})
        self.assertEqual((self.holds(), self.refs()), (before, ""))

    def test_a_commit_of_the_user_during_the_landing_is_never_taken_for_the_delete(self):
        before = self.holds()
        land = self.land()
        hook = self.hook(self.vault / ".git/hooks/pre-commit",
                         'git update-ref HEAD "$(git commit-tree "HEAD^{tree}" -p HEAD -m mine)"; exit 1')
        self.refused(*land, why="commit")
        self.assertEqual((self.holds()[1:], self.ok("deleted")), (before[1:], {"deleted": [], "unfinished": []}))
        hook.unlink()

    def test_a_delete_somebody_else_committed_blocks_nothing(self):
        command = [sys.executable, "-B", str(vault_case.ROOT / self.SCRIPT), "--vault", str(self.vault), *self.land()]
        self.assertEqual(vault_case.kill_in(self.vault / ".git", "pre-commit", command, self.env), -9)
        self.put("docs/more.md", "x\n")
        self.git(self.vault, "add", "-A")
        self.git(self.vault, "commit", "-qnm", "everything at once")
        self.assertEqual(self.ok("deleted"), {"deleted": [], "unfinished": []})

    def test_a_long_note_needs_the_users_go(self):
        plan = self.ok("plan", "555.tools/Tools-Long.md")
        self.assertTrue(plan["over_limit"])
        self.refused(*self.land("555.tools/Tools-Long.md"), why="small-commits")
        self.assertTrue((self.vault / "555.tools/Tools-Long.md").is_file())
        self.ok(*self.land("555.tools/Tools-Long.md", large="one long note goes"))

    # --- a note deleted in Obsidian ---

    def test_a_note_the_user_deleted_is_finished(self):
        self.assertEqual(self.ok("deleted")["deleted"], [])
        (self.vault / NOTE).unlink()
        self.assertEqual(self.ok("deleted")["deleted"], [NOTE])
        self.assertEqual(self.lines(self.ok("plan", NOTE), MAP), {"- [[CS-Old-Idea]]": None})
        result = self.ok(*self.land())
        self.assertEqual((self.origin_main(), self.git(self.vault, "status", "--porcelain")), (result["commits"][-1], ""))

    def test_images_the_user_deleted_with_the_note_go_too(self):
        for path in (CLIP, f"{IMAGES}/CS-Clip-Page-01-a.png"):
            (self.vault / path).unlink()
        self.assertEqual(self.ok("plan", CLIP, "--images")["problems"], [])
        self.ok(*self.land(CLIP, "--images"))
        self.assertEqual(self.git(self.vault, "status", "--porcelain"), "")
        self.assertEqual(self.git(self.vault, "ls-files", "raw"), "")

    def test_the_first_landing_needs_the_approved_change(self):
        self.refused("land", NOTE, why="--approved")
        self.assertTrue((self.vault / NOTE).is_file())

    def test_a_refusal_leaves_a_note_the_user_deleted_deleted(self):
        (self.vault / NOTE).unlink()
        before = self.holds()
        self.hook(self.vault / ".git/hooks/pre-commit", "echo no >&2; exit 1")
        self.refused(*self.land(), why="commit")
        self.assertEqual(self.holds(), before)


if __name__ == "__main__":
    unittest.main()
