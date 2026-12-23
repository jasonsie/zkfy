#!/usr/bin/env python3
"""The outside tools zkfy plugs in, each with the oldest version that works. This list is the only one.

`needs.py <tool>` exits 0 when the tool is there and new enough; otherwise it exits 1 and says what to do.
No plugin manifest declares these tools: Claude Code loads nothing of a plugin whose declared dependency is
absent, not even what never uses it (docs/ADR/0013-tools-checked-at-the-start.md).

Python 3.9+, the standard library only.
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys

OLDEST = {"agent-flow": "0.2.0", "web-clipper": "2.3.0"}


def refusal(tool):
    """Why `tool` cannot be used here and what to do about it; None when it can."""
    command = shutil.which(tool)
    if not command:
        problem = f"{tool} is not installed"
    else:
        version = version_of(tool, command)
        if version is None or numbers(version) >= numbers(OLDEST[tool]):
            return None
        problem = f"{tool} {version} is too old"
    return (f"{problem}; zkfy needs {tool} {OLDEST[tool]} or later. Run `agent-setup update`, or install it from "
            f"https://github.com/jasonsie/{tool}, then start again")


def version_of(tool, command):
    """The version in the manifest of the plugin that holds `command`; None when nothing readable says so."""
    for folder in Path(command).resolve().parents:
        try:
            manifest = json.loads((folder / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(manifest, dict) and manifest.get("name") == tool and numbers(manifest.get("version")):
            return manifest["version"]
    return None


def numbers(version):
    """`1.2.3` as (1, 2, 3), what follows it left out; None for anything else."""
    found = re.match(r"(\d+)\.(\d+)\.(\d+)", str(version))
    return tuple(map(int, found.groups())) if found else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tool", choices=sorted(OLDEST))
    said = refusal(parser.parse_args(argv).tool)
    if said:
        print(said, file=sys.stderr)
    return 1 if said else 0


if __name__ == "__main__":
    sys.exit(main())
