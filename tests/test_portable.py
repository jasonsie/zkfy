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
TYPES = {"create": ["clip", "land", "zkfy"], "read": ["query"], "update": ["mv"], "delete": ["rm"], "vault": ["index", "lint"]}
MOVED = ["note_land.py", "clip_note.py", "note_update.py", "note_delete.py", "scripts/landing.py", "scripts/checkout.py", "scripts/proposals.py",
         "knowledge-hook.py", "validate-zk-structure", "signal-index-update"]
AGENTS_GONE = ["conceptual-modeler-agent", "markdown-file-agent", "obsidian-formatter-agent", "video-agent", "zettelkasten-agent",
               "cross-pollinator-agent", "diagram-agent"]
GONE = ["clip-to-zk", "source-to-zk", "zk-note", "notion-to-zk", "query-to-note", "note-land", *AGENTS_GONE, "note-update", "note-delete", "vault-lint", "vault-index", "terminal-colors", "x-learn-study-sop", "vault-reorg"]
SKILLS = sorted(ROOT.glob("skills/**/SKILL.md"))
TEXTS = [f for folder in ("skills", "sources", "tools", "git") for f in sorted((ROOT / folder).rglob("*.md"))]
LIMIT = 24000  # Antigravity reads only the first 24000 bytes of a skill


