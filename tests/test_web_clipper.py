"""What zkfy relies on in web-clipper, tried on the real one: WEB_CLIPPER_CHECKOUT=<a web-clipper checkout>, else the
installed command. Without either, or with one older than zkfy accepts, these tests are skipped. No network, no browser.
"""
import base64
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import needs  # noqa: E402

CHECKOUT = os.environ.get("WEB_CLIPPER_CHECKOUT")
COMMAND = f"{CHECKOUT}/bin/web-clipper" if CHECKOUT else shutil.which("web-clipper")
MISSING = None if CHECKOUT else needs.refusal("web-clipper")
PIXEL = base64.b64encode(base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")).decode()


def options_named():
    """{option: the files that give it to web-clipper}, from the command lines in the skills, agents and tools."""
    found = {}
    for path in sorted(path for folder in ("skills", "sources", "tools") for path in (ROOT / folder).rglob("*.md")):
        for line in re.findall(r"web-clipper (?:\"|<|--)[^`\n]*", path.read_text(encoding="utf-8")):
            for option in re.findall(r"--[a-z-]+", line):
                found.setdefault(option, set()).add(str(path.relative_to(ROOT)))
    return found


@unittest.skipIf(MISSING, MISSING)
class WebClipperTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.vault = self.home / "vault"
        for name in (".obsidian", "raw/assets", "notes"):
            (self.vault / name).mkdir(parents=True)
        (self.vault / ".obsidian/app.json").write_text('{"attachmentFolderPath": "raw/assets"}')

    def clip(self, name, body):
        (self.vault / "raw" / name).write_text(f'---\nsource: "https://site.test/{name}"\ntitle: "{name[:-3]}"\n---\n\n{body}\n')
        return f"raw/{name}"

    def run_clipper(self, *args, code=0):
        p = subprocess.run([sys.executable, COMMAND, *args, "--vault", str(self.vault), "--json"], cwd=self.vault,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env={**os.environ, "HOME": str(self.home)})
        self.assertEqual(p.returncode, code, p.stderr)
        return json.loads(p.stdout) if p.stdout else None

    def test_every_option_the_skills_use_exists(self):
        options = options_named()
        self.assertLessEqual({"--out", "--vault", "--json", "--localize", "--widgets", "--adopt", "--to", "--release",
                              "--unadopt", "--dry-run"}, set(options), "the search still finds the command lines")
        text = subprocess.run([sys.executable, COMMAND, "--help"], stdout=subprocess.PIPE, text=True, check=True).stdout
        self.assertEqual({o: where for o, where in options.items() if not re.search(rf"{o}(?![a-z-])", text)}, {})
        for option in ("--html", "--force", "--keep-html"):  # named in prose, without the command before them
            self.assertRegex(text, rf"{option}(?![a-z-])")

    def test_a_clip_is_localized_adopted_undone_and_released(self):
        note = self.clip("Page.md", f"![Dot](data:image/png;base64,{PIXEL})")
        captured = self.run_clipper("--localize", note)
        self.assertEqual((captured["note"], captured["warnings"]), (str(self.vault / note), []))
        self.assertTrue((Path(captured["assets_dir"]) / "assets.json").is_file())

        self.run_clipper("--adopt", note, "--to", "notes/A.md", "--dry-run")
        self.assertEqual(list((self.vault / "notes").iterdir()), [])
        adopted = self.run_clipper("--adopt", note, "--to", "notes/A.md")
        copies = Path(adopted["assets_dir"])
        self.assertEqual((adopted["note"], copies.name), (str(self.vault / "notes/A.md"), "A"))
        self.assertEqual([p.name[:5] for p in copies.glob("*.png")], ["A-01-"])
        self.run_clipper("--adopt", note, "--to", "notes/A.md", code=3)

        self.run_clipper("--unadopt", note)
        self.assertEqual((list((self.vault / "notes").iterdir()), copies.exists(), (self.vault / note).exists()),
                         ([], False, True))
        self.run_clipper("--adopt", note, "--to", "notes/A.md")
        self.run_clipper("--release", note)
        self.assertEqual(((self.vault / "notes/A.md").exists(), (self.vault / note).exists()), (True, False))

    def test_an_adoption_can_be_undone_after_its_note_is_gone(self):
        note = self.clip("Plain.md", "Only words.")
        self.run_clipper("--adopt", note, "--to", "notes/A.md")
        (self.vault / "notes/A.md").unlink()
        self.run_clipper("--adopt", note, "--to", "notes/B.md", code=3)
        self.run_clipper("--unadopt", note)
        self.run_clipper("--adopt", note, "--to", "notes/B.md")

    def test_a_changed_image_stops_an_adoption(self):
        note = self.clip("Page.md", f"![Dot](data:image/png;base64,{PIXEL})")
        (image,) = Path(self.run_clipper("--localize", note)["assets_dir"]).glob("*.png")
        image.write_bytes(b"another picture")
        self.run_clipper("--adopt", note, "--to", "notes/A.md", code=4)
        self.assertEqual(list((self.vault / "notes").iterdir()), [])

    def test_a_clip_without_images_has_no_image_folder(self):
        note = self.clip("Plain.md", "Only words.")
        self.assertIsNone(self.run_clipper("--adopt", note, "--to", "notes/A.md", "--dry-run")["assets_dir"])

    def test_the_count_of_scripted_blocks(self):
        shown = self.run_clipper("--widgets", self.clip("Plain.md", "Only words."), "--dry-run")
        self.assertEqual((shown["widgets"]["found"], shown["widgets"]["rendered"], shown["blocks"]), (0, 0, []))

    def test_the_stops_a_run_acts_on(self):
        self.run_clipper("--localize", "raw/None.md", code=1)
        note = self.clip("Remote.md", "![Dot](http://127.0.0.1:9/a.png)")
        left = self.run_clipper("--localize", note, code=5)
        self.assertIn("http://127.0.0.1:9/a.png", left["warnings"][0])
        page, converter = self.vault / "empty.html", self.vault / "cli.cjs"  # stops before it runs the converter
        page.touch()
        converter.touch()
        self.run_clipper("https://site.test/", "--html", str(page), "--cli", str(converter), "--out", "raw", code=2)


if __name__ == "__main__":
    unittest.main()
