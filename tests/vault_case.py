"""A temporary vault for the tests of a script that lands: spaces and CJK in its path, the real ratchet
hook, a bare origin, and the `agent-flow` of agent_flow.py."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import agent_flow  # noqa: E402

ROOT = Path(__file__).parents[1]
KNOWLEDGE = ROOT / "scripts/knowledge.py"


def kill_in(git_folder, hook_name, command, env):
    """Run `command` and kill it, with every process it started, while git runs `hook_name` in `git_folder`."""
    hook = Path(git_folder) / "hooks" / hook_name
    pid, works = Path(git_folder) / "victim", hook.read_text() if hook.exists() else None
    hook.write_text(f'#!/bin/sh\nwhile [ ! -s "{pid}" ]; do sleep 0.05; done\nkill -9 -- -$(cat "{pid}")\nsleep 5\n')
    hook.chmod(0o755)
    p = subprocess.Popen(command, env=env, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pid.write_text(str(p.pid))
    code = p.wait()
    pid.unlink()
    if works is None:
        hook.unlink()
    else:
        hook.write_text(works)
    return code


class VaultCase(unittest.TestCase):
    SCRIPT = None  # the script under test, from the plugin's root
    FILES = {}     # the vault as first committed: {path: text, or bytes}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="vault 空間 ")
        self.base = base = Path(self.tmp.name).resolve()
        self.vault, self.origin = base / "CS 筆記 vault", base / "origin.git"
        ident = {f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER")
                 for what, value in (("NAME", "Vault Test"), ("EMAIL", "test@example.invalid"))}
        self.env = {**agent_flow.install(base), **ident}
        self.git(base, "init", "-q", "--bare", "-b", "main", str(self.origin))
        self.git(base, "init", "-q", "-b", "main", str(self.vault))
        for name, content in self.FILES.items():
            self.put(name, content)
        self.build(self.vault)
        self.git(self.vault, "add", ".")
        self.git(self.vault, "commit", "-qm", "fixture")  # before the hook: the fixture's own defects are its baseline
        self.hook(self.vault / ".git/hooks/pre-commit",
                  f'exec "{sys.executable}" -B "{KNOWLEDGE}" --vault "$(git rev-parse --show-toplevel)" hook --mode ratchet')
        self.git(self.vault, "remote", "add", "origin", str(self.origin))
        self.git(self.vault, "push", "-q", "-u", "origin", "main")
        self.git(self.vault, "remote", "set-head", "origin", "main")

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, content, root=None):
        p = (root or self.vault) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))

    def read(self, name):
        return (self.vault / name).read_text(encoding="utf-8")

    def hook(self, path, command):
        path.write_text(f"#!/bin/sh\n{command}\n")
        path.chmod(0o755)
        return path

    def build(self, root):
        subprocess.run([sys.executable, "-B", str(KNOWLEDGE), "--vault", str(root), "build"], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def git(self, cwd, *args):
        p = subprocess.run(["git", "-C", str(cwd), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           text=True, env=getattr(self, "env", os.environ))
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def run_script(self, *args):
        p = subprocess.run([sys.executable, "-B", str(ROOT / self.SCRIPT), "--vault", str(self.vault), *args],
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

    def message(self, subject, large=""):
        path = self.base / "message.txt"
        path.write_text(f"{subject}\n\nWhy: test.\nScope: a note\nVerified: by hand\n"
                        + (f"Large-commit: {large}\n" if large else ""), encoding="utf-8")
        return str(path)

    def holds(self):
        """HEAD, the porcelain status and every file's bytes and mode: what a refusal must leave as it was."""
        files = {p.relative_to(self.vault).as_posix(): (p.read_bytes(), p.stat().st_mode)
                 for p in self.vault.rglob("*") if p.is_file() and ".git" not in p.relative_to(self.vault).parts}
        return self.git(self.vault, "rev-parse", "HEAD"), self.git(self.vault, "status", "--porcelain"), files

    def origin_main(self):
        return self.git(self.origin, "rev-parse", "main")

    def elsewhere(self, files):
        """Another machine pushes one commit to origin's main: `files`, and the catalogs its hook rebuilds."""
        clone = self.base / "clone"
        self.git(self.base, "clone", "-q", str(self.origin), str(clone))
        for name, content in files.items():
            self.put(name, content, clone)
        self.build(clone)
        self.git(clone, "add", ".")
        self.git(clone, "commit", "-qm", "other: change elsewhere")
        self.git(clone, "push", "-q", "origin", "HEAD:main")
