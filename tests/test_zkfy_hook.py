"""bin/zkfy-hook, which Codex runs from ~/.codex/hooks.json: the two hook scripts by a fixed name, and Codex's
apply_patch events handed to them one file at a time. Run: python3 -B -m unittest discover -s tests -p 'test_zkfy_hook.py' -v"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).parents[1]


class ZkfyHookTest(unittest.TestCase):
    """bin/zkfy-hook: the fixed name Codex's ~/.codex/hooks.json calls."""
    NOTE = "---\nType: literature\nCategories: [CS]\n---\nx\n"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="zkfy hook ")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.session = self.tmp / "session dir"  # no vault layout: the guard redirects a new note
        self.session.mkdir()
        self.event = json.dumps({"tool_name": "Write", "cwd": str(self.session),
                                 "tool_input": {"file_path": str(self.session / "new.md"), "content": self.NOTE}})

    def run_command(self, command, *args):
        return subprocess.run([str(command), *args], input=self.event, capture_output=True, text=True, cwd=self.session)

    def assert_same_as_script(self, command, verb, script):
        direct = subprocess.run([str(ROOT / "hooks" / script)], input=self.event, capture_output=True, text=True, cwd=self.session)
        via = self.run_command(command, verb)
        self.assertEqual((via.returncode, via.stderr), (direct.returncode, direct.stderr))
        self.assertEqual(json.loads(via.stdout or "{}"), json.loads(direct.stdout or "{}"))
        return via.stdout

    def test_each_verb_gives_the_scripts_own_output(self):
        guard = self.assert_same_as_script(ROOT / "bin/zkfy-hook", "guard", "validate-zk-structure.sh")
        self.assertIn("updatedInput", guard)  # the check ran, it did not just print nothing
        self.assert_same_as_script(ROOT / "bin/zkfy-hook", "reminder", "signal-index-update.sh")

    def test_it_finds_the_plugin_through_a_symlink_and_a_chain_of_them(self):
        links = self.tmp / "link dir"
        links.mkdir()
        first = links / "first"
        os.symlink(ROOT / "bin/zkfy-hook", first)
        second = links / "zkfy-hook"
        os.symlink("first", second)  # relative, as a person might make it
        self.assert_same_as_script(first, "guard", "validate-zk-structure.sh")
        self.assert_same_as_script(second, "guard", "validate-zk-structure.sh")

    def test_it_runs_from_a_plugin_folder_whose_name_has_a_space(self):
        plugin = self.tmp / "my plugin"
        for folder in ("bin", "hooks", "scripts"):
            shutil.copytree(ROOT / folder, plugin / folder, symlinks=True)
        link = self.tmp / "bin dir" / "zkfy-hook"
        link.parent.mkdir()
        os.symlink(plugin / "bin/zkfy-hook", link)
        for command in (plugin / "bin/zkfy-hook", link):
            self.assert_same_as_script(command, "guard", "validate-zk-structure.sh")

    def test_an_unknown_argument_prints_usage_and_exits_64(self):
        for args in (("nope",), ()):
            done = self.run_command(ROOT / "bin/zkfy-hook", *args)
            self.assertEqual((done.returncode, done.stdout), (64, ""))
            self.assertIn("usage: zkfy-hook", done.stderr)


