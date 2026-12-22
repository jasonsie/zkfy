"""note_update.py through its command line only, the way the note-update skill runs it, against a
temporary vault (spaces and CJK in its path) with the real ratchet hook, a bare origin and a fake `gh`.
Run: python3 -B -m unittest discover -s tests -p 'test_note_update.py' -v"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import agent_flow  # noqa: E402

SCRIPT = Path(__file__).parents[1] / "scripts" / "note_update.py"
NOTE = "555.tools/Tools-Agent-Trust-Pyramid.md"
MAP = "000.Index/CS Map.md"
SCOPE = {"version": 1, "domains": {"cs": "111.cs", "tools": "555.tools"}, "maps": ["000.Index"]}


def page(mode=None, body="Body.", aliases="[]"):
    mode_line = f"Mode: {mode}\n" if mode else ""
    return (f"---\nDate: 2026-11-01\nType: literature\n{mode_line}Categories: [Tools]\nAliases: {aliases}\n---\n"
            f"### Abstract\n{body}\n### Links\n")


LONG_ATOM = ("---\nDate: 2026-11-01\nType: literature\nMode: atom\nCategories: [CS]\nAliases: []\n---\n"
             "### Definition\n" + "word " * 505 + "\n```python\n" + "code " * 50 + "\n```\n"
             "### Mental Model\n" + "diagram " * 100 + "\n### Links\n- [[CS-Harness]]\n")
THEMES = ("---\nDate: 2026-11-01\nType: literature\nMode: thesis\nCategories: [Tools]\nAliases: []\n"
          "Src: 'https://example.com/talk'\n---\n### 執行摘要\nSummary, see [[#Short Theme]].\n### Mental Model\nModel.\n"
          "### Short Theme\n" + "word " * 150 + "\n### Right Theme\n" + "字" * 300 + "\n### Links\n")

THEMES_NOTE = "555.tools/Tools-Thesis-Themes.md"
TOOLS_MAP = "000.Index/Tools-Map.md"
MANY = "111.cs/CS-Many-Links.md"
MANY_LINKS = ("---\nDate: 2026-11-01\nType: literature\nCategories: [CS]\nAliases: []\n---\n### Abstract\n"
              + "".join(f"- [[Tools-Thesis-Themes#Short Theme]] point {i}\n" for i in range(30))
              + "- [[Tools-Thesis-Themes#Short Theme|the short one]] and [[CS-Harness]]\n"
              + "- [short](555.tools/Tools-Thesis-Themes.md#Short%20Theme)\n### Links\n")


FILES = {
    "docs/knowledge/scope.json": json.dumps(SCOPE),
    NOTE: page("thesis", "信任金字塔 trust pyramid.", aliases="[Agent Trust Pyramid, 代理信任金字塔]"),
    "111.cs/CS-Harness.md": page("atom", aliases="[Harness]"),
    "555.tools/Tools-Harness-Setup.md": page(aliases="[harness]"),
    "111.cs/CS-Old-Note.md": page(),
    "111.cs/Shared-Name.md": page(),
    "555.tools/Shared-Name.md": page(),
    "555.tools/Tools-Clip-Page.md": page("clip", "Verbatim."),
    MAP: "---\nType: structure\n---\n[[Tools-Agent-Trust-Pyramid]]\n",
    "111.cs/筆記.md": page("atom"),
    "111.cs/CS-Long-Atom.md": LONG_ATOM,
    THEMES_NOTE: THEMES,
    MANY: MANY_LINKS,
    TOOLS_MAP: "---\nType: structure\n---\n- [[Tools-Thesis-Themes#Short Theme]] themes\n",
    "111.cs/CS-Defective.md": "---\nType: literature\nCategories: [CS]\n---\n### Abstract\nNo date, no links.\n",
    "111.cs/Badname.md": page(),
    "555.tools/Tools-Also-Defective.md": "---\nDate: 2026-11-01\nType: literature\n---\n### Abstract\nA.\n### Links\n",
    "111.cs/CS-Links-In.md": page(body="See [[Tools-Agent-Trust-Pyramid#Abstract]] and [[Tools-Agent-Trust-Pyramid]]."),
    "raw/Source.md": "a source\n",
    "docs/workflows/vault-authoring.md": "rules\n",
    "template/Template-Note.md": page(),
    "notes/Loose-Note.md": page(),
    ".obsidian/workspace.json": "{}\n",
    ".claude/index.md": "catalog\n",
}

class NoteUpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="note update 空間 ")
        base = Path(self.tmp.name).resolve()
        self.base = base
        self.vault, self.origin = base / "CS 筆記 vault", base / "origin.git"
        self.env = agent_flow.install(base)
        self.git(base, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self.git(base, "init", "-q", "-b", "main", str(self.vault))
        for name, text in FILES.items():
            self.put(self.vault, name, text)
        self.git(self.vault, "config", "user.email", "test@example.invalid")
        self.git(self.vault, "config", "user.name", "Note Update Test")
        knowledge = SCRIPT.with_name("knowledge.py")
        self.hook_command = [sys.executable, "-B", str(knowledge), "--vault", str(self.vault)]
        subprocess.run([*self.hook_command, "build"], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.git(self.vault, "add", ".")
        self.git(self.vault, "commit", "-qm", "fixture")  # before the hook: the fixture's own defects are its baseline
        hook = self.vault / ".git/hooks/pre-commit"
        hook.write_text(f'#!/bin/sh\nexec "{sys.executable}" -B "{knowledge}" --vault "$(git rev-parse --show-toplevel)" '
                        f'hook --mode ratchet\n')
        hook.chmod(0o755)
        self.git(self.vault, "remote", "add", "origin", str(self.origin))
        self.git(self.vault, "push", "-q", "-u", "origin", "main")
        self.git(self.vault, "remote", "set-head", "origin", "main")

    def tearDown(self):
        self.assertEqual(agent_flow.calls(self.base, "gh"), [], "GitHub is agent-flow's to call")
        self.tmp.cleanup()

    # --- helpers ---

    def put(self, root, name, text):
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def git(self, cwd, *args):
        p = subprocess.run(["git", "-C", str(cwd), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, env=getattr(self, "env", None))
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def run_script(self, *args, vault=None):
        p = subprocess.run([sys.executable, "-B", str(SCRIPT), "--vault", str(vault or self.vault), *args],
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

    def fingerprint(self):
        """What the primary checkout holds: HEAD, porcelain status, the note's bytes and inode."""
        stat = (self.vault / NOTE).stat()
        return (self.git(self.vault, "rev-parse", "HEAD"), self.git(self.vault, "status", "--porcelain"),
                (self.vault / NOTE).read_bytes(), stat.st_ino)

    def refs(self):
        return self.git(self.vault, "for-each-ref", "refs/note-update")

    def message(self, subject="docs(tools): update the note"):
        path = self.base / f"message-{len(list(self.base.glob('message-*')))}.txt"
        path.write_text(f"{subject}\n\nWhy: test.\nScope: a note\nVerified: by hand\n", encoding="utf-8")
        return str(path)

    def read(self, name):
        return (self.vault / name).read_text(encoding="utf-8")

    def agent_finishes(self, note=NOTE):
        """What the agent does with each `<r:` instruction: carry it out, then delete the line."""
        text = self.read(note)
        self.put(self.vault, note, "".join(l for l in text.splitlines(keepends=True) if not l.lstrip().startswith("<r:"))
                 .replace("Base.", "Base, as instructed."))

    def with_markers(self):
        self.put(self.vault, NOTE, page("thesis", "<r: say more about trust\nBase.",
                                        aliases="[Agent Trust Pyramid, 代理信任金字塔]"))

    def new_commits(self, before):
        return self.git(self.vault, "rev-list", "--count", f"{before}..HEAD")

    def second_clone_commits(self, name, text):
        """Another checkout pushes one commit to origin's main, which moves it under the primary checkout."""
        clone = self.base / "clone"
        self.git(self.base, "clone", "-q", str(self.origin), str(clone))
        self.git(clone, "config", "user.email", "other@example.invalid")
        self.git(clone, "config", "user.name", "Other")
        self.put(clone, name, text)
        self.git(clone, "add", name)
        self.git(clone, "commit", "-qm", "other: change elsewhere")
        self.git(clone, "push", "-q", "origin", "HEAD:main")

    def side_branch(self, name="docs/update-trust"):
        self.git(self.vault, "switch", "-q", "-c", name)
        return name

    # --- resolve ---

    def resolved(self, value):
        result = self.ok("resolve", value)
        return result["note"], result["profile"], result["matched_by"]

    def test_resolve_takes_an_exact_path_and_names_the_profile(self):
        self.assertEqual(self.resolved(NOTE), (NOTE, "thesis", "path"))
        self.assertEqual(self.resolved(str(self.vault / NOTE)), (NOTE, "thesis", "path"))
        self.assertEqual(self.resolved("555.tools/Tools-Agent-Trust-Pyramid"), (NOTE, "thesis", "path"))
        self.assertEqual(self.resolved("111.cs/CS-Harness.md")[1], "atom")
        self.assertEqual(self.resolved("111.cs/CS-Old-Note.md")[1], "legacy")
        self.assertEqual(self.resolved("555.tools/Tools-Clip-Page.md")[1], "clip")
        self.assertEqual(self.resolved(MAP)[1], "map")
        self.assertEqual(self.resolved("111.cs/筆記.md")[0], "111.cs/筆記.md")

    def test_resolve_takes_a_basename_then_an_alias(self):
        self.assertEqual(self.resolved("Tools-Agent-Trust-Pyramid"), (NOTE, "thesis", "basename"))
        self.assertEqual(self.resolved("tools agent trust pyramid.md"), (NOTE, "thesis", "basename"))
        self.assertEqual(self.resolved("CS Map"), (MAP, "map", "basename"))
        self.assertEqual(self.resolved("agent trust pyramid"), (NOTE, "thesis", "alias"))
        self.assertEqual(self.resolved("代理信任金字塔"), (NOTE, "thesis", "alias"))
        self.assertEqual(self.resolved("筆記"), ("111.cs/筆記.md", "atom", "basename"))

    def test_resolve_lists_the_candidates_when_several_match(self):
        for value, how, paths in (("Shared-Name", "basename", ["111.cs/Shared-Name.md", "555.tools/Shared-Name.md"]),
                                  ("Harness", "alias", ["111.cs/CS-Harness.md", "555.tools/Tools-Harness-Setup.md"])):
            with self.subTest(value=value):
                code, result, err = self.run_script("resolve", value)
                self.assertEqual(code, 3, result)
                self.assertNotIn("note", result)
                self.assertEqual([c["note"] for c in result["candidates"]], paths)
                self.assertEqual({c["matched_by"] for c in result["candidates"]}, {how})
                self.assertIn("pick one", err)

    def test_resolve_stops_on_no_match_with_suggestions(self):
        result = self.refused("resolve", "trust pyramid", why="no eligible note matches")
        self.assertNotIn("note", result)
        self.assertIn(NOTE, [s["note"] for s in result["suggestions"]])
        self.refused("resolve", "555.tools/Tools-Missing.md", why="no eligible note matches")

    def test_resolve_refuses_each_target_it_must_never_touch(self):
        for target, why in (("raw/Source.md", "raw/"), ("docs/workflows/vault-authoring.md", "docs/"),
                            (".obsidian/workspace.json", "Obsidian"), (".claude/index.md", "generated catalog"),
                            ("template/Template-Note.md", "scope policy"), ("notes/Loose-Note.md", "scope policy"),
                            (str(self.vault / ".claude/worktrees/docs-x" / NOTE), "agents' worktree folder"),
                            ("../outside.md", "traversal"), ("/elsewhere/Note.md", "outside the vault")):
            with self.subTest(target=target):
                result = self.refused("resolve", target, why=why)
                self.assertNotIn("note", result)

    def test_a_linked_worktree_is_not_a_vault(self):
        tree = self.base / "linked"
        self.git(self.vault, "worktree", "add", "-q", "--detach", str(tree), "HEAD")
        code, result, _ = self.run_script("resolve", NOTE, vault=tree)
        self.assertEqual(code, 1)
        self.assertIn("not the primary checkout", result["error"])

    # --- state ---

    def test_state_finds_case_b_from_the_note_alone(self):
        self.put(self.vault, ".obsidian/workspace.json", '{"open": 1}\n')
        self.put(self.vault, "111.cs/CS-Harness.md", page("atom", "Someone else's edit."))
        self.assertEqual(self.ok("state", NOTE)["case"], "C")
        self.put(self.vault, NOTE, page("thesis", "My edit."))
        state = self.ok("state", NOTE)
        self.assertEqual((state["case"], state["dirty"], state["status"]), ("B", True, " M"))
        self.assertEqual(self.ok("state", NOTE, "--instruction-given")["case"], "A")

    def test_state_gives_case_a_for_an_instruction_clean_or_dirty(self):
        clean = self.ok("state", NOTE, "--instruction-given")
        self.assertEqual((clean["case"], clean["dirty"], clean["next_step"]), ("A", False, "snapshot"))
        self.put(self.vault, NOTE, page("thesis", "My edit first."))
        dirty = self.ok("state", NOTE, "--instruction-given")
        self.assertEqual((dirty["case"], dirty["dirty"], dirty["next_step"]), ("A", True, "snapshot"))

    def test_state_refuses_an_untracked_note(self):
        self.put(self.vault, "555.tools/Tools-New.md", page())
        self.refused("state", "555.tools/Tools-New.md", why="not tracked")

    def test_state_gives_case_a_for_markers_and_walks_the_next_steps(self):
        self.with_markers()
        state = self.ok("state", NOTE)
        self.assertEqual((state["case"], state["markers"], state["next_step"], state["snapshot"]),
                         ("A", 1, "snapshot", None))
        self.assertNotIn("ahead", state)
        self.ok("snapshot", NOTE)
        state = self.ok("state", NOTE)
        self.assertEqual(state["next_step"], "edit")
        self.assertEqual(state["snapshot"]["files"], [NOTE])
        self.assertEqual((state["snapshot"]["agent_edited"], state["snapshot"]["changed_since_agent"]), (False, False))
        self.agent_finishes()
        self.assertEqual(self.ok("state", NOTE)["next_step"], "review")  # no marker left: nothing more to carry out
        self.assertEqual(self.ok("state", NOTE, "--instruction-given")["next_step"], "edit")  # agent has not edited yet
        self.ok("edit-check", NOTE)
        state = self.ok("state", NOTE, "--instruction-given")
        self.assertEqual((state["case"], state["markers"], state["next_step"]), ("A", 0, "review"))
        self.assertTrue(state["snapshot"]["agent_edited"])
        self.put(self.vault, NOTE, self.read(NOTE) + "late\n")
        self.assertTrue(self.ok("state", NOTE)["snapshot"]["changed_since_agent"])

    def test_plan_says_what_would_stop_the_landing(self):
        self.assertEqual(self.ok("plan", NOTE)["landing"], {"base": "main", "problems": []})
        self.put(self.vault, "111.cs/CS-Harness.md", page("atom", "Committed here.", aliases="[Harness]"))
        self.git(self.vault, "commit", "-qn", "-am", "docs(cs): never pushed")
        self.side_branch()
        off_base, foreign = self.ok("plan", NOTE)["landing"]["problems"]
        self.assertIn("docs/update-trust, not main", off_base)
        self.assertIn("1 commit(s) origin lacks", foreign)

    def test_state_lists_only_this_notes_defects_in_case_c(self):
        result = self.ok("state", "111.cs/CS-Defective.md")
        self.assertEqual((result["case"], result["next_step"]), ("C", "fixes"))
        self.assertEqual({(d["rule"], d["detail"]) for d in result["defects"]},
                         {("field", "Date"), ("heading", "Links")})
        self.assertTrue(all(d["fix"] and d["pickable"] for d in result["defects"]))
        self.assertNotIn("defects", self.ok("state", "111.cs/CS-Defective.md", "--instruction-given"))

    def test_state_lists_a_rename_defect_without_offering_it(self):
        (defect,) = self.ok("state", "111.cs/Badname.md")["defects"]
        self.assertEqual((defect["rule"], defect["pickable"]), ("filename", False))
        self.assertIn("vault-reorg", defect["why"])

    def test_state_says_a_note_without_defects_needs_an_instruction(self):
        result = self.ok("state", "111.cs/CS-Old-Note.md")
        self.assertEqual((result["case"], result["defects"], result["next_step"]), ("C", [], "stop"))
        self.assertIn("no structural defects", result["reason"])

    # --- plan ---

    def test_plan_counts_an_atom_body_without_code_or_mental_model(self):
        budget = self.ok("plan", "111.cs/CS-Long-Atom.md")["budget"]
        self.assertEqual((budget["rule"], budget["count"], budget["limit"]), ("atom", 505, 500))
        self.assertEqual(len(budget["warnings"]), 1)

    def test_plan_counts_atom_and_thesis_with_abstract_and_map_headings(self):
        atom_map = "111.cs/CS-Atom-Map.md"
        thesis_map = "555.tools/Tools-Thesis-Abstract-Map.md"
        self.put(self.vault, atom_map,
                 "---\nDate: 2026-11-01\nType: literature\nMode: atom\nCategories: [CS]\nAliases: []\n---\n"
                 "### Definition\nShort definition.\n### Map\n" + "diagram " * 600 + "\n### Links\n")
        self.put(self.vault, thesis_map,
                 "---\nDate: 2026-11-01\nType: literature\nMode: thesis\nCategories: [Tools]\nAliases: []\n---\n"
                 "### Abstract\nSummary.\n### Map\n" + "diagram " * 50 + "\n### Core Claim\n" + "word " * 250 + "\n### Links\n")
        atom_budget = self.ok("plan", atom_map)["budget"]
        self.assertEqual((atom_budget["rule"], atom_budget["count"], atom_budget["warnings"]), ("atom", 2, []))
        thesis_budget = self.ok("plan", thesis_map)["budget"]
        self.assertEqual(thesis_budget["rule"], "thesis")
        self.assertEqual(thesis_budget["themes"], [{"heading": "Core Claim", "count": 250}])
        self.assertEqual(thesis_budget["warnings"], [])

    def test_plan_counts_each_thesis_theme(self):
        budget = self.ok("plan", "555.tools/Tools-Thesis-Themes.md")["budget"]
        self.assertEqual(budget["themes"], [{"heading": "Short Theme", "count": 150},
                                            {"heading": "Right Theme", "count": 300}])
        self.assertEqual(len(budget["warnings"]), 1)
        self.assertIn("Short Theme", budget["warnings"][0])
        self.assertEqual(self.ok("plan", MAP)["budget"], {"rule": None, "warnings": []})

    def test_plan_counts_a_note_with_no_mode_as_atom_like_vault_lint(self):
        budget = self.ok("plan", "111.cs/CS-Old-Note.md")["budget"]
        self.assertEqual((budget["rule"], budget["count"], budget["warnings"]), ("atom", 1, []))

    def test_plan_lists_the_inbound_links_and_the_headings_they_target(self):
        plan = self.ok("plan", NOTE)
        self.assertEqual((plan["note"], plan["profile"]), (NOTE, "thesis"))
        self.assertEqual([(i["from"], i["line"], i["heading"], i["map"], i["broken"]) for i in plan["inbound"]], [
            (MAP, 4, None, True, False),
            ("111.cs/CS-Links-In.md", 8, "Abstract", False, False),
            ("111.cs/CS-Links-In.md", 8, None, False, False)])
        self.assertEqual(plan["inbound"][0]["text"], "[[Tools-Agent-Trust-Pyramid]]")
        self.assertEqual(plan["broken_by_edit"], [])

    def test_plan_names_the_links_the_users_own_edit_breaks(self):
        self.put(self.vault, NOTE, page("thesis", "Mine.").replace("### Abstract", "### Overview"))
        self.assertEqual(self.ok("plan", NOTE)["broken_by_edit"],
                         [{"from": "111.cs/CS-Links-In.md", "link": "Tools-Agent-Trust-Pyramid#Abstract"}])


    # --- edited: the notes a refresh can start from ---

    def test_edited_lists_nothing_when_no_note_is_edited(self):
        self.put(self.vault, ".obsidian/workspace.json", '{"open": 1}\n')
        self.assertEqual(self.ok("edited"), {"edited": []})

    def test_edited_names_the_sections_the_hand_edit_changed(self):
        self.put(self.vault, THEMES_NOTE, THEMES.replace("Model.", "A better model."))
        self.assertEqual(self.ok("edited")["edited"], [
            {"note": THEMES_NOTE, "profile": "thesis", "status": " M", "markers": 0,
             "sections": [{"heading": "Mental Model", "status": "changed"}], "broken_by_edit": []}])

    def test_edited_ranks_a_note_with_markers_before_an_earlier_one_without(self):
        self.put(self.vault, "111.cs/CS-Harness.md", page("atom", "A plain hand edit.", aliases="[Harness]"))
        self.put(self.vault, THEMES_NOTE, THEMES.replace("Model.", "<r: sharpen this\nModel."))
        found = self.ok("edited")["edited"]
        self.assertEqual([(e["note"], e["markers"]) for e in found], [(THEMES_NOTE, 1), ("111.cs/CS-Harness.md", 0)])

    def test_edited_takes_only_eligible_notes_modified_in_place(self):
        for name in (MAP, "raw/Source.md", "notes/Loose-Note.md", "template/Template-Note.md",
                     "docs/workflows/vault-authoring.md", ".claude/index.md", "111.cs/CS-New.md",
                     "555.tools/Tools-Staged-New.md"):
            self.put(self.vault, name, page(body="Edited."))
        self.git(self.vault, "add", "--", "555.tools/Tools-Staged-New.md")
        (self.vault / "111.cs/CS-Old-Note.md").unlink()
        self.git(self.vault, "mv", "111.cs/Badname.md", "111.cs/CS-Renamed.md")
        self.put(self.vault, "111.cs/CS-Harness.md", page("atom", "Staged edit.", aliases="[Harness]"))
        self.git(self.vault, "add", "--", "111.cs/CS-Harness.md")
        self.put(self.vault, NOTE, page("thesis", "Staged.", aliases="[Agent Trust Pyramid, 代理信任金字塔]"))
        self.git(self.vault, "add", "--", NOTE)
        self.put(self.vault, NOTE, page("thesis", "Staged, then typed on.", aliases="[Agent Trust Pyramid, 代理信任金字塔]"))
        self.assertEqual([(e["note"], e["status"], e["profile"]) for e in self.ok("edited")["edited"]],
                         [("111.cs/CS-Harness.md", "M ", "atom"), (NOTE, "MM", "thesis")])

    def test_edited_names_a_renamed_heading_and_the_links_it_breaks(self):
        self.put(self.vault, NOTE, FILES[NOTE].replace("### Abstract", "### Overview"))
        (entry,) = self.ok("edited")["edited"]
        self.assertEqual(entry["sections"], [{"heading": "Abstract", "status": "removed"},
                                             {"heading": "Overview", "status": "added"}])
        self.assertEqual(entry["broken_by_edit"],
                         [{"from": "111.cs/CS-Links-In.md", "link": "Tools-Agent-Trust-Pyramid#Abstract"}])

    # --- snapshot, track, restore ---

    def test_snapshot_refuses_a_second_time_and_keeps_the_first(self):
        result = self.ok("snapshot", NOTE)
        self.assertEqual((result["note"], result["markers"]), (NOTE, 0))
        self.assertRegex(result["ref"], r"^refs/note-update/[0-9a-f]{16}$")
        self.assertEqual(self.refs().count("refs/note-update/"), 1)
        self.refused("snapshot", NOTE, why="under way already")
        self.assertEqual(self.refs().count("refs/note-update/"), 1)

    def test_restore_puts_back_the_note_and_a_repointed_file_byte_for_byte(self):
        original = (THEMES.rstrip("\n") + "\n字 no newline at the end").encode("utf-8")
        many = (MANY_LINKS.rstrip("\n") + "\n字 also no newline").encode("utf-8")
        (self.vault / THEMES_NOTE).write_bytes(original)  # a hand edit the run found, kept as it was
        (self.vault / MANY).write_bytes(many)
        self.ok("snapshot", THEMES_NOTE)
        self.put(self.vault, THEMES_NOTE, (self.vault / THEMES_NOTE).read_text(encoding="utf-8")
                 .replace("### Short Theme", "### Brief Theme"))
        result = self.ok("repoint", THEMES_NOTE, "--rename", "Short Theme", "Brief Theme")
        self.assertIn(MANY, result["files"])
        self.assertNotEqual((self.vault / MANY).read_bytes(), many)
        restored = self.ok("restore", THEMES_NOTE)
        self.assertIn(THEMES_NOTE, restored["restored"])
        self.assertIn(MANY, restored["restored"])
        self.assertEqual((self.vault / THEMES_NOTE).read_bytes(), original)
        self.assertEqual((self.vault / MANY).read_bytes(), many)
        self.assertEqual(self.refs(), "")
        self.refused("restore", THEMES_NOTE, why="no run is under way")

    def test_restore_refuses_after_a_later_edit_and_force_restores(self):
        before = (self.vault / NOTE).read_bytes()
        self.ok("snapshot", NOTE)
        self.put(self.vault, NOTE, page("thesis", "The agent's edit.", aliases="[Agent Trust Pyramid, 代理信任金字塔]"))
        self.ok("edit-check", NOTE)
        later = page("thesis", "The agent's edit. Then the user typed.", aliases="[Agent Trust Pyramid, 代理信任金字塔]")
        self.put(self.vault, NOTE, later)
        result = self.refused("restore", NOTE, why="changed after the agent's last edit")
        self.assertIn("+The agent's edit. Then the user typed.", result["difference"])
        self.assertEqual(self.read(NOTE), later)
        self.assertNotEqual(self.refs(), "")
        self.ok("restore", NOTE, "--force")
        self.assertEqual((self.vault / NOTE).read_bytes(), before)
        self.assertEqual(self.refs(), "")

    def test_track_keeps_another_file_and_restore_puts_it_back(self):
        self.ok("snapshot", NOTE)
        harness = "111.cs/CS-Harness.md"
        self.assertEqual(self.ok("track", NOTE, harness)["tracked"], [harness])
        self.assertEqual(self.ok("track", NOTE, harness)["tracked"], [])
        self.put(self.vault, harness, page("atom", "Changed in the run.", aliases="[Harness]"))
        self.assertEqual(self.ok("state", NOTE)["snapshot"]["files"], sorted([NOTE, harness]))
        self.ok("restore", NOTE)
        self.assertEqual(self.read(harness), FILES[harness])

    def test_repoint_and_map_line_refuse_without_a_snapshot(self):
        self.put(self.vault, THEMES_NOTE, THEMES.replace("### Short Theme", "### Brief Theme"))
        before = self.read(MANY)
        self.refused("repoint", THEMES_NOTE, "--rename", "Short Theme", "Brief Theme", why="no run is under way")
        self.refused("map-line", NOTE, "--map", MAP, "--line", "4", "--text", "[[Tools-Agent-Trust-Pyramid]] x",
                     why="no run is under way")
        self.refused("edit-check", NOTE, why="no run is under way")
        self.refused("commits", NOTE, why="no run is under way")
        self.refused("land", NOTE, "--message-file", self.message(), why="no run is under way")
        self.assertEqual(self.read(MANY), before)
        self.assertEqual(self.refs(), "")

    # --- edit-check ---

    def edited(self, note, old, new):
        if not self.refs():
            self.ok("snapshot", note)
        self.put(self.vault, note, self.read(note).replace(old, new, 1))
        return self.ok("edit-check", note)

    def test_edit_check_names_the_one_changed_section(self):
        check = self.edited("555.tools/Tools-Thesis-Themes.md", "Model.", "A better model.")
        self.assertEqual(check["frontmatter"], "same")
        self.assertEqual([(s["heading"], s["status"]) for s in check["sections"]],
                         [("執行摘要", "same"), ("Mental Model", "changed"), ("Short Theme", "same"),
                          ("Right Theme", "same"), ("Links", "same")])
        self.assertEqual(check["problems"], [])
        self.assertEqual(check["markers_left"], 0)
        self.assertEqual(check["profile"], {"before": "thesis", "after": "thesis"})

    def test_edit_check_flags_frontmatter_keys_and_provenance(self):
        check = self.edited("555.tools/Tools-Thesis-Themes.md", "Src: 'https://example.com/talk'\n",
                            "Src: 'https://example.com/other'\nSub-Categories: [x]\n")
        self.assertEqual(check["frontmatter"], "changed")
        self.assertEqual(check["keys"]["added"], ["Sub-Categories"])
        self.assertEqual(check["provenance_changed"], ["Src"])
        self.assertEqual(len(check["problems"]), 2)

    def test_edit_check_lets_a_conversion_set_mode_and_names_the_profile_change(self):
        check = self.edited("111.cs/CS-Old-Note.md", "Categories: [Tools]\n", "Mode: atom\nCategories: [Tools]\n")
        self.assertEqual(check["keys"]["added"], ["Mode"])
        self.assertEqual(check["problems"], ["profile changed from legacy to atom"])

    def test_edit_check_reads_against_the_snapshot_not_head(self):
        self.put(self.vault, NOTE, page("thesis", "Typed in Obsidian before the run.",
                                        aliases="[Agent Trust Pyramid, 代理信任金字塔]"))
        check = self.edited(NOTE, "### Links\n", "### Links\n- [[CS-Harness]]\n")
        self.assertEqual([(s["heading"], s["status"]) for s in check["sections"]],
                         [("Abstract", "same"), ("Links", "changed")])  # the hand edit is the base

    def test_edit_check_reports_a_leftover_marker(self):
        self.with_markers()
        self.ok("snapshot", NOTE)
        check = self.ok("edit-check", NOTE)
        self.assertEqual(check["markers_left"], 1)
        self.assertEqual(len(check["problems"]), 1)
        self.assertIn("<r:", check["problems"][0])
        self.agent_finishes()
        check = self.ok("edit-check", NOTE)
        self.assertEqual((check["markers_left"], check["problems"]), (0, []))
        self.assertEqual([s["status"] for s in check["sections"] if s["status"] != "same"], ["changed"])

    def test_edit_check_accepts_only_the_keys_the_picked_fixes_add(self):
        note = "111.cs/CS-Defective.md"
        self.ok("snapshot", note)
        self.put(self.vault, note, self.read(note).replace("Type: literature\n", "Date: 2026-11-18\nType: literature\n"))
        self.assertEqual(self.ok("edit-check", note)["problems"], ["frontmatter keys added: Date"])
        self.assertEqual(self.ok("edit-check", note, "--adds", "Date")["problems"], [])
        self.put(self.vault, note, self.read(note).replace("Categories: [CS]\n", "Categories: [CS]\nSub-Categories: [x]\n"))
        self.assertEqual(self.ok("edit-check", note, "--adds", "Date")["problems"],
                         ["frontmatter keys added: Sub-Categories"])

    def test_edit_check_flags_a_clip_body_change_but_not_its_links(self):
        clip = "555.tools/Tools-Clip-Page.md"
        self.assertEqual(self.edited(clip, "### Links\n", "### Links\n- [[CS-Harness]]\n")["problems"], [])
        check = self.edited(clip, "Verbatim.", "Summarised.")
        self.assertEqual(len(check["problems"]), 1)
        self.assertIn("ADR-0004", check["problems"][0])

    # --- links, repoint, map line, commit split ---

    def rename_theme(self, new="Brief Theme"):
        self.put(self.vault, THEMES_NOTE, THEMES.replace("### Short Theme", f"### {new}"))

    def staged_new_issues(self):
        self.git(self.vault, "add", "-A", "--", "111.cs", "555.tools", "000.Index")
        try:
            p = subprocess.run([*self.hook_command, "hook", "--mode", "report-only"], stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            return json.loads(p.stdout)["new_issues"]
        finally:
            self.git(self.vault, "reset", "-q")

    def test_links_reports_every_inbound_link_a_heading_rename_breaks(self):
        self.assertEqual(self.ok("links", THEMES_NOTE)["broken"], [])
        self.rename_theme()
        result = self.ok("links", THEMES_NOTE)
        self.assertEqual(len(result["broken"]), 34)
        self.assertEqual({(b["from"], b["heading"], b["kind"], b["new"]) for b in result["broken"]},
                         {(MANY, "Short Theme", "heading", True), (THEMES_NOTE, "Short Theme", "heading", True),
                          (TOOLS_MAP, "Short Theme", "heading", True)})
        self.assertEqual(sorted({b["line"] for b in result["broken"] if b["from"] == MANY}), list(range(8, 40)))
        self.assertIn("Brief Theme", result["headings"])
        self.assertNotEqual(self.staged_new_issues(), [])

    def test_repoint_rewrites_only_the_anchor_and_the_graph_validates(self):
        self.ok("snapshot", THEMES_NOTE)
        self.rename_theme()
        result = self.ok("repoint", THEMES_NOTE, "--rename", "Short Theme", "Brief Theme")
        self.assertEqual((len(result["repointed"]), result["files"], result["left"]),
                         (34, [TOOLS_MAP, MANY, THEMES_NOTE], []))
        self.assertIn("Summary, see [[#Brief Theme]].", self.read(THEMES_NOTE))
        text = self.read(MANY)
        self.assertEqual(text, MANY_LINKS.replace("#Short Theme", "#Brief Theme").replace("#Short%20Theme", "#Brief%20Theme"))
        self.assertIn("[[Tools-Thesis-Themes#Brief Theme|the short one]] and [[CS-Harness]]", text)
        self.assertEqual(self.ok("links", THEMES_NOTE)["broken"], [])
        self.assertEqual(self.staged_new_issues(), [])
        self.assertEqual(self.ok("state", THEMES_NOTE)["snapshot"]["files"], sorted([THEMES_NOTE, TOOLS_MAP, MANY]))

    def test_repoint_drops_the_anchor_of_a_removed_heading(self):
        self.ok("snapshot", THEMES_NOTE)
        self.put(self.vault, THEMES_NOTE, THEMES.replace("### Short Theme\n", "").replace("word " * 150, ""))
        result = self.ok("repoint", THEMES_NOTE, "--rename", "Short Theme", "")
        text = self.read(MANY)
        self.assertIn("- [[Tools-Thesis-Themes]] point 0\n", text)
        self.assertIn("[[Tools-Thesis-Themes|the short one]]", text)
        # the note's own [[#Short Theme]] cannot point at the note itself: it is left for a heading
        self.assertEqual([(x["from"], x["link"]) for x in result["left"]], [(THEMES_NOTE, "#Short Theme")])

    def test_repoint_refuses_a_heading_the_note_does_not_have(self):
        self.ok("snapshot", THEMES_NOTE)
        self.rename_theme()
        self.refused("repoint", THEMES_NOTE, "--rename", "Short Theme", "No Such Heading", why="not a heading")
        self.assertEqual(self.read(MANY), MANY_LINKS)

    def test_map_line_changes_exactly_one_line_and_adds_no_link(self):
        self.ok("snapshot", NOTE)
        line = "- [[Tools-Agent-Trust-Pyramid]] — trust in agent output"
        result = self.ok("map-line", NOTE, "--map", MAP, "--line", "4", "--text", line)
        self.assertEqual((result["old"], result["new"]), ("[[Tools-Agent-Trust-Pyramid]]", line))
        self.assertEqual(self.git(self.vault, "diff", "--numstat", "--", MAP).split()[:2], ["1", "1"])
        self.assertIn(line + "\n", self.read(MAP))

    def test_map_line_refuses_a_new_link_a_lost_link_or_a_non_map(self):
        self.ok("snapshot", NOTE)
        for args, why in ((["--map", MAP, "--line", "4", "--text", "[[Tools-Agent-Trust-Pyramid]] [[CS-Harness]]"], "new link"),
                          (["--map", MAP, "--line", "4", "--text", "trust pyramid"], "must still link"),
                          (["--map", MAP, "--line", "2", "--text", "x"], "does not link"),
                          (["--map", "111.cs/CS-Links-In.md", "--line", "8", "--text", "x"], "not a map")):
            with self.subTest(why=why):
                self.refused("map-line", NOTE, *args, why=why)
        self.assertEqual(self.git(self.vault, "status", "--porcelain"), "")

    def test_commits_keeps_a_small_change_in_one_commit(self):
        self.ok("snapshot", THEMES_NOTE)
        self.rename_theme()
        self.ok("repoint", THEMES_NOTE, "--rename", "Short Theme", "Brief Theme")
        result = self.ok("commits", THEMES_NOTE)
        self.assertEqual((result["lines"]["note"], result["lines"]["links"], result["lines"]["map"], result["over_limit"]),
                         (4, 64, 2, False))
        self.assertEqual(result["lines"]["total"], 70)
        self.assertEqual(result["files"], {"links": [MANY], "map": [TOOLS_MAP], "backlinks": []})

    def add_backlink(self, note, path, line):
        self.ok("track", note, path)
        self.put(self.vault, path, self.read(path).replace("### Links\n", f"### Links\n{line}\n"))

    def test_commits_puts_a_new_link_to_the_note_in_its_own_backlinks_group(self):
        self.ok("snapshot", NOTE)
        self.add_backlink(NOTE, "111.cs/CS-Harness.md", "- [[Tools-Agent-Trust-Pyramid]] trust in what the harness runs")
        result = self.ok("commits", NOTE)
        self.assertEqual(result["files"], {"links": [], "map": [], "backlinks": ["111.cs/CS-Harness.md"]})
        self.assertEqual((result["lines"]["backlinks"], result["lines"]["links"], result["over_limit"]), (1, 0, False))

    def test_commits_groups_a_file_with_a_repoint_and_a_new_link_with_the_links(self):
        self.ok("snapshot", THEMES_NOTE)
        self.rename_theme()
        self.ok("repoint", THEMES_NOTE, "--rename", "Short Theme", "Brief Theme")
        self.add_backlink(THEMES_NOTE, MANY, "- [[Tools-Thesis-Themes]] the whole argument")
        result = self.ok("commits", THEMES_NOTE)
        self.assertEqual(result["files"], {"links": [MANY], "map": [TOOLS_MAP], "backlinks": []})  # one file, one commit
        self.assertEqual((result["lines"]["links"], result["lines"]["backlinks"]), (65, 0))

    def test_commits_groups_a_link_gained_where_another_was_lost_with_the_links(self):
        path = "111.cs/CS-Links-In.md"
        self.ok("snapshot", NOTE)
        self.ok("track", NOTE, path)
        self.put(self.vault, path, self.read(path).replace(" and [[Tools-Agent-Trust-Pyramid]].", "."))
        self.add_backlink(NOTE, path, "- [[Tools-Agent-Trust-Pyramid|the pyramid]] where trust is earned")
        result = self.ok("commits", NOTE)
        self.assertEqual(result["files"], {"links": [path], "map": [], "backlinks": []})  # a lost link: not a clean backlink

    def test_commits_flags_a_change_over_300_lines(self):
        body = "".join(f"字 line {i}\n" for i in range(260))
        self.ok("snapshot", THEMES_NOTE)
        self.put(self.vault, THEMES_NOTE, THEMES.replace("### Short Theme", "### Brief Theme")
                 .replace("### Links\n", body + "### Links\n"))
        self.ok("repoint", THEMES_NOTE, "--rename", "Short Theme", "Brief Theme")
        self.ok("map-line", THEMES_NOTE, "--map", TOOLS_MAP, "--line", "4",
                "--text", "- [[Tools-Thesis-Themes#Brief Theme]] themes, the brief one")
        result = self.ok("commits", THEMES_NOTE)
        self.assertTrue(result["over_limit"])
        self.assertGreater(result["lines"]["total"], 300)

    # --- land ---

    def prepared_run(self):
        """A note with an instruction, snapshotted, carried out by the agent and checked: ready to land."""
        self.with_markers()
        self.ok("snapshot", NOTE)
        self.agent_finishes()
        check = self.ok("edit-check", NOTE)
        self.assertEqual((check["markers_left"], check["problems"]), (0, []))

    def origin_main(self):
        return self.git(self.origin, "rev-parse", "main")

    def test_land_on_main_commits_the_note_alone_and_leaves_other_edits_dirty(self):
        self.put(self.vault, ".obsidian/workspace.json", '{"open": 1}\n')
        self.prepared_run()
        before = self.git(self.vault, "rev-parse", "HEAD")
        result = self.ok("land", NOTE, "--message-file", self.message())
        self.assertEqual((result["base"], result["rebased"], result["level"]), ("main", False, True))
        self.assertIn(" --direct ", agent_flow.calls(self.base, "agent-flow land push")[0])
        (commit,) = result["commits"]
        self.assertEqual(self.new_commits(before), "1")
        self.assertEqual((self.git(self.vault, "rev-parse", "HEAD"), self.origin_main()), (commit, commit))
        files = self.git(self.vault, "show", "--name-only", "--format=", "HEAD").splitlines()
        self.assertIn(NOTE, files)
        self.assertEqual([f for f in files if f != NOTE and not f.startswith(".claude/")], [])
        self.assertNotIn("<r:", self.git(self.vault, "show", "HEAD"))
        self.assertIn("Base, as instructed.", self.git(self.vault, "show", f"HEAD:{NOTE}"))
        self.assertEqual(self.git(self.vault, "status", "--porcelain"), "M .obsidian/workspace.json")
        self.assertEqual(self.refs(), "")

    def test_land_refuses_with_markers_left(self):
        self.with_markers()
        self.ok("snapshot", NOTE)
        before = self.fingerprint()
        self.refused("land", NOTE, "--message-file", self.message(), why="marker line(s) are left")
        self.assertEqual(self.fingerprint(), before)
        self.assertNotEqual(self.refs(), "")

    def test_land_refuses_after_a_late_edit(self):
        self.prepared_run()
        self.put(self.vault, NOTE, self.read(NOTE) + "A late line.\n")
        before = self.fingerprint()
        result = self.refused("land", NOTE, "--message-file", self.message(), why="changed after the agent's last edit")
        self.assertTrue(result["changed_since_agent"])
        self.assertIn("+A late line.", result["difference"])
        self.assertEqual(self.fingerprint(), before)

    def test_land_refuses_with_a_foreign_staged_file(self):
        self.prepared_run()
        self.put(self.vault, "111.cs/CS-Harness.md", page("atom", "Someone else's.", aliases="[Harness]"))
        self.git(self.vault, "add", "111.cs/CS-Harness.md")
        before = self.fingerprint()
        self.refused("land", NOTE, "--message-file", self.message(), why="already staged")
        self.assertEqual(self.fingerprint(), before)
        self.assertEqual(self.git(self.vault, "diff", "--cached", "--name-only"), "111.cs/CS-Harness.md")

    def test_land_refuses_on_a_detached_head_and_when_nothing_changed(self):
        self.ok("snapshot", NOTE)
        before = self.fingerprint()
        self.refused("land", NOTE, "--message-file", self.message(), why="nothing to land")
        self.assertEqual(self.fingerprint(), before)
        self.git(self.vault, "checkout", "-q", "--detach")
        self.put(self.vault, NOTE, self.read(NOTE) + "A line.\n")
        self.refused("land", NOTE, "--message-file", self.message(), why="detached HEAD")

    def test_a_large_update_needs_the_users_go(self):
        self.prepared_run()
        self.put(self.vault, NOTE, self.read(NOTE).replace("Base, as instructed.", "A line.\n" * 310))
        self.ok("edit-check", NOTE)
        before = self.fingerprint()
        self.refused("land", NOTE, "--message-file", self.message(), why="over 300")
        self.assertEqual(self.fingerprint(), before)
        self.assertEqual(self.git(self.vault, "diff", "--cached", "--name-only"), "")
        self.assertEqual(self.origin_main(), before[0])
        self.ok("land", NOTE, "--message-file", self.message(), "--allow-large", "one long section")

    def test_an_update_stopped_after_its_commit_is_finished_by_the_same_command(self):
        self.prepared_run()
        hook = self.origin / "hooks/pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        land = ("land", NOTE, "--message-file", self.message())
        (commit,) = self.refused(*land, why="origin refused")["commits"]
        self.assertEqual(self.ok("state", NOTE)["next_step"], "land")
        self.refused("restore", NOTE, "--force", why="committed already")
        self.refused("edit-check", NOTE, why="committed already")
        hook.unlink()
        self.assertEqual(self.ok(*land)["commits"], [commit])
        self.assertEqual((self.origin_main(), self.refs()), (commit, ""))

    def test_an_update_does_not_push_a_commit_that_is_not_its_own(self):
        self.put(self.vault, "111.cs/CS-Harness.md", page("atom", "Committed here.", aliases="[Harness]"))
        self.git(self.vault, "commit", "-qn", "-am", "docs(cs): never pushed")
        self.prepared_run()
        before = self.fingerprint(), self.origin_main()
        self.refused("land", NOTE, "--message-file", self.message(), why="origin lacks")
        self.assertEqual((self.fingerprint(), self.origin_main()), before)

    def test_one_landing_runs_at_a_time(self):
        self.prepared_run()
        with open(self.vault / ".git/zkfy-land.lock", "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.refused("land", NOTE, "--message-file", self.message(), why="another landing is running")
        self.ok("land", NOTE, "--message-file", self.message())

    def test_a_stopped_landing_is_put_on_top_of_an_origin_that_moved(self):
        self.prepared_run()
        hook = self.origin / "hooks/pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        self.refused("land", NOTE, "--message-file", self.message(), why="origin refused")
        hook.unlink()
        self.second_clone_commits("docs/workflows/vault-authoring.md", "moved rules\n")
        result = self.ok("land", NOTE, "--message-file", self.message())
        self.assertTrue(result["rebased"])
        (commit,) = result["commits"]
        self.assertEqual(self.origin_main(), commit, "the id reported is the one on origin")
        self.assertEqual(self.git(self.vault, "rev-parse", "HEAD"), self.origin_main())
        self.assertEqual(self.git(self.origin, "show", "main:docs/workflows/vault-authoring.md"), "moved rules")
        self.assertIn("Base, as instructed.", self.git(self.origin, "show", f"main:{NOTE}"))
        self.assertEqual(self.refs(), "")

    def note_from_another_machine(self, name="555.tools/Tools-Agent-Zebra.md"):
        """A cloud session pushes a note with its rebuilt catalogs, the files the vault's hook rebuilds too."""
        self.second_clone_commits(name, page("atom", "Written elsewhere."))
        clone = self.base / "clone"
        subprocess.run([sys.executable, "-B", str(SCRIPT.with_name("knowledge.py")), "--vault", str(clone), "build"],
                       check=True, stdout=subprocess.PIPE)
        self.git(clone, "add", ".")
        self.git(clone, "commit", "-qm", "other: rebuild the catalogs")
        self.git(clone, "push", "-q", "origin", "HEAD:main")

    def test_land_when_origin_gained_a_note(self):
        self.prepared_run()
        self.note_from_another_machine()
        result = self.ok("land", NOTE, "--message-file", self.message())
        self.assertTrue(result["level"])
        self.assertTrue((self.vault / "555.tools/Tools-Agent-Zebra.md").is_file())
        self.assertIn("Base, as instructed.", self.git(self.origin, "show", f"main:{NOTE}"))

    def test_land_refuses_before_its_commit_when_origin_changed_the_same_note(self):
        self.prepared_run()
        self.second_clone_commits(NOTE, page("thesis", "Changed elsewhere."))
        before = self.fingerprint()
        self.refused("land", NOTE, "--message-file", self.message(), why="sync: main stays behind")
        self.assertEqual(self.fingerprint(), before)
        self.ok("restore", NOTE)

    def test_land_refuses_on_a_side_branch(self):
        self.side_branch()
        self.prepared_run()
        before = self.fingerprint()
        self.refused("land", NOTE, "--message-file", self.message(), why="docs/update-trust, not main")
        self.assertEqual(self.fingerprint(), before)

    def test_land_commits_backlinks_second(self):
        backlink = "111.cs/CS-Harness.md"
        self.prepared_run()
        self.add_backlink(NOTE, backlink, "- [[Tools-Agent-Trust-Pyramid]] trust in what the harness runs")
        before = self.git(self.vault, "rev-parse", "HEAD")
        result = self.ok("land", NOTE, "--message-file", self.message(), "--backlinks", backlink,
                         "--backlinks-message-file", self.message("docs(links): link 1 note to the pyramid"))
        self.assertEqual(len(result["commits"]), 2)
        self.assertEqual(self.new_commits(before), "2")
        first = self.git(self.vault, "show", "--name-only", "--format=", "HEAD~1").splitlines()
        second = self.git(self.vault, "show", "--name-only", "--format=", "HEAD").splitlines()
        self.assertIn(NOTE, first)
        self.assertNotIn(backlink, first)
        self.assertIn(backlink, second)
        self.assertNotIn(NOTE, second)
        self.assertEqual(self.origin_main(), self.git(self.vault, "rev-parse", "HEAD"))
        self.assertEqual(self.git(self.vault, "status", "--porcelain"), "")

    def test_land_refuses_backlinks_that_were_not_tracked_or_lack_a_message(self):
        self.prepared_run()
        before = self.fingerprint()
        self.refused("land", NOTE, "--message-file", self.message(), "--backlinks", "111.cs/CS-Harness.md",
                     why="needs --backlinks-message-file")
        self.refused("land", NOTE, "--message-file", self.message(), "--backlinks", "111.cs/CS-Harness.md",
                     "--backlinks-message-file", self.message(), why="not kept in the run's snapshot")
        self.assertEqual(self.fingerprint(), before)


if __name__ == "__main__":
    unittest.main()
