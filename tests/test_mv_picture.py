"""A picture drawn for a note, through mv.py's command line only: it lands with the note, or goes with the run.
Run: python3 -B -m unittest discover -s tests -p 'test_mv_picture.py' -v"""
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parent))
from vault_case import ROOT, VaultCase  # noqa: E402

NOTE = "111.cs/CS-Harness.md"
PLACE = "raw/assets/CS-Harness/CS-Harness-map.svg"
SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><rect width="9" height="9" fill="#fff"/></svg>\n'
TEXT = ("---\nDate: 2026-11-01\nType: literature\nMode: atom\nCategories: [CS]\nAliases: []\n---\n### Definition\nBody.\n"
        "### Map\n```\na -> b\n```\n### Links\n")


class PictureTest(VaultCase):
    SCRIPT = "skills/update/mv/mv.py"
    FILES = {"docs/knowledge/scope.json": json.dumps({"version": 1, "domains": {"cs": "111.cs"}, "maps": []}),
             NOTE: TEXT, "raw/assets/other/Taken.svg": SVG}

    def drawn(self, content=SVG, name="CS-Harness-map.svg"):
        path = self.base / "drawn" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return str(path)

    def placed(self):
        self.ok("snapshot", NOTE, "--tools", "diagram")
        made = self.ok("picture", NOTE, "--file", self.drawn())
        self.put(NOTE, TEXT.replace("```\na -> b\n```", made["embed"]))
        self.ok("edit-check", NOTE)
        return made

    def approve(self):
        return ("land", NOTE, "--approved", self.ok("review", NOTE)["fingerprint"], "--message-file",
                self.message("docs(cs): draw the harness"))

    def test_the_picture_lands_in_the_commit_of_its_note(self):
        self.assertEqual(self.placed(), {"note": NOTE, "picture": PLACE, "embed": "![[CS-Harness-map.svg]]"})
        review = self.ok("review", NOTE)
        self.assertEqual((review["pictures"], review["problems"]), ([PLACE], []))
        self.ok(*self.approve())
        changed = self.git(self.vault, "show", "--name-only", "--format=", "HEAD").splitlines()
        self.assertTrue({NOTE, PLACE} <= set(changed), changed)
        self.assertEqual(self.git(self.vault, "status", "--porcelain"), "")

    def test_stop_and_clear_take_it_away(self):
        before = self.holds()
        self.placed()
        self.ok("restore", NOTE)
        self.assertEqual(self.holds(), before)
        self.assertFalse((self.vault / PLACE).parent.exists())
        self.placed()
        self.ok("picture", NOTE, "--clear")
        self.assertFalse((self.vault / PLACE).exists())

    def test_a_second_drawing_takes_the_place_of_the_first(self):
        self.placed()
        self.ok("picture", NOTE, "--file", self.drawn(name="CS-Harness-loop.svg"))
        self.assertFalse((self.vault / PLACE).exists())
        self.assertIn("does not show", " ".join(self.ok("review", NOTE)["problems"]))
        self.refused(*self.approve(), why="does not show")

    def test_a_picture_that_cannot_be_used_is_refused(self):
        self.ok("snapshot", NOTE)
        for content, name, why in ((SVG, "Taken.svg", "named Taken.svg already"), (SVG, "taken.svg", "already"),
                                   (SVG, "a.png", "SVG"), ("<html/>", "a.svg", "SVG"), ("no xml", "a.svg", "SVG"),
                                   (SVG.replace("<rect", "<script/><rect"), "a.svg", "script"),
                                   (SVG.replace("<rect", '<image href="https://x.test/a.png"/><rect'), "a.svg", "outside"),
                                   (SVG.replace("<rect", "<style>@import url(https://x.test/f.css)</style><rect"), "a.svg", "outside")):
            with self.subTest(name=name, why=why):
                self.refused("picture", NOTE, "--file", self.drawn(content, name), why=why)
        self.put("raw/Mine.svg", SVG)
        self.refused("picture", NOTE, "--file", str(self.vault / "raw/Mine.svg"), why="outside the vault")

    def test_a_picture_changed_by_the_user_is_not_dropped_silently(self):
        self.placed()
        land = self.approve()
        self.put(PLACE, SVG.replace("#fff", "#eee"))
        self.refused(*land, why="not what was approved")
        self.refused("restore", NOTE, why=PLACE)
        self.refused("picture", NOTE, "--file", self.drawn(name="b.svg"), why=PLACE)
        self.ok("restore", NOTE, "--force")
        self.assertFalse((self.vault / PLACE).exists())


    def test_a_new_notes_picture_is_placed_the_same_way(self):
        made = subprocess.run([sys.executable, "-B", str(ROOT / "tools/diagram/picture.py"), "--vault", str(self.vault),
                               "--note", NOTE, "--file", self.drawn()], stdout=subprocess.PIPE, check=True).stdout
        self.assertEqual(json.loads(made), {"picture": PLACE, "embed": "![[CS-Harness-map.svg]]"})
        self.assertEqual(self.read(PLACE), SVG)

if __name__ == "__main__":
    unittest.main()
