"""The check on the outside tools, scripts/needs.py, against plugins made up here."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import needs  # noqa: E402


class NeedsTest(unittest.TestCase):
    """Each test has a PATH of its own; `install` fills it the way agent-setup does, with a link into a bundle."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.path = self.base / "path"
        self.path.mkdir()
        patch = mock.patch.dict(os.environ, {"PATH": str(self.path)})
        patch.start()
        self.addCleanup(patch.stop)

    def install(self, tool, version, manifest=None):
        plugin = self.base / f"{tool}-{version}"
        command = plugin / "bin" / tool
        command.parent.mkdir(parents=True)
        command.write_text("#!/bin/sh\nexit 0\n")
        command.chmod(0o755)
        (plugin / ".claude-plugin").mkdir()
        (plugin / ".claude-plugin" / "plugin.json").write_text(
            json.dumps({"name": tool, "version": version}) if manifest is None else manifest)
        (self.path / tool).symlink_to(command)

    def test_a_missing_tool_is_refused_with_the_fix(self):
        said = needs.refusal("agent-flow")
        self.assertIn("agent-flow is not installed", said)
        self.assertIn(needs.OLDEST["agent-flow"], said)
        self.assertIn("https://github.com/jasonsie/agent-flow", said)

    def test_a_too_old_tool_is_refused_with_both_versions(self):
        self.install("web-clipper", "2.2.9")
        said = needs.refusal("web-clipper")
        self.assertIn("web-clipper 2.2.9 is too old", said)
        self.assertIn(needs.OLDEST["web-clipper"], said)

    def test_the_oldest_and_every_newer_version_pass(self):
        for version in (needs.OLDEST["agent-flow"], "0.2.10", "0.10.0", "1.0.0", "12.0.0-rc.1"):
            with self.subTest(version):
                self.install("agent-flow", version)
                self.assertIsNone(needs.refusal("agent-flow"))
                (self.path / "agent-flow").unlink()

    def test_a_version_that_cannot_be_read_does_not_stop_a_run(self):
        for case, manifest in enumerate(("not json", "[]", "{}", '{"name": "agent-flow", "version": "dev"}',
                                         '{"name": "another-plugin", "version": "0.0.1"}')):
            with self.subTest(manifest):
                self.install("agent-flow", f"case-{case}", manifest)
                self.assertIsNone(needs.refusal("agent-flow"))
                (self.path / "agent-flow").unlink()
        command = self.path / "agent-flow"
        command.write_text("#!/bin/sh\nexit 0\n")
        command.chmod(0o755)
        self.assertIsNone(needs.refusal("agent-flow"), "a command outside any plugin")

    def test_the_command_a_skill_runs(self):
        run = lambda *tools: subprocess.run([sys.executable, "-B", str(ROOT / "scripts" / "needs.py"), *tools],
                                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        missing = run("web-clipper")
        self.assertEqual((missing.returncode, missing.stdout), (1, ""))
        self.assertIn("web-clipper is not installed", missing.stderr)
        self.install("web-clipper", needs.OLDEST["web-clipper"])
        found = run("web-clipper")
        self.assertEqual((found.returncode, found.stdout, found.stderr), (0, "", ""))
        self.assertEqual(run("no-such-tool").returncode, 2)


if __name__ == "__main__":
    unittest.main()
