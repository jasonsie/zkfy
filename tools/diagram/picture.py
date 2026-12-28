"""Puts a picture drawn for a note into the vault, where the note's embed finds it.

  picture.py --vault <root> --note <path> --file <svg>    copy the file to raw/assets/<note>/ and print the embed

mv.py uses the functions, and keeps the picture among the files of its run. A new note's run records the copied file
with `note_land.py track`.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
from xml.etree import ElementTree

PLUGIN = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(PLUGIN / folder) for folder in ("git", "tools/links", "scripts")]
import checkout as C  # noqa: E402  (paths, atomic writes)

K, Refused = C.K, C.Refused
SVG = "{http://www.w3.org/2000/svg}svg"
LOADS = re.compile(r"@import|url\(\s*['\"]?(?!#|['\"]?data:)[^)\s]", re.I)  # in a style: `url(#id)` stays inside the file


def read_svg(root, value):
    """The bytes of the SVG file at `value`, which must stand outside the vault and need no other file."""
    source = Path(value).expanduser().resolve(strict=True)
    if source.is_relative_to(root):
        raise Refused(f"{source} is in the vault; a drawing is written outside the vault and copied in")
    data = source.read_bytes()
    try:
        # ElementTree expands entities, so a document type is refused before it is read.
        tree = None if b"<!DOCTYPE" in data[:4096].upper() else ElementTree.fromstring(data)
    except ElementTree.ParseError:
        tree = None
    if source.suffix != ".svg" or tree is None or tree.tag != SVG:
        raise Refused(f"{source.name} is not an SVG file")
    for element in tree.iter():
        name = str(element.tag).rpartition("}")[2]
        attributes = {str(key).rpartition("}")[2].lower(): value for key, value in element.attrib.items()}
        if name == "script" or any(key.startswith("on") for key in attributes):
            raise Refused(f"{source.name} holds a script")
        loaded = [attributes[key] for key in ("href", "src") if key in attributes and name != "a"]
        if any(not link.startswith(("#", "data:")) for link in loaded) or LOADS.search(
                " ".join([*attributes.values(), element.text or "" if name == "style" else ""])):
            raise Refused(f"{source.name} loads something from outside the file")
    return data


def place(root, note, value, ours=()):
    """Where the picture goes, vault-relative. Obsidian finds an image by its name alone, so no other file may have
    it; `ours` are pictures the run placed before."""
    name = Path(value).name
    path = f"raw/assets/{PurePosixPath(note).stem}/{name}"
    for folder, folders, files in os.walk(root):
        folders[:] = [f for f in folders if f != ".git"]
        for other in files:
            taken = (Path(folder) / other).relative_to(root).as_posix()
            if other.casefold() == name.casefold() and taken not in ours:
                raise Refused(f"there is a file named {other} already: {taken}; give the picture another name")
    return path


def write(root, path, data):
    target = K.safe_path(root, path)
    target.parent.mkdir(parents=True, exist_ok=True)
    C.write_atomic(target, data, mode_from=target if target.is_file() else K.safe_path(root, K.POLICY))


def remove(root, path):
    """The file goes, and its folder when nothing else is in it."""
    target = K.safe_path(root, path)
    target.unlink(missing_ok=True)
    if target.parent.is_dir() and not any(target.parent.iterdir()):
        target.parent.rmdir()


def embed(path):
    return f"![[{PurePosixPath(path).name}]]"


def shows(text, path):
    """Whether the note's text embeds the picture."""
    return bool(re.search(rf"!\[\[(?:[^\]|\n]*/)?{re.escape(PurePosixPath(path).name)}\s*(?:\\?\|[^\]\n]*)?\]\]", text))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vault", required=True)
    parser.add_argument("--note", required=True, help="the note's vault-relative path")
    parser.add_argument("--file", required=True, help="the SVG, outside the vault")
    args = parser.parse_args(argv)
    try:
        root = C.primary(args.vault)
        data, path = read_svg(root, args.file), place(root, args.note, args.file)
        write(root, path, data)
    except (Refused, K.KnowledgeError, C.GitError, OSError) as e:
        print(f"picture.py: {getattr(e, 'reason', e)}", file=sys.stderr)
        return 2
    print(json.dumps({"picture": path, "embed": embed(path)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
