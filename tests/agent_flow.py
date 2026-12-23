"""An `agent-flow` for the tests of a landing: the stand-in beside this file, or the real one.

AGENT_FLOW_CHECKOUT=<an agent-flow checkout> runs the same tests against its `agent-flow land`, with its own
stand-in for gh. Do that when either side of the contract changes.
"""
import json
import os
from pathlib import Path
import sys

CHECKOUT = os.environ.get("AGENT_FLOW_CHECKOUT")


def _command(path, log, target):
    path.write_text(f'#!/bin/sh\necho "{path.name} $*" >> "{log}"\n{target}\n')
    path.chmod(0o755)


def install(base):
    """Put `agent-flow` and `gh` in `base`/bin and return the environment to run with. `base` holds
    origin.git; the calls are logged in `base`/tool-calls.log."""
    folder, log = base / "bin", base / "tool-calls.log"
    folder.mkdir()
    if CHECKOUT:
        _command(folder / "agent-flow", log, f'exec "{CHECKOUT}/bin/agent-flow" "$@"')
        _command(folder / "gh", os.devnull, f'exec "{sys.executable}" "{CHECKOUT}/scripts/tests/fake_gh.py" "$@"')
        (base / "token").touch()  # the reviewer account is signed in
    else:
        _command(folder / "agent-flow", log, f'exec "{sys.executable}" -B "{Path(__file__).with_name("fake_agent_flow.py")}" "$@"')
        _command(folder / "gh", log, "exit 97")  # zkfy never calls it
    return {**os.environ, "PATH": f"{folder}{os.pathsep}{os.environ['PATH']}", "FAKE_GH": str(base),
            "WORKTREE_GUARD_STATE": str(base / "guard-state")}


def outdate(base, env):
    """Make the installed `agent-flow` part of a plugin older than any zkfy accepts."""
    manifest = base / ".claude-plugin" / "plugin.json"
    manifest.parent.mkdir()
    manifest.write_text(json.dumps({"name": "agent-flow", "version": "0.1.0"}))


def remove(base, env):
    """Take `agent-flow` off the PATH of `env`, this machine's own one too."""
    (base / "bin" / "agent-flow").unlink()
    env["PATH"] = os.pathsep.join(folder for folder in env["PATH"].split(os.pathsep)
                                  if not (Path(folder) / "agent-flow").exists())


def calls(base, start=""):
    log = base / "tool-calls.log"
    return [line for line in log.read_text().splitlines() if line.startswith(start)] if log.exists() else []