class CodexPatchTest(unittest.TestCase):
    """Codex sends a patch in tool_input.command, which may touch several files, and no file_path."""
    NOTE = "+---\n+Type: literature\n+Categories: [CS]\n+---\n+x\n"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.vault = self.tmp / "vault"
        for folder in ("docs/knowledge", "111.cs", "raw"):
            (self.vault / folder).mkdir(parents=True)
        (self.vault / "docs/knowledge/scope.json").write_text('{"version": 1, "domains": {"cs": "111.cs"}}')
        self.plain = self.tmp / "plain"
        self.plain.mkdir()

    def ask(self, verb, cwd, *sections):
        command = "*** Begin Patch\n" + "".join(sections) + "*** End Patch\n"
        event = {"tool_name": "apply_patch", "cwd": str(cwd), "tool_input": {"command": command}}
        done = subprocess.run([str(ROOT / "bin/zkfy-hook"), verb], input=json.dumps(event), capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return json.loads(done.stdout)["hookSpecificOutput"] if done.stdout else {}

    def added(self, path):
        return f"*** Add File: {path}\n{self.NOTE}"

    def test_a_patch_is_refused_when_any_of_its_files_is(self):
        self.assertEqual(self.ask("guard", self.vault, self.added("111.cs/CS-Ok.md")), {})
        moved = "*** Update File: 111.cs/a.md\n*** Move to: raw/a.md\n@@\n-a\n+b\n"
        for sections in ((self.added("raw/S.md"),), (self.added("111.cs/CS-Ok.md"), self.added("raw/S.md")),
                         (self.added(self.vault / "raw/S.md"),), (moved,)):
            self.assertEqual(self.ask("guard", self.vault, *sections).get("permissionDecision"), "deny", sections)

    def test_a_new_note_outside_a_vault_moves_to_output_and_the_rest_of_the_patch_stays(self):
        other = "*** Update File: old.md\n@@\n-a\n+b\n"
        said = self.ask("guard", self.plain, self.added("new.md"), other)
        self.assertEqual(said["permissionDecision"], "allow")
        self.assertEqual(said["updatedInput"], {"command": "*** Begin Patch\n" + self.added("output/new.md") + other + "*** End Patch\n"})
        self.assertIn("no vault structure", said["additionalContext"])

    def test_only_the_path_of_a_moved_note_changes(self):
        crlf = self.added("new.md ").replace("\n", "\r\n")
        command = self.ask("guard", self.plain, crlf)["updatedInput"]["command"]
        self.assertEqual(command, "*** Begin Patch\n" + crlf.replace("new.md", "output/new.md") + "*** End Patch\n")
        twice = self.ask("guard", self.plain, self.added("a/n.md"), self.added("b/n.md"))["updatedInput"]["command"]
        self.assertEqual(twice, "*** Begin Patch\n" + self.added("output/n.md") + self.added("b/n.md") + "*** End Patch\n")

    def test_an_event_it_cannot_read_passes_in_silence(self):
        for text in ("", "not json", "[]", "null", '{"tool_name": "apply_patch"}',
                     '{"tool_name": "apply_patch", "tool_input": {"command": 7}}'):
            for verb in ("guard", "reminder"):
                done = subprocess.run([str(ROOT / "bin/zkfy-hook"), verb], input=text, capture_output=True, text=True)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""), (text, verb))

    def test_a_script_that_fails_for_one_file_still_lets_the_others_be_judged(self):
        plugin = self.tmp / "copy"
        for folder in ("bin", "hooks", "scripts"):
            shutil.copytree(ROOT / folder, plugin / folder)
        script = plugin / "hooks/validate-zk-structure.sh"
        script.write_text("#!/usr/bin/env bash\ninput=$(cat)\ncase $input in *broken*) echo oops; exit 1;; esac\n"
                          + script.read_text().replace("input=$(cat)", "", 1))
        command = "*** Begin Patch\n" + self.added("111.cs/broken.md") + self.added("raw/S.md") + "*** End Patch\n"
        event = {"tool_name": "apply_patch", "cwd": str(self.vault), "tool_input": {"command": command}}
        done = subprocess.run([str(plugin / "bin/zkfy-hook"), "guard"], input=json.dumps(event), capture_output=True, text=True)
        self.assertEqual(json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_a_file_that_is_no_note_is_left_alone(self):
        self.assertEqual(self.ask("guard", self.plain, "*** Add File: new.md\n+# Readme\n", "*** Delete File: x.py\n"), {})

    def test_the_reminder_names_every_note_of_the_patch(self):
        text = self.ask("reminder", self.vault, self.added("111.cs/CS-One.md"), self.added("111.cs/CS-Two.md"))["additionalContext"]
        self.assertIn("CS-One.md", text)
        self.assertIn("CS-Two.md", text)


if __name__ == "__main__":
    unittest.main()
