"""note_update.py through its command line only, the way the note-update skill runs it, against a
temporary vault (spaces and CJK in its path), a bare origin, a linked worktree and a fake `gh`.
Run: python3 -B -m unittest discover -s tests -p 'test_note_update.py' -v"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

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
        self.vault, self.origin, self.bin = base / "CS 筆記 vault", base / "origin.git", base / "bin"
        self.gh_log = base / "gh-calls.log"
        self.bin.mkdir()
        gh = self.bin / "gh"
        # Logs where it ran and its arguments; answers `pr list` only when a test hands it PRs.
        gh.write_text(f'#!/bin/sh\necho "$PWD|$*" >> "{self.gh_log}"\n'
                      'if [ -n "$FAKE_GH_PRS" ]; then cat "$FAKE_GH_PRS"; exit 0; fi\n'
                      'echo "gh: unexpected call" >&2\nexit 97\n')
        gh.chmod(0o755)
        self.guard = base / "guard"
        self.env = {**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
                    "WORKTREE_GUARD_STATE": str(self.guard)}
        self.env.pop("FAKE_GH_PRS", None)
        self.gh_used = False
        self.git(base, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self.git(base, "init", "-q", "-b", "main", str(self.vault))
        for name, text in FILES.items():
            self.put(self.vault, name, text)
        self.git(self.vault, "config", "user.email", "test@example.invalid")
        self.git(self.vault, "config", "user.name", "Note Update Test")
        (self.vault / ".git/info/exclude").write_text(".claude/worktrees/\n")
        self.git(self.vault, "add", ".")
        self.git(self.vault, "commit", "-qm", "fixture")
        self.git(self.vault, "remote", "add", "origin", str(self.origin))
        self.git(self.vault, "push", "-q", "-u", "origin", "main")
        self.git(self.vault, "remote", "set-head", "origin", "main")
        self.tree = self.vault / ".claude/worktrees/docs-update-tools-agent-trust-pyramid"
        self.git(self.vault, "worktree", "add", "-q", "--detach", str(self.tree), "origin/main")

    def tearDown(self):
        if self.gh_used:
            calls = self.gh_log.read_text().splitlines() if self.gh_log.exists() else []
            self.assertTrue(all(c.split("|", 1)[0] == str(self.vault) for c in calls), calls)  # gh runs in the vault
        else:
            self.assertFalse(self.gh_log.exists(), "note_update.py called gh")
        for proc in getattr(self, "procs", []):
            proc.kill()
            proc.wait()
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

    def snapshot(self):
        """What the primary checkout holds: HEAD, porcelain status, the note's bytes and inode."""
        stat = (self.vault / NOTE).stat()
        return (self.git(self.vault, "rev-parse", "HEAD"), self.git(self.vault, "status", "--porcelain"),
                (self.vault / NOTE).read_bytes(), stat.st_ino)

    def merge(self, text):
        """What ship and approve do, in short: the worktree's commit lands on origin's main."""
        self.put(self.tree, NOTE, text)
        self.git(self.tree, "commit", "-qam", "docs(tools): update the note")
        self.git(self.tree, "push", "-q", "origin", "HEAD:main")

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
                            (str(self.tree / NOTE), "agents' worktree folder"), ("../outside.md", "traversal"),
                            ("/elsewhere/Note.md", "outside the vault")):
            with self.subTest(target=target):
                result = self.refused("resolve", target, why=why)
                self.assertNotIn("note", result)

    def test_resolve_never_returns_a_note_that_lives_only_in_a_worktree(self):
        self.put(self.tree, "555.tools/Tools-Only-In-Worktree.md", page(aliases="[Worktree Only]"))
        for value in ("Tools-Only-In-Worktree", "Worktree Only", "555.tools/Tools-Only-In-Worktree.md"):
            with self.subTest(value=value):
                self.refused("resolve", value, why="no eligible note matches")

    def test_a_worktree_is_not_a_vault(self):
        code, result, _ = self.run_script("resolve", NOTE, vault=self.tree)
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
        self.assertEqual((clean["case"], clean["dirty"]), ("A", False))
        self.put(self.vault, NOTE, page("thesis", "My edit first."))
        dirty = self.ok("state", NOTE, "--instruction-given")
        self.assertEqual((dirty["case"], dirty["dirty"]), ("A", True))
        carried = self.ok("carry", NOTE, str(self.tree))  # the hand edit becomes the agent's base
        self.assertTrue(carried["identical"])
        self.assertIn("My edit first.", (self.tree / NOTE).read_text(encoding="utf-8"))

    def test_state_refuses_an_untracked_note(self):
        self.put(self.vault, "555.tools/Tools-New.md", page())
        self.refused("state", "555.tools/Tools-New.md", why="not tracked")

    # --- state: where a stopped run stands ---

    BRANCH = "docs/update-tools-agent-trust-pyramid"

    def prs(self, *found):
        path = Path(self.tmp.name) / "prs.json"
        path.write_text(json.dumps([{"number": n, "state": s, "headRefName": b, "url": f"https://x/pull/{n}",
                                     "mergeCommit": {"oid": oid} if oid else None} for n, s, b, oid in found]))
        self.env["FAKE_GH_PRS"] = str(path)
        self.gh_used = True

    def meta(self):
        (self.tree.parent / f"{self.tree.name}.json").write_text(json.dumps({"work": self.BRANCH}))

    def claim(self, pid, **extra):
        claims = self.guard / "claims"
        claims.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha1(str(self.tree).encode()).hexdigest()[:20]  # worktree-guard's claim_file()
        (claims / f"{key}.json").write_text(json.dumps({"session": "abcdef123456", "cli": "claude", "pid": pid,
                                                         **extra}))

    def step(self, *args):
        result = self.ok("state", NOTE, *args)
        return result["next_step"], result

    def drop_tree(self):
        self.git(self.vault, "worktree", "remove", "--force", str(self.tree))

    def test_state_next_step_before_any_worktree(self):
        self.drop_tree()
        self.prs()
        self.assertEqual(self.step("--instruction-given")[0], "plan-gate")
        self.assertEqual(self.step()[0], "fixes")  # case C: the note's own defects
        self.put(self.vault, NOTE, page("thesis", "My edit."))
        self.assertEqual(self.step()[0], "worktree")

    def test_state_next_step_in_the_worktree_before_approval(self):
        self.meta()
        mine = page("thesis", "My edit.")
        self.put(self.vault, NOTE, mine)
        step, result = self.step()
        self.assertEqual((step, result["run"]["branch"], result["run"]["worktree"]), ("carry", self.BRANCH, str(self.tree)))
        self.ok("carry", NOTE, str(self.tree))
        self.assertEqual(self.step()[0], "diff-gate")                      # case B: the carried copy waits for its gate
        self.assertEqual(self.step("--instruction-given")[0], "plan-gate")  # case A: the edit is not made yet
        self.put(self.tree, NOTE, page("thesis", "My edit. The agent's edit."))
        step, result = self.step("--instruction-given")
        self.assertEqual(step, "stop")                                      # case A: carry's base is not recorded
        self.assertIn("cannot be checked", result["reason"])
        self.assertEqual(self.step()[0], "diff-gate")                       # case B: the land check guards it

    def test_state_next_step_for_a_clean_case_a_edit(self):
        self.meta()
        self.assertEqual(self.step("--instruction-given")[0], "plan-gate")
        self.put(self.tree, NOTE, page("thesis", "The agent's edit."))
        self.assertEqual(self.step("--instruction-given")[0], "diff-gate")
        self.git(self.tree, "add", NOTE)
        self.assertEqual(self.step()[0], "commit")                          # staged: the diff gate was approved

    def test_state_next_step_after_the_commit(self):
        self.meta()
        self.put(self.tree, NOTE, page("thesis", "The agent's edit."))
        self.git(self.tree, "commit", "-qam", "docs(tools): edit")
        self.prs()
        step, result = self.step()
        self.assertEqual((step, result["run"]["pushed"]), ("ship", False))
        self.git(self.tree, "push", "-q", "origin", f"HEAD:refs/heads/{self.BRANCH}")
        step, result = self.step()
        self.assertEqual((step, result["run"]["pushed"]), ("ship", True))   # pushed, no PR yet: ship opens it
        self.prs((7, "OPEN", self.BRANCH, None))
        step, result = self.step()
        self.assertEqual((step, result["run"]["pr"]["number"]), ("approve", 7))
        self.prs((7, "MERGED", self.BRANCH, self.git(self.tree, "rev-parse", "HEAD")))
        self.assertEqual(self.step()[0], "land-check")                      # merged, worktree still there
        self.prs((7, "OPEN", self.BRANCH, None))
        self.drop_tree()                                                    # ship deleted it
        self.assertEqual(self.step()[0], "approve")

    def test_state_next_step_after_the_merge_and_the_landing(self):
        self.merge(page("thesis", "The agent's edit."))
        merged = self.git(self.tree, "rev-parse", "HEAD")
        self.drop_tree()
        self.prs((7, "MERGED", self.BRANCH, merged), (3, "MERGED", self.BRANCH, "0" * 40))
        self.assertEqual(self.step()[0], "land-check")
        self.ok("land-check", NOTE)
        self.assertEqual(self.step()[0], "done")
        self.put(self.vault, NOTE, page("thesis", "A new edit, later."))
        self.assertEqual(self.step()[0], "worktree")                        # a landed PR never captures a new run

    def test_state_sends_a_diverged_copy_to_the_land_check_that_shows_it(self):
        self.merge(page("thesis", "What merged."))
        merged = self.git(self.tree, "rev-parse", "HEAD")
        self.drop_tree()
        self.prs((7, "MERGED", self.BRANCH, merged))
        self.put(self.vault, NOTE, page("thesis", "Typed on after the carry."))
        self.assertEqual(self.step()[0], "land-check")
        self.refused("land-check", NOTE, why="differs from what merged")

    def test_state_stops_on_another_sessions_worktree(self):
        self.meta()
        other = subprocess.Popen(["sleep", "60"])
        self.procs = [other]
        self.claim(other.pid)
        step, result = self.step()
        self.assertEqual(step, "owned")
        self.assertEqual(result["run"]["owner"]["mine"], False)
        self.assertIn("claude session abcdef12", result["reason"])
        self.claim(os.getpid())                                              # this session's own claim
        self.assertNotEqual(self.step()[0], "owned")
        self.claim(2 ** 22 + 12345)                                          # an owner that is gone
        self.assertIsNone(self.step()[1]["run"]["owner"])
        self.claim(other.pid, shared=True)                                   # the person shared it
        step, result = self.step()
        self.assertNotEqual(step, "owned")
        self.assertTrue(result["run"]["owner"]["shared"])

    def test_state_lists_only_this_notes_defects_in_case_c(self):
        self.prs()
        result = self.ok("state", "111.cs/CS-Defective.md")
        self.assertEqual((result["case"], result["next_step"]), ("C", "fixes"))
        self.assertEqual({(d["rule"], d["detail"]) for d in result["defects"]},
                         {("field", "Date"), ("heading", "Links")})
        self.assertTrue(all(d["fix"] and d["pickable"] for d in result["defects"]))
        self.assertNotIn("defects", self.ok("state", "111.cs/CS-Defective.md", "--instruction-given"))

    def test_state_lists_a_rename_defect_without_offering_it(self):
        self.prs()
        (defect,) = self.ok("state", "111.cs/Badname.md")["defects"]
        self.assertEqual((defect["rule"], defect["pickable"]), ("filename", False))
        self.assertIn("vault-reorg", defect["why"])

    def test_state_says_a_note_without_defects_needs_an_instruction(self):
        self.prs()
        result = self.ok("state", "111.cs/CS-Old-Note.md")
        self.assertEqual((result["case"], result["defects"], result["next_step"]), ("C", [], "stop"))
        self.assertIn("no structural defects", result["reason"])

    # --- names ---

    def test_names_derive_the_branch_scope_and_subject_stub(self):
        self.assertEqual(self.ok("names", NOTE), {"note": NOTE, "branch": "docs/update-tools-agent-trust-pyramid",
                                                  "scope": "tools", "subject_stub": "docs(tools): "})
        names = self.ok("names", MAP)
        self.assertEqual((names["branch"], names["scope"]), ("docs/update-cs-map", "index"))
        self.refused("names", "111.cs/筆記.md", why="no ASCII branch name")

    def test_names_adds_a_date_only_when_origin_has_the_branch(self):
        self.git(self.vault, "push", "-q", "origin", "HEAD:refs/heads/docs/update-tools-agent-trust-pyramid")
        branch = self.ok("names", NOTE)["branch"]
        self.assertRegex(branch, r"^docs/update-tools-agent-trust-pyramid-\d{8}$")
        self.git(self.vault, "push", "-q", "origin", f"HEAD:refs/heads/{branch}")
        self.assertEqual(self.ok("names", NOTE)["branch"], branch + "-2")
        self.assertEqual(self.ok("names", MAP)["branch"], "docs/update-cs-map")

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
            {"note": THEMES_NOTE, "profile": "thesis", "status": " M",
             "sections": [{"heading": "Mental Model", "status": "changed"}], "broken_by_edit": []}])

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

    # --- edit-check ---

    def edited(self, note, old, new):
        self.put(self.tree, note, (self.tree / note).read_text(encoding="utf-8").replace(old, new, 1))
        return self.ok("edit-check", note, str(self.tree))

    def test_edit_check_names_the_one_changed_section(self):
        check = self.edited("555.tools/Tools-Thesis-Themes.md", "Model.", "A better model.")
        self.assertEqual(check["frontmatter"], "same")
        self.assertEqual([(s["heading"], s["status"]) for s in check["sections"]],
                         [("執行摘要", "same"), ("Mental Model", "changed"), ("Short Theme", "same"),
                          ("Right Theme", "same"), ("Links", "same")])
        self.assertEqual(check["problems"], [])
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

    def test_edit_check_reads_against_the_worktrees_base_not_later_typing(self):
        self.put(self.vault, NOTE, page("thesis", "Typed in Obsidian during the run."))  # clean when the run began
        check = self.edited(NOTE, "### Links\n", "### Links\n- [[CS-Harness]]\n")
        self.assertEqual([s["heading"] for s in check["sections"] if s["status"] != "same"], ["Links"])

    def test_edit_check_with_a_carry_reads_against_the_carried_copy(self):
        self.put(self.vault, NOTE, page("thesis", "My edit."))
        sha = self.ok("carry", NOTE, str(self.tree))["sha256"]
        self.put(self.tree, NOTE, page("thesis", "My edit.").replace("### Links\n", "### Links\n- [[CS-Harness]]\n"))
        check = self.ok("edit-check", NOTE, str(self.tree), "--sha256", sha)
        self.assertEqual([s["heading"] for s in check["sections"] if s["status"] != "same"], ["Links"])
        self.put(self.vault, NOTE, page("thesis", "My edit, typed on."))
        self.refused("edit-check", NOTE, str(self.tree), "--sha256", sha, why="changed since the carry")

    def test_edit_check_accepts_only_the_keys_the_picked_fixes_add(self):
        note = "111.cs/CS-Defective.md"
        self.put(self.tree, note, (self.tree / note).read_text(encoding="utf-8").replace(
            "Type: literature\n", "Date: 2026-11-18\nType: literature\n"))
        self.assertEqual(self.ok("edit-check", note, str(self.tree))["problems"], ["frontmatter keys added: Date"])
        self.assertEqual(self.ok("edit-check", note, str(self.tree), "--adds", "Date")["problems"], [])
        self.edited(note, "Categories: [CS]\n", "Categories: [CS]\nSub-Categories: [x]\n")
        self.assertEqual(self.ok("edit-check", note, str(self.tree), "--adds", "Date")["problems"],
                         ["frontmatter keys added: Sub-Categories"])

    def test_edit_check_flags_a_clip_body_change_but_not_its_links(self):
        clip = "555.tools/Tools-Clip-Page.md"
        self.assertEqual(self.edited(clip, "### Links\n", "### Links\n- [[CS-Harness]]\n")["problems"], [])
        check = self.edited(clip, "Verbatim.", "Summarised.")
        self.assertEqual(len(check["problems"]), 1)
        self.assertIn("ADR-0004", check["problems"][0])

    # --- links, repoint, map line, commit split ---

    def rename_theme(self, new="Brief Theme"):
        self.put(self.tree, THEMES_NOTE, THEMES.replace("### Short Theme", f"### {new}"))

    def staged_new_issues(self, stage_all=True):
        if stage_all:
            self.git(self.tree, "add", "-A", "--", "111.cs", "555.tools", "000.Index")
        p = subprocess.run([sys.executable, "-B", str(SCRIPT.with_name("knowledge.py")), "--vault", str(self.tree),
                            "hook", "--mode", "report-only"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)["new_issues"]

    def test_links_reports_every_inbound_link_a_heading_rename_breaks(self):
        self.assertEqual(self.ok("links", THEMES_NOTE, str(self.tree))["broken"], [])
        self.rename_theme()
        result = self.ok("links", THEMES_NOTE, str(self.tree))
        self.assertEqual(len(result["broken"]), 34)
        self.assertEqual({(b["from"], b["heading"], b["kind"], b["new"]) for b in result["broken"]},
                         {(MANY, "Short Theme", "heading", True), (THEMES_NOTE, "Short Theme", "heading", True),
                          (TOOLS_MAP, "Short Theme", "heading", True)})
        self.assertEqual(sorted({b["line"] for b in result["broken"] if b["from"] == MANY}), list(range(8, 40)))
        self.assertIn("Brief Theme", result["headings"])
        self.assertNotEqual(self.staged_new_issues(), [])

    def test_repoint_rewrites_only_the_anchor_and_the_graph_validates(self):
        self.rename_theme()
        result = self.ok("repoint", THEMES_NOTE, str(self.tree), "--rename", "Short Theme", "Brief Theme")
        self.assertEqual((len(result["repointed"]), result["files"], result["left"]),
                         (34, [TOOLS_MAP, MANY, THEMES_NOTE], []))
        self.assertIn("Summary, see [[#Brief Theme]].", (self.tree / THEMES_NOTE).read_text(encoding="utf-8"))
        text = (self.tree / MANY).read_text(encoding="utf-8")
        self.assertEqual(text, MANY_LINKS.replace("#Short Theme", "#Brief Theme").replace("#Short%20Theme", "#Brief%20Theme"))
        self.assertIn("[[Tools-Thesis-Themes#Brief Theme|the short one]] and [[CS-Harness]]", text)
        self.assertEqual(self.ok("links", THEMES_NOTE, str(self.tree))["broken"], [])
        self.assertEqual(self.staged_new_issues(), [])

    def test_repoint_drops_the_anchor_of_a_removed_heading(self):
        self.put(self.tree, THEMES_NOTE, THEMES.replace("### Short Theme\n", "").replace("word " * 150, ""))
        result = self.ok("repoint", THEMES_NOTE, str(self.tree), "--rename", "Short Theme", "")
        text = (self.tree / MANY).read_text(encoding="utf-8")
        self.assertIn("- [[Tools-Thesis-Themes]] point 0\n", text)
        self.assertIn("[[Tools-Thesis-Themes|the short one]]", text)
        # the note's own [[#Short Theme]] cannot point at the note itself: it is left for a heading
        self.assertEqual([(x["from"], x["link"]) for x in result["left"]], [(THEMES_NOTE, "#Short Theme")])

    def test_repoint_refuses_a_heading_the_note_does_not_have(self):
        self.rename_theme()
        self.refused("repoint", THEMES_NOTE, str(self.tree), "--rename", "Short Theme", "No Such Heading",
                     why="not a heading")
        self.assertEqual((self.tree / MANY).read_text(encoding="utf-8"), MANY_LINKS)

    def test_map_line_changes_exactly_one_line_and_adds_no_link(self):
        line = "- [[Tools-Agent-Trust-Pyramid]] — trust in agent output"
        result = self.ok("map-line", NOTE, str(self.tree), "--map", MAP, "--line", "4", "--text", line)
        self.assertEqual((result["old"], result["new"]), ("[[Tools-Agent-Trust-Pyramid]]", line))
        self.assertEqual(self.git(self.tree, "diff", "--numstat", "--", MAP).split()[:2], ["1", "1"])
        self.assertIn(line + "\n", (self.tree / MAP).read_text(encoding="utf-8"))

    def test_map_line_refuses_a_new_link_a_lost_link_or_a_non_map(self):
        for args, why in ((["--map", MAP, "--line", "4", "--text", "[[Tools-Agent-Trust-Pyramid]] [[CS-Harness]]"], "new link"),
                          (["--map", MAP, "--line", "4", "--text", "trust pyramid"], "must still link"),
                          (["--map", MAP, "--line", "2", "--text", "x"], "does not link"),
                          (["--map", "111.cs/CS-Links-In.md", "--line", "8", "--text", "x"], "not a map")):
            with self.subTest(why=why):
                self.refused("map-line", NOTE, str(self.tree), *args, why=why)
        self.assertEqual(self.git(self.tree, "status", "--porcelain"), "")

    def test_commits_keeps_a_small_change_in_one_commit(self):
        self.rename_theme()
        self.ok("repoint", THEMES_NOTE, str(self.tree), "--rename", "Short Theme", "Brief Theme")
        result = self.ok("commits", THEMES_NOTE, str(self.tree))
        self.assertEqual((result["lines"]["note"], result["lines"]["links"], result["lines"]["map"], result["split"]),
                         (4, 64, 2, False))
        self.assertEqual(result["files"], {"links": [MANY], "map": [TOOLS_MAP], "backlinks": []})

    def add_backlink(self, path, line):
        self.put(self.tree, path, (self.tree / path).read_text(encoding="utf-8").replace("### Links\n", f"### Links\n{line}\n"))

    def test_commits_puts_a_new_link_to_the_note_in_its_own_backlinks_group(self):
        self.add_backlink("111.cs/CS-Harness.md", "- [[Tools-Agent-Trust-Pyramid]] trust in what the harness runs")
        result = self.ok("commits", NOTE, str(self.tree))
        self.assertEqual(result["files"], {"links": [], "map": [], "backlinks": ["111.cs/CS-Harness.md"]})
        self.assertEqual((result["lines"]["backlinks"], result["lines"]["links"], result["split"]), (1, 0, False))

    def test_commits_names_a_file_with_a_repoint_and_a_backlink_in_both_groups(self):
        self.rename_theme()
        self.ok("repoint", THEMES_NOTE, str(self.tree), "--rename", "Short Theme", "Brief Theme")
        self.add_backlink(MANY, "- [[Tools-Thesis-Themes]] the whole argument")
        result = self.ok("commits", THEMES_NOTE, str(self.tree))
        self.assertEqual(result["files"], {"links": [MANY], "map": [TOOLS_MAP], "backlinks": [MANY]})
        self.assertEqual((result["lines"]["links"], result["lines"]["backlinks"]), (0, 65))

    def test_commits_counts_a_link_gained_where_another_was_lost_as_a_backlink(self):
        path = "111.cs/CS-Links-In.md"
        text = (self.tree / path).read_text(encoding="utf-8").replace(" and [[Tools-Agent-Trust-Pyramid]].", ".")
        self.put(self.tree, path, text)
        self.add_backlink(path, "- [[Tools-Agent-Trust-Pyramid|the pyramid]] where trust is earned")
        result = self.ok("commits", NOTE, str(self.tree))
        self.assertEqual(result["files"], {"links": [], "map": [], "backlinks": [path]})  # no repoint there

    def numstat(self, *args):
        return sum(int(a) + int(d) for a, d, _ in (row.split("\t") for row in
                                                   self.git(self.tree, "diff", "--numstat", *args).splitlines()))

    def test_commits_splits_renames_and_links_from_the_rest_over_300_lines(self):
        body = "".join(f"字 line {i}\n" for i in range(260))
        self.put(self.tree, THEMES_NOTE, THEMES.replace("### Short Theme", "### Brief Theme")
                 .replace("### Links\n", body + "### Links\n"))
        self.ok("repoint", THEMES_NOTE, str(self.tree), "--rename", "Short Theme", "Brief Theme")
        self.ok("map-line", THEMES_NOTE, str(self.tree), "--map", TOOLS_MAP, "--line", "4",
                "--text", "- [[Tools-Thesis-Themes#Brief Theme]] themes, the brief one")
        self.assertTrue(self.ok("commits", THEMES_NOTE, str(self.tree))["split"])
        staged = self.ok("stage-renames", THEMES_NOTE, str(self.tree), "--rename", "Short Theme", "Brief Theme")
        self.assertEqual(staged["staged"], [THEMES_NOTE, TOOLS_MAP, MANY])
        self.assertEqual(self.git(self.tree, "show", f":{TOOLS_MAP}"),  # the repoint only, not the map line
                         "---\nType: structure\n---\n- [[Tools-Thesis-Themes#Brief Theme]] themes")
        self.assertEqual(self.git(self.tree, "show", f":{THEMES_NOTE}"),  # the heading and its self-link only
                         THEMES.replace("Short Theme", "Brief Theme").rstrip("\n"))
        first = self.numstat("--cached")
        self.git(self.tree, "commit", "-qm", "docs(links): repoint 32 links to Tools-Thesis-Themes's renamed headings")
        self.assertEqual(self.staged_new_issues(), [])  # stages the rest
        second = self.numstat("--cached")
        self.assertTrue(first < 300 and second < 300 and first + second > 300, (first, second))

    def test_stage_renames_keeps_a_removed_heading_until_the_second_commit(self):
        body = "".join(f"line {i}\n" for i in range(300))
        self.put(self.tree, THEMES_NOTE, THEMES.replace("### Short Theme\n" + "word " * 150 + "\n", "")
                 .replace("### Links\n", body + "### Links\n"))
        self.ok("repoint", THEMES_NOTE, str(self.tree), "--rename", "Short Theme", "Right Theme")
        self.ok("stage-renames", THEMES_NOTE, str(self.tree), "--rename", "Short Theme", "Right Theme")
        first = self.git(self.tree, "show", f":{THEMES_NOTE}")
        self.assertEqual((first.count("### Short Theme"), first.count("### Right Theme")), (1, 1))
        self.assertIn("[[#Right Theme]]", first)

    def test_stage_renames_refuses_while_a_link_stays_broken(self):
        self.rename_theme()
        self.refused("stage-renames", THEMES_NOTE, str(self.tree), "--rename", "Short Theme", "Brief Theme",
                     why="still break")
        self.assertEqual(self.git(self.tree, "diff", "--cached", "--name-only"), "")

    # --- carry ---

    def test_carry_copies_the_primary_copy_byte_for_byte(self):
        self.put(self.vault, NOTE, page("thesis", "My edit, 我的修改."))
        before = self.snapshot()
        result = self.ok("carry", NOTE, str(self.tree))
        self.assertEqual((result["carried"], result["identical"]), (True, True))
        self.assertEqual((self.tree / NOTE).read_bytes(), (self.vault / NOTE).read_bytes())
        self.assertEqual(self.snapshot(), before)
        again = self.ok("carry", NOTE, str(self.tree))
        self.assertEqual((again["carried"], again["identical"]), (False, True))

    def test_carry_never_overwrites_the_worktrees_own_edits(self):
        self.put(self.vault, NOTE, page("thesis", "My edit."))
        self.put(self.tree, NOTE, page("thesis", "The agent's edit."))
        self.refused("carry", NOTE, str(self.tree), why="edits of its own")
        self.assertIn("The agent's edit.", (self.tree / NOTE).read_text(encoding="utf-8"))

    def test_carry_refuses_when_the_note_changed_on_the_base_since(self):
        self.merge(page("thesis", "Merged elsewhere."))
        other = self.vault / ".claude/worktrees/docs-later"
        self.git(self.vault, "fetch", "-q", "origin")
        self.git(self.vault, "worktree", "add", "-q", "--detach", str(other), "origin/main")
        self.put(self.vault, NOTE, page("thesis", "My edit on the old base."))
        self.refused("carry", NOTE, str(other), why="carrying would undo that change")
        self.assertIn("Merged elsewhere.", (other / NOTE).read_text(encoding="utf-8"))

    def test_carry_needs_a_linked_worktree_of_this_vault(self):
        self.put(self.vault, NOTE, page("thesis", "My edit."))
        for where in (self.vault, Path(self.tmp.name) / "bin"):
            with self.subTest(where=where):
                self.refused("carry", NOTE, str(where), why="worktree")

    # --- land-check ---

    def test_land_check_fast_forwards_when_the_copy_is_what_merged(self):
        mine = page("thesis", "My edit, 我的修改.")
        self.put(self.vault, NOTE, mine)
        self.put(self.vault, ".obsidian/workspace.json", '{"open": 1}\n')
        self.ok("carry", NOTE, str(self.tree))
        self.merge(mine)
        inode = (self.vault / NOTE).stat().st_ino
        result = self.ok("land-check", NOTE)
        self.assertEqual((result["identical"], result["fast_forwarded"], result["restored"]), (True, True, True))
        self.assertEqual(self.git(self.vault, "rev-parse", "HEAD"), self.git(self.vault, "rev-parse", "origin/main"))
        self.assertEqual(self.git(self.vault, "status", "--porcelain"), "M .obsidian/workspace.json")
        self.assertEqual((self.vault / NOTE).read_text(encoding="utf-8"), mine)
        self.assertEqual((self.vault / NOTE).stat().st_ino, inode)  # staged, never rewritten

    def test_land_check_refuses_a_copy_that_diverged_and_touches_nothing(self):
        mine = page("thesis", "My edit.")
        self.put(self.vault, NOTE, mine)
        self.ok("carry", NOTE, str(self.tree))
        self.merge(mine)
        self.put(self.vault, NOTE, page("thesis", "My edit, and a later one."))
        before = self.snapshot()
        result = self.refused("land-check", NOTE, why="differs from what merged")
        self.assertIn("+My edit, and a later one.", result["difference"])
        self.assertIn("-My edit.", result["difference"])
        _, _, err = self.run_script("land-check", NOTE)
        self.assertIn("+My edit, and a later one.", err)
        self.assertEqual(self.snapshot(), before)

    def test_land_check_fast_forwards_a_clean_primary(self):
        self.merge(page("thesis", "The agent's edit."))
        result = self.ok("land-check", NOTE)
        self.assertEqual((result["dirty"], result["fast_forwarded"], result["restored"]), (False, True, False))
        self.assertIn("The agent's edit.", (self.vault / NOTE).read_text(encoding="utf-8"))
        self.assertEqual(self.git(self.vault, "status", "--porcelain"), "")

    def test_land_check_refuses_before_touching_when_another_file_blocks(self):
        mine = page("thesis", "My edit.")
        self.put(self.vault, NOTE, mine)
        self.ok("carry", NOTE, str(self.tree))
        self.put(self.tree, "111.cs/CS-Harness.md", page("atom", "Also changed by the PR."))
        self.merge(mine)
        self.put(self.vault, "111.cs/CS-Harness.md", page("atom", "Uncommitted here."))
        before = self.snapshot()
        result = self.refused("land-check", NOTE, why="would block the fast-forward")
        self.assertEqual(result["clash"], ["111.cs/CS-Harness.md"])
        self.assertEqual(self.snapshot(), before)

    def test_a_refused_fast_forward_puts_back_the_index_it_found(self):
        mine = page("thesis", "My edit.")
        self.put(self.vault, NOTE, page("thesis", "My staged draft."))
        self.git(self.vault, "add", NOTE)
        self.put(self.vault, NOTE, mine)  # status MM: the user's own staging stays theirs
        self.ok("carry", NOTE, str(self.tree))
        self.put(self.tree, "z.attachments/pic", "a file the PR adds\n")
        self.git(self.tree, "add", "z.attachments/pic")
        self.merge(mine)
        self.put(self.vault, "z.attachments/pic/inner.txt", "untracked, in the way\n")
        index = self.git(self.vault, "ls-files", "--stage", "--", NOTE)
        before = self.snapshot()
        code, result, _ = self.run_script("land-check", NOTE)
        self.assertEqual(code, 1, result)
        self.assertIn("git refused the fast-forward", result["error"])
        self.assertEqual(self.git(self.vault, "ls-files", "--stage", "--", NOTE), index)
        self.assertEqual(self.snapshot(), before)

    # --- case A on a dirty note: the hand edit lands as its own commit, the agent's on top ---

    def land_two_commits(self, mine, agent):
        self.put(self.vault, NOTE, mine)
        sha = self.ok("carry", NOTE, str(self.tree))["sha256"]
        self.put(self.tree, NOTE, agent)
        staged = self.ok("stage-carried", NOTE, str(self.tree), "--sha256", sha)
        self.assertEqual(self.git(self.tree, "show", f":{NOTE}"), mine.rstrip("\n"))
        self.assertEqual(self.git(self.tree, "rev-parse", f":{NOTE}"), staged["staged"])
        self.assertEqual((self.tree / NOTE).read_text(encoding="utf-8"), agent)
        self.git(self.tree, "commit", "-qm", "docs(tools): the hand edit")
        self.git(self.tree, "commit", "-qam", "docs(tools): the agent's edit")
        self.git(self.tree, "push", "-q", "origin", "HEAD:main")

    def test_land_check_updates_a_copy_that_merged_under_a_later_commit(self):
        mine, agent = page("thesis", "My typo fix."), page("thesis", "My typo fix. Then the split.")
        self.land_two_commits(mine, agent)
        result = self.ok("land-check", NOTE)
        self.assertEqual((result["superseded"], result["fast_forwarded"], result["restored"]), (True, True, True))
        self.assertEqual((self.vault / NOTE).read_text(encoding="utf-8"), agent)
        self.assertEqual(self.git(self.vault, "status", "--porcelain"), "")
        self.assertEqual(self.git(self.vault, "rev-parse", "HEAD"), self.git(self.vault, "rev-parse", "origin/main"))

    def test_land_check_still_refuses_a_copy_edited_again_after_the_carry(self):
        self.land_two_commits(page("thesis", "My typo fix."), page("thesis", "My typo fix. Then the split."))
        self.put(self.vault, NOTE, page("thesis", "My typo fix, and more typing."))
        before = self.snapshot()
        self.refused("land-check", NOTE, why="differs from what merged")
        self.assertEqual(self.snapshot(), before)

    def test_stage_carried_refuses_a_copy_changed_since_the_carry(self):
        self.put(self.vault, NOTE, page("thesis", "My edit."))
        sha = self.ok("carry", NOTE, str(self.tree))["sha256"]
        self.put(self.vault, NOTE, page("thesis", "My edit, typed on."))
        self.refused("stage-carried", NOTE, str(self.tree), "--sha256", sha, why="changed since the carry")
        self.refused("stage-carried", NOTE, str(self.tree), "--sha256", sha, "--rename", "Abstract", "Overview",
                     why="changed since the carry")
        self.assertEqual(self.git(self.tree, "diff", "--cached", "--name-only"), "")

    # --- note-refresh: the hand edit renamed a heading other notes link to ---

    def refresh_after_a_heading_rename(self, mine):
        """The user's edit `mine` of the thesis note, carried; then the refresh edits the worktree copy,
        repoints the links the edit broke, and adds a backlink to a note that also had a repoint."""
        self.put(self.vault, THEMES_NOTE, mine)
        sha = self.ok("carry", THEMES_NOTE, str(self.tree))["sha256"]
        self.put(self.tree, THEMES_NOTE, mine.replace("Model.", "A refreshed model."))
        self.add_backlink(MANY, "- [[Tools-Thesis-Themes]] the whole argument")
        return sha

    def test_stage_carried_lands_the_hand_edit_with_only_the_links_it_broke_repointed(self):
        mine = THEMES.replace("### Short Theme", "### Brief Theme")
        sha = self.refresh_after_a_heading_rename(mine)
        self.ok("repoint", THEMES_NOTE, str(self.tree), "--rename", "Short Theme", "Brief Theme")
        staged = self.ok("stage-carried", THEMES_NOTE, str(self.tree), "--sha256", sha,
                         "--rename", "Short Theme", "Brief Theme")
        self.assertEqual(staged["links"], [TOOLS_MAP, MANY])
        self.assertEqual(self.git(self.tree, "show", f":{THEMES_NOTE}"),  # the hand edit, its own link repointed
                         mine.replace("[[#Short Theme]]", "[[#Brief Theme]]").rstrip("\n"))
        self.assertEqual(self.git(self.tree, "show", f":{MANY}"),  # the repoint only: the backlink waits
                         MANY_LINKS.replace("#Short Theme", "#Brief Theme").replace("#Short%20Theme", "#Brief%20Theme")
                         .rstrip("\n"))
        self.assertEqual(self.git(self.tree, "show", f":{TOOLS_MAP}"),
                         "---\nType: structure\n---\n- [[Tools-Thesis-Themes#Brief Theme]] themes")
        self.assertEqual(self.staged_new_issues(stage_all=False), [])  # the ratchet passes the first commit

    def test_a_refresh_lands_in_three_commits_that_leave_nothing_behind(self):
        mine = THEMES.replace("### Short Theme", "### Brief Theme")
        sha = self.refresh_after_a_heading_rename(mine)
        self.ok("repoint", THEMES_NOTE, str(self.tree), "--rename", "Short Theme", "Brief Theme")
        self.assertEqual(self.ok("commits", THEMES_NOTE, str(self.tree), "--sha256", sha)["files"]["backlinks"], [MANY])
        self.ok("stage-carried", THEMES_NOTE, str(self.tree), "--sha256", sha, "--rename", "Short Theme", "Brief Theme")
        self.git(self.tree, "commit", "-qm", "docs(tools): the hand edit, its broken links repointed")
        self.git(self.tree, "add", "--", THEMES_NOTE)
        self.git(self.tree, "commit", "-qm", "docs(tools): the refresh")
        self.assertEqual(self.git(self.tree, "diff", "--numstat", "--", MANY).split()[:2], ["1", "0"])  # the backlink only
        self.git(self.tree, "add", "--", MANY)
        self.git(self.tree, "commit", "-qm", "docs(links): link 1 note to Tools-Thesis-Themes")
        self.assertEqual(self.git(self.tree, "status", "--porcelain"), "")
        self.assertEqual(self.git(self.tree, "show", f"HEAD~2:{THEMES_NOTE}"),
                         mine.replace("[[#Short Theme]]", "[[#Brief Theme]]").rstrip("\n"))

    def test_stage_carried_refuses_while_the_hand_edit_leaves_a_link_broken(self):
        mine = THEMES.replace("### Short Theme\n" + "word " * 150 + "\n", "")
        sha = self.refresh_after_a_heading_rename(mine)
        # the note's own [[#Short Theme]] cannot point at the note itself, so it stays broken
        self.refused("stage-carried", THEMES_NOTE, str(self.tree), "--sha256", sha, "--rename", "Short Theme", "",
                     why="still break")
        self.assertEqual(self.git(self.tree, "diff", "--cached", "--name-only"), "")


if __name__ == "__main__":
    unittest.main()