def frontmatter(path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, f"{path}: no frontmatter"
    return yaml.safe_load(m.group(1)), len(text.encode("utf-8")), text


class PortableTest(unittest.TestCase):
    def test_every_skill_parses_strictly_and_is_named_after_its_folder(self):
        for f in SKILLS:
            with self.subTest(skill=f.parent.name):
                data, size, _ = frontmatter(f)
                self.assertEqual(data.get("name"), f.parent.name)
                self.assertTrue(data.get("description"))
                self.assertLess(size, LIMIT)

    def test_skills_sit_in_the_folder_of_their_type(self):
        self.assertEqual(sorted(str(f.parent.relative_to(ROOT / "skills")) for f in SKILLS),
                         sorted(f"{kind}/{name}" for kind, names in TYPES.items() for name in names))

    def test_the_manifests_name_every_type_folder(self):
        """Codex and Pi search all of skills/; Claude Code and Antigravity look one folder deep, and where the manifest says."""
        folders = [f"./skills/{kind}/" for kind in TYPES]
        for manifest in (".claude-plugin/plugin.json", ".antigravity-plugin/plugin.json"):
            self.assertEqual(json.loads((ROOT / manifest).read_text()).get("skills"), folders, manifest)

    def test_a_skill_finds_the_plugins_root_from_its_own_depth(self):
        words = {2: "two", 3: "three"}
        for f in SKILLS:
            text = f.read_text(encoding="utf-8")
            if "<zkfy-root>" in text:
                self.assertEqual(set(re.findall(r"(\w+) levels\s+above", text)),
                                 {words[len(f.parent.relative_to(ROOT).parts)]}, f)

    def test_no_text_names_a_skill_that_is_gone(self):
        """docs/ADR and docs/plans keep the names of their time; TODO.md holds ideas. `refs/note-...` are stored runs."""
        files = [ROOT / name for name in ("README.md", "AGENTS.md", "GLOSSARY.md", "docs/CODEMAPS/plugin.md")]
        for folder in ("skills", "sources", "tools", "git", "scripts", "hooks", "bin", "extensions"):
            files += [f for f in (ROOT / folder).rglob("*") if f.is_file() and f.suffix != ".pyc"]
        found = [f"{f.relative_to(ROOT)}: {name}" for f in files for name in GONE
                 if re.search(rf"(?<!refs/)(?<!\.){name}(?![\w-]*\.md)", f.read_text(encoding="utf-8"))]
        found += [f"{f.relative_to(ROOT)}: {name}" for f in files for name in MOVED if name in f.read_text(encoding="utf-8")]
        self.assertEqual(found, [])

    def test_no_agents_folder(self):
        """A subagent reads the file of the layer it works for; an agent entry would load into every session."""
        self.assertFalse((ROOT / "agents").exists())

    def test_no_text_relies_on_claudes_path_variable(self):
        for f in TEXTS:
            self.assertNotIn("CLAUDE_PLUGIN_ROOT", f.read_text(encoding="utf-8"), f)

    def test_each_tool_has_its_folder_and_git_has_its_own(self):
        found = {folder: sorted(str(f.relative_to(ROOT / folder)) for f in (ROOT / folder).rglob("*")
                                if f.is_file() and f.suffix != ".pyc") for folder in ("sources", "tools", "git")}
        self.assertEqual(found, {
            "sources": ["capture.md", "file.md", "notion.md", "question.md", "video.md", "web.md"],
            "tools": ["diagram/ascii.md", "diagram/canvas.md", "diagram/canvas.py", "diagram/diagram.md",
                      "diagram/draw.md", "diagram/picture.md", "diagram/picture.py", "links/backlinks.md", "links/links.md",
                      "links/proposals.py", "links/relink.py", "lint/lint.md", "metadata/discover.md", "metadata/metadata.md"],
            "git": ["attempt.py", "checkout.py", "landing.py", "message.md"]})

    def test_what_a_subagent_reads_is_no_agent_and_fits(self):
        for f in (f for f in TEXTS if f.name != "SKILL.md" and "references" not in f.parts):
            text = f.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("# "), f)
            self.assertLess(len(text.encode("utf-8")), LIMIT, f)

    def test_only_the_web_source_calls_web_clipper(self):
        """Its options and exit codes are the web-clipper skill's to explain; one file holds what a run does with them."""
        for f in TEXTS:
            called = re.findall(r"web-clipper (?:\"|--|<|…)", f.read_text(encoding="utf-8"))
            self.assertEqual(bool(called), f == ROOT / "sources/web.md", f)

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
        for key in ("name", "version", "description", "author", "license", "keywords"):
            self.assertEqual(codex[key], claude[key], key)
        self.assertTrue(re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", agy["name"]))
        entries = [e for e in market["plugins"] if e["name"] == claude["name"]]
        self.assertEqual(len(entries), 1)
        self.assertNotIn("version", entries[0], "one version, in plugin.json")
        self.assertEqual(entries[0]["source"], "./")

    def test_no_manifest_declares_a_tool_zkfy_can_run_without(self):
        """Claude Code loads no skill of a plugin whose declared dependency is absent: scripts/needs.py checks instead."""
        self.assertNotIn("dependencies", json.loads((ROOT / ".claude-plugin/plugin.json").read_text()))
        self.assertNotIn("allowCrossMarketplaceDependenciesOn",
                         json.loads((ROOT / ".claude-plugin/marketplace.json").read_text()))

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
        verbs = {"guard.sh": "guard", "reminder.sh": "reminder"}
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
        agy_tools = {"write_file", "edit_file", "read_file", "run_command"}  # it matches verbatim: a retired name never fires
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

    def test_plugin_paths_named_in_any_layer_exist(self):
        for f in TEXTS:
            for ref in re.findall(r"<zkfy-root>/([\w./-]*\w)", f.read_text(encoding="utf-8")):
                self.assertTrue((ROOT / ref).exists(), f"{f.relative_to(ROOT)}: {ref} missing")
        for f in TEXTS:
            for ref in re.findall(r"`((?:agents|sources|tools|docs/ADR|reference)/[^`\s<>]+\.md)`", f.read_text(encoding="utf-8")):
                self.assertFalse(ref.startswith("reference/"), f"{f.stem}: reference/ is gitignored")
                self.assertTrue((ROOT / ref).exists(), f"{f.stem}: {ref} missing")


if __name__ == "__main__":
    unittest.main()
