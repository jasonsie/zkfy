"""Validates and serializes JSON Canvas 1.0 diagrams for zkfy notes.

  canvas.py --validate <name.canvas>               validate a .canvas file and print its embed height
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath
import re
import sys

PRESETS = frozenset({"1", "2", "3", "4", "5", "6"})
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
SIDES = frozenset({"top", "right", "bottom", "left"})
ENDS = frozenset({"none", "arrow"})
BG_STYLES = frozenset({"cover", "ratio", "repeat"})
NODE_TYPES = frozenset({"text", "file", "link", "group"})


class CanvasError(ValueError):
    """Raised when a canvas spec or JSON Canvas 1.0 document is invalid."""


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _check_color(color, presets_only=False):
    if isinstance(color, str) and (color in PRESETS or (not presets_only and HEX_COLOR.fullmatch(color))):
        return
    raise CanvasError(f"color {color!r} must be a preset '1'..'6'" + ("" if presets_only else " or #RRGGBB"))


def _safe_rel(value, field):
    if not isinstance(value, str) or not value or value.startswith("/") or "\\" in value:
        raise CanvasError(f"{field} path {value!r} must be a relative vault path")
    parts = PurePosixPath(value).parts
    if not parts or ".." in parts or ":" in parts[0]:
        raise CanvasError(f"{field} path {value!r} leaves the vault")
    if PurePosixPath(value).suffix.lower() == ".canvas":
        raise CanvasError(f"{field} path {value!r} embeds a nested .canvas file")


def _check_node(node, seen, name):
    if not isinstance(node, dict):
        raise CanvasError(f"{name} node must be an object")
    nid, ntype = node.get("id"), node.get("type")
    if not isinstance(nid, str) or not nid or nid in seen:
        raise CanvasError(f"{name} node has missing or duplicate id {nid!r}")
    if ntype not in NODE_TYPES:
        raise CanvasError(f"{name} node {nid!r} has unknown type {ntype!r}")
    for dim in ("x", "y", "width", "height"):
        if not _is_int(node.get(dim)):
            raise CanvasError(f"{name} node {nid!r} field {dim} must be an integer")
    if node["width"] <= 0 or node["height"] <= 0:
        raise CanvasError(f"{name} node {nid!r} dimensions must be positive")
    if "color" in node:
        _check_color(node["color"])
    if ntype == "text" and not isinstance(node.get("text"), str):
        raise CanvasError(f"{name} text node {nid!r} requires string text")
    elif ntype == "file":
        _safe_rel(node.get("file"), "file")
        if "subpath" in node and (not isinstance(node["subpath"], str) or not node["subpath"].startswith("#")):
            raise CanvasError(f"{name} file node {nid!r} subpath must start with '#'")
    elif ntype == "link":
        url = node.get("url")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            raise CanvasError(f"{name} link node {nid!r} url must use http(s)")
    elif ntype == "group":
        if "label" in node and not isinstance(node["label"], str):
            raise CanvasError(f"{name} group {nid!r} label must be a string")
        if "background" in node:
            _safe_rel(node["background"], "background")
        if "backgroundStyle" in node and node["backgroundStyle"] not in BG_STYLES:
            raise CanvasError(f"{name} group {nid!r} invalid backgroundStyle")
    seen.add(nid)


def _check_edge(edge, node_ids, seen, name):
    if not isinstance(edge, dict):
        raise CanvasError(f"{name} edge must be an object")
    eid, src, dst = edge.get("id"), edge.get("fromNode"), edge.get("toNode")
    if not isinstance(eid, str) or not eid or eid in seen:
        raise CanvasError(f"{name} edge has missing or duplicate id {eid!r}")
    if src not in node_ids or dst not in node_ids:
        raise CanvasError(f"{name} edge {eid!r} references missing endpoint {src!r} -> {dst!r}")
    for key, allowed in (("fromSide", SIDES), ("toSide", SIDES), ("fromEnd", ENDS), ("toEnd", ENDS)):
        if key in edge and edge[key] not in allowed:
            raise CanvasError(f"{name} edge {eid!r} invalid {key}")
    if "color" in edge:
        _check_color(edge["color"])
    if "label" in edge and not isinstance(edge["label"], str):
        raise CanvasError(f"{name} edge {eid!r} label must be a string")
    seen.add(eid)


def validate_canvas(doc, name="canvas"):
    """Validate a parsed JSON Canvas 1.0 dict, raising CanvasError on any violation."""
    if not isinstance(doc, dict):
        raise CanvasError(f"{name} must be a JSON object")
    nodes, edges = doc.get("nodes", []), doc.get("edges", [])
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise CanvasError(f"{name} nodes and edges must be lists")
    node_ids, edge_ids = set(), set()
    for node in nodes:
        _check_node(node, node_ids, name)
    for edge in edges:
        _check_edge(edge, node_ids, edge_ids, name)
    return doc


def parse_canvas(data, name="canvas"):
    try:
        doc = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise CanvasError(f"{name} is not valid JSON: {e}") from e
    return validate_canvas(doc, name=name)


def embed_height(doc, column=700, min_height=320, max_height=520):
    """Better Embedded Canvas height in px for a ~700px note column (>=300 keeps zoom toolbar open)."""
    nodes = doc.get("nodes", [])
    if not nodes:
        return min_height
    span_w = max(1, (max(n["x"] + n["width"] for n in nodes) - min(n["x"] for n in nodes)) + 80)
    span_h = max(1, (max(n["y"] + n["height"] for n in nodes) - min(n["y"] for n in nodes)) + 80)
    scale = min(1.0, column / span_w)
    scaled = int(round(span_h * scale / 10.0) * 10)
    return max(min_height, min(max_height, scaled))


def dumps(doc):
    """One compact JSON object per line to stay well under zkfy's 300-line commit limit."""
    def block(items):
        if not items:
            return "[]"
        rows = [f"    {json.dumps(item, ensure_ascii=False, separators=(',', ':'))}" for item in items]
        return "[\n" + ",\n".join(rows) + "\n  ]"
    return f'{{\n  "nodes": {block(doc.get("nodes", []))},\n  "edges": {block(doc.get("edges", []))}\n}}\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--validate", required=True, help="validate a .canvas file")
    args = parser.parse_args(argv)
    try:
        doc = parse_canvas(Path(args.validate).read_bytes(), name=Path(args.validate).name)
        print(json.dumps({"file": args.validate, "height": embed_height(doc),
                          "nodes": len(doc.get("nodes", [])), "edges": len(doc.get("edges", []))}))
    except (CanvasError, OSError) as e:
        print(f"canvas.py: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
