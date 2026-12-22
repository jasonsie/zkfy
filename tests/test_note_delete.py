"""note_delete.py through its command line only, the way the note-delete skill runs it.
Run: python3 -B -m unittest discover -s tests -p 'test_note_delete.py' -v"""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parent))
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
    SCRIPT, FILES = "note_delete.py", FILES

    # --- helpers ---

    def lines(self, plan, path):
        """{the line as it is: the line as it would be, or None when it goes} of the plan's links in `path`."""
        return {link["old"]: link["new"] for link in plan["links"] if link["from"] == path}

    def id_of(self, plan, text):
        (found,) = [str(link["id"]) for link in plan["links"] if text in link["old"]]
        return found

    def refs(self):
        return self.git(self.vault, "for-each-ref", "refs/note-delete")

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

    # --- what stops a delete ---

    def test_plan_names_what_would_stop_the_landing(self):
        self.put(LINKING, LINKING_TEXT + "- typed just now\n")
        self.assertIn(LINKING, " ".join(self.ok("plan", NOTE)["problems"]))
        self.put(NOTE, page("Old, edited."))
        self.assertIn("uncommitted edits", " ".join(self.ok("plan", NOTE)["problems"]))

    def test_notes_that_are_not_for_this_command(self):
        self.refused("plan", MAP, why="is a map")
        self.refused("plan", "111.cs/CS-Missing.md", why="no note at")
        self.put("111.cs/CS-Draft.md", page())
        self.refused("plan", "111.cs/CS-Draft.md", why="note-land")


if __name__ == "__main__":
    unittest.main()
