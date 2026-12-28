"""mv.py through its command line only, the way the mv skill runs it, against a
temporary vault (spaces and CJK in its path) with the real ratchet hook, a bare origin and a fake `gh`.
Run: python3 -B -m unittest discover -s tests -p 'test_mv.py' -v"""
import fcntl
import hashlib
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

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "skills/update/mv/mv.py"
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
        knowledge = ROOT / "scripts/knowledge.py"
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
        self.assertEqual((result["case"], result["next_step"]), ("C", "ask"))
        self.assertEqual({(d["rule"], d["detail"]) for d in result["defects"]},
                         {("field", "Date"), ("heading", "Links")})
        self.assertTrue(all(d["fix"] and d["pickable"] for d in result["defects"]))
        self.assertNotIn("defects", self.ok("state", "111.cs/CS-Defective.md", "--instruction-given"))

    def test_state_offers_a_bad_filename_as_something_to_fix(self):
        (defect,) = self.ok("state", "111.cs/Badname.md")["defects"]
        self.assertEqual((defect["rule"], defect["pickable"]), ("filename", True))

    def test_state_asks_what_to_do_with_a_note_nothing_was_asked_of(self):
        result = self.ok("state", "111.cs/CS-Old-Note.md")
        self.assertEqual((result["case"], result["defects"], result["next_step"]), ("C", [], "ask"))

    def test_the_tools_a_run_was_asked_for_outlive_the_session(self):
        self.refused("snapshot", NOTE, "--tools", "links,spelling", why="spelling")
        self.ok("snapshot", NOTE, "--tools", "metadata,links")
        state = self.ok("state", NOTE)
        self.assertEqual((state["snapshot"]["tools"], state["next_step"]), (["links", "metadata"], "edit"))
        self.ok("edit-check", NOTE)
        self.assertEqual(self.ok("state", NOTE)["next_step"], "review")
        self.ok("restore", NOTE)
        self.assertEqual(self.ok("snapshot", NOTE, "--tools", "all")["tools"], ["links", "lint", "diagram", "metadata"])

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
        self.assertEqual(self.ok("edited"), {"edited": [], "unfinished": []})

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

    # --- snapshot, restore ---

    def test_snapshot_refuses_a_second_time_and_keeps_the_first(self):
        result = self.ok("snapshot", NOTE)
        self.assertEqual((result["note"], result["markers"]), (NOTE, 0))
        self.assertRegex(result["ref"], r"^refs/note-update/[0-9a-f]{16}$")
        self.assertEqual(self.refs().count("refs/note-update/"), 1)
        self.refused("snapshot", NOTE, why="under way already")
        self.assertEqual(self.refs().count("refs/note-update/"), 1)

    def test_a_run_needs_agent_flow_to_start_but_never_to_be_dropped(self):
        self.ok("snapshot", NOTE)
        self.put(self.vault, NOTE, page("atom", "Half an edit."))
        for change, why in ((agent_flow.outdate, "0.1.0 is too old"), (agent_flow.remove, "not installed")):
            change(self.base, self.env)
            self.refused("snapshot", THEMES_NOTE, why=why)
        self.assertEqual(self.ok("state", NOTE)["case"], "B")
        self.ok("restore", NOTE)
        self.assertEqual((self.git(self.vault, "status", "--porcelain"), self.refs()), ("", ""))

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
        result = self.refused("restore", NOTE, why="you typed")
        self.assertIn("+The agent's edit. Then the user typed.", result["difference"])
        self.assertEqual(self.read(NOTE), later)
        self.assertNotEqual(self.refs(), "")
        self.ok("restore", NOTE, "--force")
        self.assertEqual((self.vault / NOTE).read_bytes(), before)
        self.assertEqual(self.refs(), "")

    def test_a_step_refuses_without_a_snapshot(self):
        self.put(self.vault, THEMES_NOTE, THEMES.replace("### Short Theme", "### Brief Theme"))
        before = self.read(MANY)
        self.refused("repoint", THEMES_NOTE, "--rename", "Short Theme", "Brief Theme", why="no run is under way")
        self.refused("propose", NOTE, "--file", self.lines_file(self.BACKLINK), why="no run is under way")
        self.refused("edit-check", NOTE, why="no run is under way")
        self.refused("review", NOTE, why="no run is under way")
        self.refused("land", NOTE, why="no run is under way")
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

    # --- links, repoint ---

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

    # --- lines for other notes, and what the gate shows ---

    HARNESS = "111.cs/CS-Harness.md"
    BACKLINK = {"path": HARNESS, "kind": "backlink", "heading": "### Links",
                "text": "- [[Tools-Agent-Trust-Pyramid]] trust in what the harness runs"}
    MAP_LINE = {"path": MAP, "kind": "map", "replace": "[[Tools-Agent-Trust-Pyramid]]",
                "text": "[[Tools-Agent-Trust-Pyramid|Trust pyramid]] as instructed"}

    def lines_file(self, *lines):
        path = self.base / "lines.json"
        path.write_text(json.dumps(lines), encoding="utf-8")
        return str(path)

    def test_propose_stores_lines_for_other_notes_and_writes_none(self):
        self.prepared_run()
        before = self.fingerprint()
        shown = self.ok("propose", NOTE, "--file", self.lines_file(self.BACKLINK, self.MAP_LINE))["proposals"]
        self.assertEqual([(p["id"], p["path"], p["anchor"]) for p in shown], [(1, self.HARNESS, "ready"), (2, MAP, "ready")])
        self.assertEqual(self.fingerprint(), before)
        self.assertEqual(self.ok("state", NOTE)["proposals"], shown)

    def test_propose_refuses_a_line_that_is_not_its_to_change(self):
        self.prepared_run()
        for line, why in (({**self.BACKLINK, "path": NOTE}, "edit it in place"),
                          ({**self.MAP_LINE, "text": "Trust pyramid"}, "keeps the links"),
                          ({**self.MAP_LINE, "text": self.MAP_LINE["text"] + ", [[CS-Harness]]"}, "keeps the links"),
                          ({**self.MAP_LINE, "kind": "backlink"}, "only a map line"),
                          ({**self.MAP_LINE, "path": "docs/workflows/vault-authoring.md", "replace": "rules", "text": "r"}, "not a map"),
                          ({**self.BACKLINK, "kind": "map"}, "not a map"),
                          ({**self.BACKLINK, "path": "raw/Source.md"}, "raw/"),
                          ({**self.MAP_LINE, "replace": "Type: structure", "text": "Type: x"}, "does not link"),
                          ({**self.BACKLINK, "text": "- [[CS-Old-Note]] no such relation"}, "does not link"),
                          ({**self.BACKLINK, "text": self.BACKLINK["text"] + ", [[CS-Nowhere]]"}, "CS-Nowhere"),
                          ({**self.BACKLINK, "text": "- [[Tools-Agent-Trust-Pyramid#Nowhere]]"}, "#Nowhere")):
            with self.subTest(why=why):
                self.refused("propose", NOTE, "--file", self.lines_file(line), why=why)
        self.assertEqual(self.ok("state", NOTE)["proposals"], [])

    def test_review_tells_the_users_typing_from_the_runs_changes(self):
        self.put(self.vault, NOTE, self.read(NOTE).replace("trust pyramid.", "trust pyramid, typed by hand."))
        self.ok("snapshot", NOTE, "--tools", "metadata")
        self.put(self.vault, NOTE, self.read(NOTE).replace("Categories: [Tools]", "Categories: [Agents]"))
        self.ok("edit-check", NOTE)
        self.ok("propose", NOTE, "--file", self.lines_file(self.BACKLINK, self.MAP_LINE))
        review = self.ok("review", NOTE)
        self.assertIn("+信任金字塔 trust pyramid, typed by hand.", review["typed"])
        self.assertNotIn("Agents", review["typed"])
        self.assertIn("+Categories: [Agents]", review["changes"])
        self.assertNotIn("+信任金字塔", review["changes"])
        self.assertEqual((review["tools"], review["profile"], review["base"]), (["metadata"], "thesis", "main"))
        self.assertEqual((review["files"], review["problems"], review["changed_since_agent"]), ({}, [], ""))
        self.assertEqual((review["lines"], review["over_limit"]), (4 + 1 + 2, False))
        self.assertEqual([p["anchor"] for p in review["proposals"]], ["ready", "ready"])

    def test_review_shows_the_links_it_repointed_in_other_notes(self):
        self.ok("snapshot", THEMES_NOTE)
        self.rename_theme()
        self.ok("repoint", THEMES_NOTE, "--rename", "Short Theme", "Brief Theme")
        self.ok("edit-check", THEMES_NOTE)
        review = self.ok("review", THEMES_NOTE)
        self.assertEqual(sorted(review["files"]), [TOOLS_MAP, MANY])
        self.assertIn("+- [[Tools-Thesis-Themes#Brief Theme]] themes", review["files"][TOOLS_MAP]["changes"])
        self.assertEqual(review["files"][TOOLS_MAP]["typed"], "")
        self.assertEqual((review["lines"], review["lint"], review["problems"]), (4 + 64 + 2, [], []))

    def repointed_run(self):
        self.ok("snapshot", THEMES_NOTE)
        self.rename_theme()
        self.ok("repoint", THEMES_NOTE, "--rename", "Short Theme", "Brief Theme")
        self.ok("edit-check", THEMES_NOTE)

    def test_review_shows_what_the_user_had_typed_in_a_note_it_repointed(self):
        self.put(self.vault, MANY, self.read(MANY) + "Half a thought.\n")
        self.repointed_run()
        shown = self.ok("review", THEMES_NOTE)["files"][MANY]
        self.assertIn("+Half a thought.", shown["typed"])
        self.assertNotIn("Half a thought.\n+", shown["changes"])
        self.assertNotIn("+Half a thought.", shown["changes"])

    def test_stop_asks_before_it_drops_what_the_user_typed_during_the_run(self):
        self.prepared_run()
        self.put(self.vault, NOTE, self.read(NOTE) + "Typed during the run.\n")
        for _ in range(2):
            self.assertIn("+Typed during the run.", self.ok("review", NOTE)["changed_since_agent"])
        self.assertIn("+Typed during the run.", self.refused("restore", NOTE, why="you typed")["difference"])
        self.put(self.vault, NOTE, self.read(NOTE).replace("as instructed", "as revised"))  # the agent's revision
        self.ok("edit-check", NOTE)
        result = self.refused("restore", NOTE, why="you typed")
        self.assertIn("+Typed during the run.", result["difference"])
        self.assertIn("Typed during the run.", self.read(NOTE))
        self.ok("restore", NOTE, "--force")

    def test_a_revision_that_starts_with_state_keeps_the_users_typing_apart(self):
        self.prepared_run()
        self.put(self.vault, NOTE, self.read(NOTE) + "Typed after the gate.\n")
        self.ok("state", NOTE)
        self.put(self.vault, NOTE, self.read(NOTE).replace("as instructed", "as revised"))
        self.ok("edit-check", NOTE)
        self.assertIn("+Typed after the gate.", self.refused("restore", NOTE, why="you typed")["difference"])

    def test_stop_asks_before_it_drops_typing_in_a_note_it_repointed(self):
        self.repointed_run()
        self.put(self.vault, MANY, self.read(MANY) + "Typed in the other note.\n")
        self.assertIn("+Typed in the other note.", self.refused("restore", THEMES_NOTE, why=MANY)["difference"])
        self.ok("restore", THEMES_NOTE, "--force")
        self.assertEqual(self.read(MANY), MANY_LINKS)

    def test_edit_check_adds_a_tool_named_at_the_gate(self):
        self.ok("snapshot", NOTE, "--tools", "metadata")
        self.ok("edit-check", NOTE, "--tools", "links")
        self.assertEqual(self.ok("review", NOTE)["tools"], ["links", "metadata"])

    def test_review_repeats_what_edit_check_found(self):
        self.ok("snapshot", NOTE)
        self.put(self.vault, NOTE, self.read(NOTE).replace("Type: literature", "Type: literature\nExtra: x"))
        found = self.ok("edit-check", NOTE)["problems"]
        self.assertEqual(found, ["frontmatter keys added: Extra"])
        self.assertEqual(self.ok("review", NOTE)["edit_problems"], found)

    def test_a_snapshot_an_older_version_took_still_works(self):
        self.prepared_run()
        ref = self.refs().split()[-1]
        manifest = json.loads(self.git(self.vault, "cat-file", "blob", f"{ref}:manifest.json"))
        older = {key: manifest[key] for key in ("note", "head", "files", "agent")}
        rows = [row for row in self.git(self.vault, "ls-tree", ref).splitlines() if not row.endswith("\tmanifest.json")]
        made = subprocess.run(["git", "-C", str(self.vault), "hash-object", "-w", "--stdin"], input=json.dumps(older),
                              stdout=subprocess.PIPE, text=True, check=True).stdout.strip()
        tree = subprocess.run(["git", "-C", str(self.vault), "mktree"], text=True, check=True, stdout=subprocess.PIPE,
                              input="\n".join([*rows, f"100644 blob {made}\tmanifest.json"]) + "\n").stdout.strip()
        self.git(self.vault, "update-ref", ref, tree)
        self.assertEqual(self.ok("state", NOTE)["next_step"], "review")
        self.ok(*self.land(NOTE))

    def test_review_names_everything_a_landing_would_stop_at(self):
        self.with_markers()
        self.ok("snapshot", NOTE)
        self.put(self.vault, NOTE, self.read(NOTE).replace("### Abstract", "### Overview") + "- [[CS-Nowhere]]\n")
        self.side_branch()
        review = self.ok("review", NOTE)
        said = " ".join(review["problems"])
        for why in ("marker line(s) are left", "edit-check", "link-anchor", "docs/update-trust, not main"):
            self.assertIn(why, said)
        self.assertEqual({(i["path"], i["new"]) for i in review["lint"]},
                         {(NOTE, True), ("111.cs/CS-Links-In.md", True), (NOTE, False)}, "the note's old defect is not new")
        self.ok("edit-check", NOTE)
        self.put(self.vault, NOTE, self.read(NOTE) + "A late line.\n")
        self.assertIn("+A late line.", self.ok("review", NOTE)["changed_since_agent"])

    def test_review_flags_a_change_over_300_lines(self):
        self.edited(THEMES_NOTE, "### Links\n", "".join(f"字 line {i}\n" for i in range(301)) + "### Links\n")
        review = self.ok("review", THEMES_NOTE)
        self.assertEqual((review["lines"], review["limit"], review["over_limit"]), (301, 300, True))

    # --- land ---

    def test_land_puts_the_ticked_lines_in_the_notes_one_commit(self):
        self.prepared_run()
        self.ok("propose", NOTE, "--file", self.lines_file(self.BACKLINK, self.MAP_LINE))
        before = self.git(self.vault, "rev-parse", "HEAD")
        (commit,) = self.ok(*self.land(NOTE, "--edits", "2"))["commits"]
        self.assertEqual((self.new_commits(before), self.origin_main()), ("1", commit))
        files = [f for f in self.git(self.vault, "show", "--name-only", "--format=", commit).splitlines() if ".claude" not in f]
        self.assertEqual(files, [MAP, NOTE])
        self.assertIn(self.MAP_LINE["text"], self.read(MAP))
        self.assertEqual(self.read(self.HARNESS), FILES[self.HARNESS], "a line nobody ticked is not written")
        self.assertEqual((self.git(self.vault, "status", "--porcelain"), self.refs()), ("", ""))

    def test_a_refused_commit_takes_the_ticked_lines_out_again(self):
        self.prepared_run()
        self.ok("propose", NOTE, "--file", self.lines_file(self.BACKLINK))
        before = self.fingerprint()
        hook = self.vault / ".git/hooks/pre-commit"
        works = hook.read_text()
        hook.write_text("#!/bin/sh\nexit 1\n")
        land = self.land(NOTE, "--edits", "all")
        self.refused(*land, why="commit")
        self.assertEqual((self.fingerprint(), self.read(self.HARNESS)), (before, FILES[self.HARNESS]))
        hook.write_text(works)
        self.ok(*land)
        self.assertIn(self.BACKLINK["text"], self.read(self.HARNESS))

    def test_stop_takes_out_a_ticked_line_a_killed_landing_left(self):
        self.prepared_run()
        self.ok("propose", NOTE, "--file", self.lines_file(self.BACKLINK))
        hook = self.vault / ".git/hooks/pre-commit"
        hook.write_text("#!/bin/sh\nkill -9 $(cat \"" + str(self.base / "pid") + "\")\nsleep 1\nexit 1\n")
        land = self.land(NOTE, "--edits", "all")
        p = subprocess.Popen([sys.executable, "-B", str(SCRIPT), "--vault", str(self.vault), *land], env=self.env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        (self.base / "pid").write_text(str(p.pid))
        self.assertEqual(p.wait(), -9)
        self.wait_for_git()
        self.assertIn(self.BACKLINK["text"], self.read(self.HARNESS))
        self.ok("restore", NOTE)
        self.assertEqual(self.read(self.HARNESS), FILES[self.HARNESS])

    def killed(self, hook, land):
        command = [sys.executable, "-B", str(SCRIPT), "--vault", str(self.vault), *land]
        self.assertEqual(kill_in(self.vault / ".git", hook, command, self.env), -9)

    def test_a_plain_landing_killed_before_its_commit_leaves_nothing_staged(self):
        self.prepared_run()
        self.killed("pre-commit", self.land(NOTE))
        self.assertNotEqual(self.git(self.vault, "diff", "--cached", "--name-only"), "")
        self.ok("restore", NOTE)
        self.assertEqual(self.git(self.vault, "diff", "--cached", "--name-only"), "")

    def test_a_plain_landing_killed_after_its_commit_is_finished_and_never_undone(self):
        self.prepared_run()
        land = self.land(NOTE)
        self.killed("post-commit", land)
        made, text = self.git(self.vault, "rev-parse", "HEAD"), self.read(NOTE)
        self.refused("restore", NOTE, why="committed already")
        self.assertEqual((self.read(NOTE), self.ok("state", NOTE)["next_step"]), (text, "land"))
        self.assertEqual(self.ok(*land)["commits"], [made])

    def test_a_run_whose_work_somebody_else_committed_can_be_ended(self):
        self.prepared_run()
        self.killed("pre-commit", self.land(NOTE))
        self.put(self.vault, "docs/more.md", "x\n")
        self.git(self.vault, "add", "-A")
        self.git(self.vault, "commit", "-qnm", "everything at once")
        text = self.read(NOTE)
        self.refused("restore", NOTE, "--force", why="docs/more.md")
        self.ok("restore", NOTE, "--keep")
        self.assertEqual((self.read(NOTE), self.refs()), (text, ""))

    def wait_for_git(self):
        """The killed script's own children run on for a moment; they unstage what they staged."""
        for _ in range(100):
            if not (self.vault / ".git/index.lock").exists() and not self.git(self.vault, "diff", "--cached", "--name-only"):
                return
            time.sleep(0.1)
        self.fail("git still holds the index")

    def test_a_ticked_line_can_go_where_the_run_repointed_a_link(self):
        self.ok("snapshot", THEMES_NOTE)
        self.rename_theme()
        self.ok("repoint", THEMES_NOTE, "--rename", "Short Theme", "Brief Theme")
        self.ok("edit-check", THEMES_NOTE)
        self.ok("propose", THEMES_NOTE, "--file", self.lines_file(
            {"path": TOOLS_MAP, "kind": "map", "replace": "- [[Tools-Thesis-Themes#Brief Theme]] themes",
             "text": "- [[Tools-Thesis-Themes#Brief Theme]] themes, the brief one"}))
        self.ok(*self.land(THEMES_NOTE, "--edits", "all"))
        self.assertIn("themes, the brief one", self.git(self.origin, "show", f"main:{TOOLS_MAP}"))
        self.assertEqual(self.git(self.vault, "status", "--porcelain"), "")

    def test_a_ticked_line_does_not_take_the_users_own_edit_along(self):
        self.prepared_run()
        self.ok("propose", NOTE, "--file", self.lines_file(self.BACKLINK))
        self.put(self.vault, self.HARNESS, page("atom", "Typed meanwhile.", aliases="[Harness]"))
        before = self.fingerprint()
        self.refused(*self.land(NOTE, "--edits", "all"), why="uncommitted changes")
        self.assertEqual(self.fingerprint(), before)

    def test_land_refuses_a_run_nobody_has_checked(self):
        self.put(self.vault, NOTE, page("thesis", "My edit."))
        self.ok("snapshot", NOTE)
        self.refused(*self.land(NOTE), why="edit-check")

    def prepared_run(self):
        """A note with an instruction, snapshotted, carried out by the agent and checked: ready to land."""
        self.with_markers()
        self.ok("snapshot", NOTE)
        self.agent_finishes()
        check = self.ok("edit-check", NOTE)
        self.assertEqual((check["markers_left"], check["problems"]), (0, []))

    def land(self, note, *options):
        """The landing of what the review gate shows now."""
        return ("land", note, "--approved", self.ok("review", note)["fingerprint"], "--message-file", self.message(), *options)

    def origin_main(self):
        return self.git(self.origin, "rev-parse", "main")

    def test_land_on_main_commits_the_note_alone_and_leaves_other_edits_dirty(self):
        self.put(self.vault, ".obsidian/workspace.json", '{"open": 1}\n')
        self.prepared_run()
        before = self.git(self.vault, "rev-parse", "HEAD")
        result = self.ok(*self.land(NOTE))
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
        self.refused(*self.land(NOTE), why="marker line(s) are left")
        self.assertEqual(self.fingerprint(), before)
        self.assertNotEqual(self.refs(), "")

    def test_land_refuses_after_a_late_edit(self):
        self.prepared_run()
        land = self.land(NOTE)
        self.put(self.vault, NOTE, self.read(NOTE) + "A late line.\n")
        before = self.fingerprint()
        self.assertIn("+A late line.", self.refused(*land, why="not what was approved")["difference"])
        self.assertEqual(self.fingerprint(), before)
        self.ok(*self.land(NOTE))
        self.assertIn("A late line.", self.git(self.origin, "show", f"main:{NOTE}"), "shown at the next gate, so it lands")

    def test_land_refuses_what_the_user_types_while_it_syncs(self):
        self.prepared_run()
        land = self.land(NOTE)
        tool = self.base / "bin/agent-flow"
        tool.write_text(tool.read_text().replace(
            "\nexec ", f'\n[ "$2" = sync ] && echo "Typed meanwhile." >> "{self.vault / NOTE}"\nexec '))
        before = self.origin_main()
        self.assertIn("+Typed meanwhile.", self.refused(*land, why="not what was approved")["difference"])
        self.assertEqual((self.origin_main(), self.git(self.vault, "rev-parse", "HEAD")), (before, before))

    def test_land_refuses_a_late_edit_in_a_note_it_repointed(self):
        self.repointed_run()
        land = self.land(THEMES_NOTE)
        self.put(self.vault, MANY, self.read(MANY) + "Typed after the gate.\n")
        self.refused(*land, why="not what was approved")
        self.assertIn("+Typed after the gate.", self.ok("review", THEMES_NOTE)["changed_since_agent"])

    def test_land_refuses_with_a_foreign_staged_file(self):
        self.prepared_run()
        self.put(self.vault, "111.cs/CS-Harness.md", page("atom", "Someone else's.", aliases="[Harness]"))
        self.git(self.vault, "add", "111.cs/CS-Harness.md")
        before = self.fingerprint()
        self.refused(*self.land(NOTE), why="already staged")
        self.assertEqual(self.fingerprint(), before)
        self.assertEqual(self.git(self.vault, "diff", "--cached", "--name-only"), "111.cs/CS-Harness.md")

    def test_land_refuses_on_a_detached_head_and_when_nothing_changed(self):
        self.ok("snapshot", NOTE)
        self.ok("edit-check", NOTE)
        before = self.fingerprint()
        self.refused(*self.land(NOTE), why="nothing to land")
        self.assertEqual(self.fingerprint(), before)
        self.git(self.vault, "checkout", "-q", "--detach")
        self.put(self.vault, NOTE, self.read(NOTE) + "A line.\n")
        self.ok("edit-check", NOTE)
        self.refused(*self.land(NOTE), why="detached HEAD")

    def test_a_large_update_needs_the_users_go(self):
        self.prepared_run()
        self.put(self.vault, NOTE, self.read(NOTE).replace("Base, as instructed.", "A line.\n" * 310))
        self.ok("edit-check", NOTE)
        before = self.fingerprint()
        self.refused(*self.land(NOTE), why="over 300")
        self.assertEqual(self.fingerprint(), before)
        self.assertEqual(self.git(self.vault, "diff", "--cached", "--name-only"), "")
        self.assertEqual(self.origin_main(), before[0])
        self.ok(*self.land(NOTE, "--allow-large", "one long section"))

    def test_an_update_stopped_after_its_commit_is_finished_by_the_same_command(self):
        self.prepared_run()
        hook = self.origin / "hooks/pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        land = self.land(NOTE)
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
        self.refused(*self.land(NOTE), why="origin lacks")
        self.assertEqual((self.fingerprint(), self.origin_main()), before)

    def test_one_landing_runs_at_a_time(self):
        self.prepared_run()
        with open(self.vault / ".git/zkfy-land.lock", "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.refused(*self.land(NOTE), why="another landing is running")
        self.ok(*self.land(NOTE))

    def test_a_stopped_landing_is_put_on_top_of_an_origin_that_moved(self):
        self.prepared_run()
        hook = self.origin / "hooks/pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        land = self.land(NOTE)
        self.refused(*land, why="origin refused")
        hook.unlink()
        self.second_clone_commits("docs/workflows/vault-authoring.md", "moved rules\n")
        result = self.ok(*land)
        self.assertTrue(result["rebased"])
        (commit,) = result["commits"]
        self.assertEqual(self.origin_main(), commit, "the id reported is the one on origin")
        self.assertEqual(self.git(self.vault, "rev-parse", "HEAD"), self.origin_main())
        self.assertEqual(self.git(self.origin, "show", "main:docs/workflows/vault-authoring.md"), "moved rules")
        self.assertIn("Base, as instructed.", self.git(self.origin, "show", f"main:{NOTE}"))
        self.assertEqual(self.refs(), "")

    def note_from_another_machine(self, name="555.tools/Tools-Agent-Zebra.md"):
        """Another computer pushes a note with its rebuilt catalogs, the files the vault's hook rebuilds too."""
        self.second_clone_commits(name, page("atom", "Written elsewhere."))
        clone = self.base / "clone"
        subprocess.run([sys.executable, "-B", str(ROOT / "scripts/knowledge.py"), "--vault", str(clone), "build"],
                       check=True, stdout=subprocess.PIPE)
        self.git(clone, "add", ".")
        self.git(clone, "commit", "-qm", "other: rebuild the catalogs")
        self.git(clone, "push", "-q", "origin", "HEAD:main")

    def test_land_when_origin_gained_a_note(self):
        self.prepared_run()
        self.note_from_another_machine()
        result = self.ok(*self.land(NOTE))
        self.assertTrue(result["level"])
        self.assertTrue((self.vault / "555.tools/Tools-Agent-Zebra.md").is_file())
        self.assertIn("Base, as instructed.", self.git(self.origin, "show", f"main:{NOTE}"))

    def test_land_refuses_before_its_commit_when_origin_changed_the_same_note(self):
        self.prepared_run()
        self.second_clone_commits(NOTE, page("thesis", "Changed elsewhere."))
        before = self.fingerprint()
        self.refused(*self.land(NOTE), why="sync: main stays behind")
        self.assertEqual(self.fingerprint(), before)
        self.ok("restore", NOTE)

    def test_land_refuses_on_a_side_branch(self):
        self.side_branch()
        self.prepared_run()
        before = self.fingerprint()
        self.refused(*self.land(NOTE), why="docs/update-trust, not main")
        self.assertEqual(self.fingerprint(), before)


if __name__ == "__main__":
    unittest.main()
