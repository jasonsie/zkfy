"""The portable-plugin invariants: what Claude Code, Codex, Pi and Antigravity need to load this
plugin as shipped. Run: python3 -B -m unittest discover -s tests -p 'test_portable.py' -v"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

import yaml

ROOT = Path(__file__).parents[1]
LIMIT = 24000  # Antigravity reads only the first 24000 bytes of a skill or agent file


def frontmatter(path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, f"{path}: no frontmatter"
    return yaml.safe_load(m.group(1)), len(text.encode("utf-8")), text


class PortableTest(unittest.TestCase):
    def test_every_skill_parses_strictly_and_is_named_after_its_folder(self):
        skills = sorted(ROOT.glob("skills/*/SKILL.md"))
        self.assertGreaterEqual(len(skills), 10)
        for f in skills:
            with self.subTest(skill=f.parent.name):
                data, size, _ = frontmatter(f)
                self.assertEqual(data.get("name"), f.parent.name)
                self.assertTrue(data.get("description"))
                self.assertLess(size, LIMIT)

    def test_every_agent_parses_strictly_and_inherits_the_model(self):
        agents = sorted(ROOT.glob("agents/*.md"))
        self.assertEqual(len(agents), 8)
        for f in agents:
            with self.subTest(agent=f.stem):
                data, size, _ = frontmatter(f)
                self.assertEqual(data.get("model", "inherit"), "inherit")
                self.assertLess(size, LIMIT)

    def test_skill_and_agent_text_never_relies_on_claudes_path_variable(self):
        for f in list(ROOT.glob("skills/**/*.md")) + list(ROOT.glob("agents/*.md")):
            self.assertNotIn("CLAUDE_PLUGIN_ROOT", f.read_text(encoding="utf-8"), f)

    def test_no_commands_folder(self):
        self.assertFalse((ROOT / "commands").exists())

    def test_hook_commands_quote_the_path_variable(self):
        hooks = json.loads((ROOT / "hooks/claude.json").read_text())
        for entries in hooks["hooks"].values():
            for entry in entries:
                for h in entry["hooks"]:
                    self.assertTrue(h["command"].startswith('"${CLAUDE_PLUGIN_ROOT}/'), h["command"])

    def test_manifests_agree(self):
        claude = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
        agy = json.loads((ROOT / ".antigravity-plugin/plugin.json").read_text())
        market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
        self.assertEqual((agy["name"], agy["version"]), (claude["name"], claude["version"]))
        codex = json.loads((ROOT / ".codex-plugin/plugin.json").read_text())
        for key in ("name", "version", "description", "author", "license"):
            self.assertEqual(codex[key], claude[key], key)
        self.assertTrue(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", agy["name"]))
        entries = [e for e in market["plugins"] if e["name"] == claude["name"]]
        self.assertEqual(len(entries), 1)
        self.assertNotIn("version", entries[0], "one version, in plugin.json")
        self.assertEqual(entries[0]["source"], "./")

    def test_codex_manifest_loads_skills_and_the_server_but_no_hooks(self):
        codex = json.loads((ROOT / ".codex-plugin/plugin.json").read_text())
        self.assertEqual((codex["skills"], codex["mcpServers"]), ("./skills/", "./.mcp.json"))
        self.assertEqual(codex["hooks"], [])
        self.assertFalse((ROOT / "hooks/hooks.json").exists(), "Codex loads that name whatever its manifest says")
        claude = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
        self.assertEqual(claude["hooks"], "./hooks/claude.json")

    def test_codex_hooks_run_the_same_scripts_on_the_same_events_and_matchers(self):
        claude = json.loads((ROOT / "hooks/claude.json").read_text())["hooks"]
        codex = json.loads((ROOT / "hooks/codex.json").read_text())["hooks"]
        self.assertEqual(set(codex), set(claude))
        verbs = {"validate-zk-structure.sh": "guard", "signal-index-update.sh": "reminder"}
        for event, entries in claude.items():
            self.assertEqual(len(codex[event]), len(entries), event)
            for entry, codex_entry in zip(entries, codex[event]):
                self.assertEqual(codex_entry["matcher"], entry["matcher"])
                (script,) = [Path(h["command"].strip('"')).name for h in entry["hooks"]]
                (command,) = [h["command"] for h in codex_entry["hooks"]]
                self.assertEqual(command, f"~/.local/bin/zkfy-hook {verbs[script]} || true")

    def test_mcp_servers_match_across_formats(self):
        claude = json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]
        agy = json.loads((ROOT / "mcp_config.json").read_text())["mcpServers"]
        self.assertEqual(set(claude), set(agy))
        for name, server in claude.items():
            self.assertEqual(server["url"], agy[name].get("serverUrl") or agy[name].get("url"))

    def test_antigravity_hooks_run_the_scripts_claude_runs_by_relative_path(self):
        claude = json.loads((ROOT / "hooks/claude.json").read_text())["hooks"]
        scripts = {Path(h["command"].strip('"')).name for entries in claude.values() for e in entries for h in e["hooks"]}
        agy_tools = {"write_to_file", "replace_file_content", "multi_replace_file_content", "run_command",
                     "view_file", "list_dir", "find_by_name", "grep_search"}
        seen = set()
        for group, events in json.loads((ROOT / "hooks.json").read_text()).items():
            self.assertTrue(re.fullmatch(r"[a-z0-9-]+", group), group)
            for event, entries in events.items():
                if event == "enabled":
                    continue
                self.assertIn(event, ("PreToolUse", "PostToolUse"))
                for entry in entries:
                    self.assertTrue(set(entry["matcher"].split("|")) <= agy_tools, entry["matcher"])
                    for h in entry["hooks"]:
                        self.assertTrue(h["command"].startswith("./hooks/"), h["command"])
                        self.assertNotIn("PLUGIN_ROOT", h["command"])
                        script = ROOT / h["command"][2:]
                        self.assertTrue(os.access(script, os.X_OK), script)
                        seen.add(script.name)
        self.assertTrue(seen)
        self.assertTrue(seen <= scripts, seen - scripts)  # the same scripts; PostToolUse is Claude's channel only

    def test_pi_extension_runs_the_same_scripts_and_registers_the_same_server(self):
        text = (ROOT / "extensions/zkfy.ts").read_text(encoding="utf-8")
        claude = json.loads((ROOT / "hooks/claude.json").read_text())["hooks"]
        for script in {Path(h["command"].strip('"')).name for entries in claude.values() for e in entries for h in e["hooks"]}:
            self.assertIn(f'"{script}"', text, script)
        servers = json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]
        self.assertEqual(re.search(r'url: "([^"]+)"', text).group(1), servers["notion"]["url"])
        self.assertIn("registerMcpServer(NOTION.name", text)
        self.assertNotIn("CLAUDE_PLUGIN_ROOT", text)

    def test_bin_commands_are_executable_scripts(self):
        files = sorted((ROOT / "bin").iterdir())
        self.assertTrue(files)
        for f in files:
            self.assertTrue(os.access(f, os.X_OK), f)
            self.assertTrue(f.read_text().startswith("#!"), f)

    def test_plugin_paths_named_in_skills_and_agents_exist(self):
        for f in ROOT.glob("skills/*/SKILL.md"):
            for ref in re.findall(r"`<zkfy-root>/([^`\s<>]+)`", f.read_text(encoding="utf-8")):
                if "…" in ref:  # the placeholder in the paths note
                    continue
                self.assertTrue((ROOT / ref).exists(), f"{f.parent.name}: {ref} missing")
        for f in ROOT.glob("agents/*.md"):
            for ref in re.findall(r"`((?:agents|docs|reference)/[^`\s<>]+\.md)`", f.read_text(encoding="utf-8")):
                self.assertFalse(ref.startswith("reference/"), f"{f.stem}: reference/ is gitignored")
                self.assertTrue((ROOT / ref).exists(), f"{f.stem}: {ref} missing")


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
        self.assertEqual((via.returncode, via.stdout, via.stderr), (direct.returncode, direct.stdout, direct.stderr))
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


if __name__ == "__main__":
    unittest.main()
