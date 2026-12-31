"""Builds and validates JSON Canvas 1.0 diagrams for zkfy notes.

  canvas.py --in <spec.json> --out <name.canvas>   lay out a compact graph spec into a .canvas file
  canvas.py --validate <name.canvas>               validate a .canvas file and print its embed height
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path, PurePosixPath
import re
import sys
import unicodedata

PRESETS = frozenset({"1", "2", "3", "4", "5", "6"})
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
SIDES = frozenset({"top", "right", "bottom", "left"})
ENDS = frozenset({"none", "arrow"})
BG_STYLES = frozenset({"cover", "ratio", "repeat"})
NODE_TYPES = frozenset({"text", "file", "link", "group"})
MD_INLINE = re.compile(r"(\*\*|__|~~|`)")
NESTED_CANVAS = re.compile(
    r"!\[\[[^\]\n]*\.canvas(?:[#|][^\]\n]*)?\]\]|!\[[^\]\n]*\]\([^)\n]*\.canvas(?:#[^)\n]*)?\)", re.I)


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
    if ntype == "text":
        text = node.get("text")
        if not isinstance(text, str):
            raise CanvasError(f"{name} text node {nid!r} requires string text")
        if NESTED_CANVAS.search(text):
            raise CanvasError(f"{name} text node {nid!r} embeds a nested .canvas file")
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


def _display_units(text):
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in MD_INLINE.sub("", text))


def _size_text(text, width=None):
    raw_lines = text.splitlines() or [""]
    longest = max((_display_units(line.lstrip("# ").rstrip()) for line in raw_lines), default=0)
    if width is None:
        width = 220 if longest <= 22 else (280 if longest >= 34 else 250)
    else:
        if not _is_int(width):
            raise CanvasError("node width must be an integer")
        width = max(180, min(360, width))
    chars = max(16, int((width - 48) / 8.5))
    visual = 0.0
    for line in raw_lines:
        stripped = line.strip()
        if not stripped:
            visual += 0.6
            continue
        heading = stripped.startswith("#")
        units = _display_units(stripped.lstrip("# ") if heading else stripped) * (1.35 if heading else 1.05)
        visual += max(1, math.ceil(units / chars)) * (1.35 if heading else 1.0)
    return width, max(88, int(((48 + visual * 28) + 7) // 8) * 8)


def _assign_layers(node_ids, edges):
    adj = defaultdict(list)
    for src, dst in edges:
        if src != dst:
            adj[src].append(dst)
    # Break cycles via DFS so longest-path layering always terminates.
    state, dag = {}, defaultdict(list)
    def dfs(u):
        state[u] = 1
        for v in adj[u]:
            if state.get(v) != 1:
                dag[u].append(v)
                if state.get(v, 0) == 0:
                    dfs(v)
        state[u] = 2
    for nid in node_ids:
        if state.get(nid, 0) == 0:
            dfs(nid)
    indeg = {nid: 0 for nid in node_ids}
    for vs in dag.values():
        for v in vs:
            indeg[v] += 1
    queue, layer = [nid for nid in node_ids if indeg[nid] == 0], {nid: 0 for nid in node_ids}
    while queue:
        u = queue.pop(0)
        for v in dag[u]:
            layer[v] = max(layer[v], layer[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                queue.append(v)
    return layer


def _edge_sides(a, b, direction="LR"):
    if a["id"] == b["id"]:
        return "right", "top"
    dx = (b["x"] + b["width"] / 2) - (a["x"] + a["width"] / 2)
    dy = (b["y"] + b["height"] / 2) - (a["y"] + a["height"] / 2)
    if direction == "LR" and dx < 0 and abs(dx) >= abs(dy):
        return "bottom", "bottom"
    if direction == "TB" and dy < 0 and abs(dy) >= abs(dx):
        return "right", "right"
    if abs(dx) >= abs(dy):
        return ("right", "left") if dx >= 0 else ("left", "right")
    return ("bottom", "top") if dy >= 0 else ("top", "bottom")


def build(spec):
    """Turn a compact graph spec into a validated JSON Canvas 1.0 dict."""
    if not isinstance(spec, dict):
        raise CanvasError("spec must be a JSON object")
    direction = spec.get("direction", "LR")
    if direction not in ("LR", "TB"):
        raise CanvasError(f"direction must be 'LR' or 'TB', got {direction!r}")
    raw_groups, raw_nodes, raw_edges = spec.get("groups", []), spec.get("nodes", []), spec.get("edges", [])
    if not isinstance(raw_groups, list) or not isinstance(raw_edges, list):
        raise CanvasError("spec groups and edges must be lists")
    if not isinstance(raw_nodes, list) or not raw_nodes:
        raise CanvasError("spec requires a non-empty nodes list")
    groups = {}
    for g in raw_groups:
        if not isinstance(g, dict) or not isinstance(g.get("id"), str) or not g["id"] or g["id"] in groups:
            raise CanvasError(f"invalid or duplicate group id {g!r}")
        if "color" in g:
            _check_color(g["color"], presets_only=True)
        groups[g["id"]] = g
    cards, node_group = {}, {}
    for n in raw_nodes:
        if not isinstance(n, dict):
            raise CanvasError("node entry must be an object")
        nid, text, gid = n.get("id"), n.get("text"), n.get("group")
        if n.get("type", "text") != "text":
            raise CanvasError(f"node {nid!r} type must be 'text' in v1")
        if not isinstance(nid, str) or not nid or nid in cards or nid in groups:
            raise CanvasError(f"invalid or duplicate node id {nid!r}")
        if not isinstance(text, str) or not text.strip():
            raise CanvasError(f"node {nid!r} requires non-empty text")
        if "color" in n:
            _check_color(n["color"], presets_only=True)
        if gid is not None and gid not in groups:
            raise CanvasError(f"node {nid!r} references unknown group {gid!r}")
        w, h = _size_text(text, n.get("width"))
        card = {"id": nid, "type": "text", "x": 0, "y": 0, "width": w, "height": h, "text": text}
        if "color" in n:
            card["color"] = n["color"]
        cards[nid], node_group[nid] = card, gid
    active_groups = {gid for gid in groups if any(node_group[n] == gid for n in cards)}
    all_ids, edge_pairs = set(cards) | active_groups, []
    for e in raw_edges:
        if not isinstance(e, dict) or e.get("from") not in all_ids or e.get("to") not in all_ids:
            raise CanvasError(f"edge references unknown endpoint {e!r}")
        if "color" in e:
            _check_color(e["color"], presets_only=True)
        if e["from"] in cards and e["to"] in cards:
            edge_pairs.append((e["from"], e["to"]))
    layers = _assign_layers(list(cards), edge_pairs)
    num_layers = max(layers.values(), default=0) + 1
    has_labels = any(e.get("label") for e in raw_edges)
    gap_major = (128 if has_labels else 100) if direction == "LR" else (96 if has_labels else 76)
    gap_minor, pad_x, pad_top, pad_bot, band_gap = 40, 36, 52, 36, 64
    layer_span = [0] * num_layers
    for nid, card in cards.items():
        layer_span[layers[nid]] = max(layer_span[layers[nid]], card["width" if direction == "LR" else "height"])
    major_pos, cur = {}, 0
    for idx in range(num_layers):
        major_pos[idx], cur = cur, cur + layer_span[idx] + gap_major
    band_keys = [gid for gid in groups if any(node_group[n] == gid for n in cards)]
    if any(node_group[n] is None for n in cards):
        band_keys.append(None)
    minor_cursor, group_nodes, size_key = 0, [], ("height" if direction == "LR" else "width")
    for bkey in band_keys:
        by_layer = defaultdict(list)
        for nid in cards:
            if node_group[nid] == bkey:
                by_layer[layers[nid]].append(nid)
        pad_lead = (pad_top if direction == "LR" else pad_x) if bkey is not None else 0
        pad_tail = (pad_bot if direction == "LR" else pad_x) if bkey is not None else 0
        totals = {i: sum(cards[m][size_key] for m in ms) + gap_minor * max(0, len(ms) - 1) for i, ms in by_layer.items()}
        max_stack, band_start, placed = max(totals.values(), default=0), minor_cursor + pad_lead, []
        for idx, members in by_layer.items():
            offset = band_start + (max_stack - totals[idx]) // 2
            for nid in members:
                card = cards[nid]
                if direction == "LR":
                    card["x"], card["y"] = major_pos[idx] + (layer_span[idx] - card["width"]) // 2, offset
                else:
                    card["x"], card["y"] = offset, major_pos[idx] + (layer_span[idx] - card["height"]) // 2
                offset += card[size_key] + gap_minor
                placed.append(card)
        if bkey is not None and placed:
            gx, gy = min(c["x"] for c in placed) - pad_x, min(c["y"] for c in placed) - pad_top
            gw, gh = max(c["x"] + c["width"] for c in placed) - gx + pad_x, max(c["y"] + c["height"] for c in placed) - gy + pad_bot
            gnode = {"id": bkey, "type": "group", "x": gx, "y": gy, "width": gw, "height": gh}
            if groups[bkey].get("label"):
                gnode["label"] = groups[bkey]["label"]
            if "color" in groups[bkey]:
                gnode["color"] = groups[bkey]["color"]
            group_nodes.append(gnode)
        minor_cursor = band_start + max_stack + pad_tail + band_gap
    ordered = group_nodes + list(cards.values())
    min_x, min_y = min(n["x"] for n in ordered), min(n["y"] for n in ordered)
    for n in ordered:
        n["x"] -= min_x
        n["y"] -= min_y
    by_id = {n["id"]: n for n in ordered}
    edges = []
    for idx, e in enumerate(raw_edges, start=1):
        fs, ts = _edge_sides(by_id[e["from"]], by_id[e["to"]], direction)
        edge = {"id": f"e{idx}", "fromNode": e["from"], "fromSide": fs, "toNode": e["to"], "toSide": ts, "toEnd": "arrow"}
        if e.get("bidirectional"):
            edge["fromEnd"] = "arrow"
        if e.get("label"):
            edge["label"] = e["label"]
        if "color" in e:
            edge["color"] = e["color"]
        edges.append(edge)
    return validate_canvas({"nodes": ordered, "edges": edges})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--in", dest="src", help="input graph spec JSON")
    parser.add_argument("--out", dest="out", help="output .canvas path")
    parser.add_argument("--validate", help="validate an existing .canvas file")
    args = parser.parse_args(argv)
    try:
        if args.validate:
            doc = parse_canvas(Path(args.validate).read_bytes(), name=Path(args.validate).name)
            print(json.dumps({"file": args.validate, "height": embed_height(doc),
                              "nodes": len(doc.get("nodes", [])), "edges": len(doc.get("edges", []))}))
            return 0
        if not args.src or not args.out:
            raise CanvasError("pass --in <spec.json> --out <name.canvas>, or --validate <file.canvas>")
        doc = build(json.loads(Path(args.src).read_text(encoding="utf-8")))
        Path(args.out).write_text(dumps(doc), encoding="utf-8")
        print(json.dumps({"file": args.out, "height": embed_height(doc),
                          "nodes": len(doc["nodes"]), "edges": len(doc["edges"])}))
    except (CanvasError, OSError, json.JSONDecodeError) as e:
        print(f"canvas.py: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
