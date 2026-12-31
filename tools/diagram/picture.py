"""Puts a diagram asset (.canvas or .svg) drawn for a note into the vault, where the note's embed finds it.

  picture.py --vault <root> --note <path> --file <asset>   copy to raw/assets/<note>/ and print the embed

mv.py uses the functions, and keeps the asset among the files of its run. A new note's run records the copied file
with `land.py track`.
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
sys.path[:0] = [str(Path(__file__).resolve().parent), *(str(PLUGIN / folder) for folder in ("git", "tools/links", "scripts"))]
import canvas as canvas_mod  # noqa: E402
import checkout as C  # noqa: E402  (paths, atomic writes)

K, Refused = C.K, C.Refused
SVG = "{http://www.w3.org/2000/svg}svg"
LOADS = re.compile(r"(@import)|url\(\s*['\"]?\s*([^'\")\s]+)", re.I)
NAME = re.compile(r"[\w .-]+")  # what an embed can hold: `#`, `|`, `^` and brackets mean something there
SUFFIXES = frozenset({".canvas", ".svg"})


def _outside(root, value):
    source = Path(value).expanduser().resolve(strict=True)
    if source.is_relative_to(root):
        raise Refused(f"{source} is in the vault; a drawing is written outside the vault and copied in")
    return source


def read_svg(root, value):
    """The bytes of the SVG file at `value`, which must stand outside the vault and need no other file."""
    source = _outside(root, value)
    data = source.read_bytes()
    try:
        # ElementTree expands entities, so a document type is refused before it is read.
        tree = None if b"<!DOCTYPE" in data[:4096].upper() else ElementTree.fromstring(data)
    except ElementTree.ParseError:
        tree = None
    if source.suffix.lower() != ".svg" or tree is None or tree.tag != SVG:
        raise Refused(f"{source.name} is not an SVG file")
    for element in tree.iter():
        name = str(element.tag).rpartition("}")[2]
        attributes = {str(key).rpartition("}")[2].lower(): value for key, value in element.attrib.items()}
        if name == "script" or any(key.startswith("on") for key in attributes):
            raise Refused(f"{source.name} holds a script")
        loaded = [attributes[key] for key in ("href", "src") if key in attributes and name != "a"]
        style = " ".join([*attributes.values(), element.text or "" if name == "style" else ""])
        loaded += [match[1] or match[2] for match in LOADS.finditer(style)]
        if any(not link.startswith(("#", "data:")) for link in loaded):
            raise Refused(f"{source.name} loads something from outside the file")
    return data


def read_canvas(root, value):
    """The bytes of the JSON Canvas 1.0 file at `value`, outside the vault and safe to embed."""
    source = _outside(root, value)
    if source.suffix.lower() != ".canvas":
        raise Refused(f"{source.name} is not a .canvas file")
    data = source.read_bytes()
    try:
        canvas_mod.parse_canvas(data, name=source.name)
    except canvas_mod.CanvasError as e:
        raise Refused(str(e)) from e
    return data


def read_asset(root, value):
    """The bytes of a `.canvas` or `.svg` diagram asset outside the vault."""
    source = _outside(root, value)
    suffix = source.suffix.lower()
    if suffix == ".canvas":
        return read_canvas(root, value)
    if suffix == ".svg":
        return read_svg(root, value)
    raise Refused(f"{source.name} is not a .canvas or SVG file")


def namesakes(root, name):
    """Every file of the vault with that filename."""
    found = []
    for folder, folders, files in os.walk(root):
        folders[:] = [f for f in folders if f != ".git"]
        found += [(Path(folder) / f).relative_to(root).as_posix() for f in files if f.casefold() == name.casefold()]
    return sorted(found)


def place(root, note, value, ours=()):
    """Where the asset goes, vault-relative. Obsidian finds an asset by its name alone, so a name that another file
    has gets a number; `ours` are assets the run placed before, which this one replaces."""
    source = Path(value)
    stem, suffix = source.stem, source.suffix.lower()
    if suffix not in SUFFIXES:
        raise Refused(f"{source.name} is not a .canvas or SVG file")
    if not NAME.fullmatch(stem):
        raise Refused(f"{source.name}: a picture's name holds letters, digits, spaces, `.`, `-` and `_` only")
    name, number = f"{stem}{suffix}", 1
    while set(namesakes(root, name)) - set(ours):
        number += 1
        name = f"{stem}-{number}{suffix}"
    path = f"raw/assets/{PurePosixPath(note).stem}/{name}"
    K.safe_path(root, path)  # refuses a symlink, before a run records the path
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


def embed(path, data=None, height=None):
    name = PurePosixPath(path).name
    if PurePosixPath(path).suffix.lower() == ".canvas":
        if height is None and data is not None:
            try:
                height = canvas_mod.embed_height(canvas_mod.parse_canvas(data, name=name))
            except canvas_mod.CanvasError as e:
                raise Refused(str(e)) from e
        if height is not None:
            if not isinstance(height, int) or isinstance(height, bool) or height <= 0:
                raise Refused(f"height must be a positive integer, got {height!r}")
            return f"![[{name}|{height}]]"
    return f"![[{name}]]"


def shows(text, path):
    """Whether the note's text embeds the asset."""
    return bool(re.search(
        rf"!\[\[(?:[^\]|\n]*/)?{re.escape(PurePosixPath(path).name)}(?:#[^\]|\n]*)?\s*(?:\\?\|[^\]\n]*)?\]\]", text))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vault", required=True)
    parser.add_argument("--note", required=True, help="the note's vault-relative path")
    parser.add_argument("--file", required=True, help="the .canvas or SVG, outside the vault")
    parser.add_argument("--height", type=int, help="embed height in px for .canvas (auto-computed when omitted)")
    args = parser.parse_args(argv)
    try:
        root = C.primary(args.vault)
        data, path = read_asset(root, args.file), place(root, args.note, args.file)
        shown = embed(path, data, height=args.height)
        write(root, path, data)
    except (Refused, K.KnowledgeError, C.GitError, OSError) as e:
        print(f"picture.py: {getattr(e, 'reason', e)}", file=sys.stderr)
        return 2
    print(json.dumps({"picture": path, "embed": shown}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
