"""JSON Canvas validator, emitter, and layout tests.
Run: python3 -B -m unittest discover -s tests -p 'test_canvas.py' -v"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/diagram"))
import canvas as C  # noqa: E402


class CanvasValidationTest(unittest.TestCase):
    def test_valid_canvas_parses_dumps_compactly_and_computes_clamped_height(self):
        doc = {
            "nodes": [
                {"id": "g1", "type": "group", "x": 0, "y": 0, "width": 600, "height": 260, "label": "Core", "color": "5"},
                {"id": "n1", "type": "text", "x": 40, "y": 60, "width": 220, "height": 120, "text": "**A**", "color": "4"},
                {"id": "n2", "type": "text", "x": 340, "y": 60, "width": 220, "height": 120, "text": "**B**", "color": "#2266aa"},
            ],
            "edges": [{"id": "e1", "fromNode": "n1", "fromSide": "right", "toNode": "n2", "toSide": "left", "toEnd": "arrow"}],
        }
        text = C.dumps(doc)
        self.assertEqual(C.parse_canvas(text), doc)
        self.assertEqual(len(text.splitlines()), 10)
        self.assertGreaterEqual(C.embed_height(doc), 320)
        self.assertLessEqual(C.embed_height(doc), 520)

    def test_validator_rejects_invalid_and_unsafe_documents(self):
        node = {"id": "a", "type": "text", "x": 0, "y": 0, "width": 100, "height": 80, "text": "x"}
        for bad_doc, why in (
            ([], "object"),
            ({"nodes": [{**node, "x": True}]}, "integer"),
            ({"nodes": [{**node, "width": 0}]}, "positive"),
            ({"nodes": [{**node, "color": "9"}]}, "preset"),
            ({"nodes": [{"id": "a", "type": "file", "x": 0, "y": 0, "width": 100, "height": 80, "file": "../secret.md"}]}, "file"),
            ({"nodes": [{"id": "a", "type": "file", "x": 0, "y": 0, "width": 100, "height": 80, "file": "sub.canvas"}]}, "nested"),
            ({"nodes": [{**node, "text": "See ![[sub.canvas|320]]"}]}, "nested"),
            ({"nodes": [{**node, "text": "See ![](sub.canvas)"}]}, "nested"),
            ({"nodes": [{"id": "a", "type": "link", "x": 0, "y": 0, "width": 100, "height": 80, "url": "javascript:alert(1)"}]}, "url"),
            ({"nodes": [{"id": "a", "type": "group", "x": 0, "y": 0, "width": 100, "height": 80, "background": "/etc/passwd"}]}, "background"),
            ({"nodes": [node], "edges": [{"id": "e1", "fromNode": "a", "toNode": "missing"}]}, "endpoint"),
        ):
            with self.subTest(why=why):
                with self.assertRaisesRegex(C.CanvasError, why):
                    C.validate_canvas(bad_doc)

    def test_cli_validate_prints_height_and_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ok.canvas"
            path.write_text(C.dumps({"nodes": [{"id": "a", "type": "text", "x": 0, "y": 0, "width": 200, "height": 100, "text": "A"}], "edges": []}), encoding="utf-8")
            out = subprocess.run([sys.executable, "-B", str(ROOT / "tools/diagram/canvas.py"), "--validate", str(path)],
                                 stdout=subprocess.PIPE, check=True, text=True).stdout
            self.assertEqual(json.loads(out), {"file": str(path), "height": 320, "nodes": 1, "edges": 0})


def boxes_overlap(a, b):
    return (a["x"] < b["x"] + b["width"] and a["x"] + a["width"] > b["x"]
            and a["y"] < b["y"] + b["height"] and a["y"] + a["height"] > b["y"])


class CanvasBuildTest(unittest.TestCase):
    def test_build_dag_with_groups_has_no_overlap_and_groups_behind_nodes(self):
        spec = {
            "direction": "LR",
            "groups": [{"id": "srv", "label": "Server", "color": "5"}, {"id": "cli", "label": "Client", "color": "2"}],
            "nodes": [
                {"id": "a", "text": "**RSC**\nRenders on server.\nZero client JS.", "group": "srv", "color": "4"},
                {"id": "b", "text": "**Flight**\nStreams tree payload.", "group": "srv"},
                {"id": "c", "text": "**Island**\nHydrates interactive UI.", "group": "cli", "color": "2"},
                {"id": "d", "text": "**DOM**\nFinal painted view."},
            ],
            "edges": [{"from": "a", "to": "b", "label": "emits"}, {"from": "b", "to": "c", "label": "streams"},
                      {"from": "c", "to": "d"}],
        }
        doc = C.validate_canvas(C.build(spec))
        groups = [n for n in doc["nodes"] if n["type"] == "group"]
        cards = [n for n in doc["nodes"] if n["type"] == "text"]
        self.assertEqual([n["type"] for n in doc["nodes"][:len(groups)]], ["group"] * len(groups))
        for items in (cards, groups):
            for i, a in enumerate(items):
                for b in items[i + 1:]:
                    self.assertFalse(boxes_overlap(a, b), (a, b))
        by_id = {n["id"]: n for n in doc["nodes"]}
        for n in (by_id["a"], by_id["b"]):
            g = by_id["srv"]
            self.assertGreaterEqual(n["x"], g["x"] + 20)
            self.assertGreaterEqual(n["y"], g["y"] + 40)
            self.assertLessEqual(n["x"] + n["width"], g["x"] + g["width"] - 20)
            self.assertLessEqual(n["y"] + n["height"], g["y"] + g["height"] - 20)

    def test_cycles_tb_groups_and_cjk_sizing(self):
        spec = {
            "direction": "TB",
            "groups": [{"id": "g1", "label": "Loop", "color": "6"}],
            "nodes": [
                {"id": "n1", "group": "g1",
                 "text": "**第一步：讀取狀態**\n這是一段比較長的中文說明，確保卡片高度會自動放大不會出現捲軸。"},
                {"id": "n2", "group": "g1", "text": "**Step 2**\nApply transition", "color": "3"},
            ],
            "edges": [{"from": "n1", "to": "n2", "label": "next"}, {"from": "n2", "to": "n1", "label": "retry"}],
        }
        doc = C.validate_canvas(C.build(spec))
        by_id = {n["id"]: n for n in doc["nodes"]}
        self.assertGreater(by_id["n1"]["height"], by_id["n2"]["height"])
        self.assertLess(by_id["n1"]["y"], by_id["n2"]["y"])
        self.assertEqual((doc["edges"][0]["fromSide"], doc["edges"][0]["toSide"]), ("bottom", "top"))
        self.assertEqual((doc["edges"][1]["fromSide"], doc["edges"][1]["toSide"]), ("right", "right"))

    def test_builder_rejects_bad_specs_and_cli_builds_compact_file(self):
        for bad, why in (({"nodes": []}, "node"), ({"nodes": [{"id": "a", "text": "x", "color": "#ff0000"}]}, "preset"),
                         ({"nodes": [{"id": "a", "text": "x", "group": "missing"}]}, "group"),
                         ({"nodes": [{"id": "a", "type": "file", "text": "x"}]}, "type"),
                         ({"groups": [{"id": "empty"}], "nodes": [{"id": "a", "text": "x"}],
                           "edges": [{"from": "a", "to": "empty"}]}, "edge"),
                         ({"nodes": [{"id": "a", "text": "x"}], "edges": [{"from": "a", "to": "nope"}]}, "edge")):
            with self.subTest(why=why):
                with self.assertRaisesRegex(C.CanvasError, why):
                    C.build(bad)
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "spec.json", Path(tmp) / "out.canvas"
            src.write_text(json.dumps({
                "nodes": [{"id": f"n{i}", "text": f"**Node {i}**"} for i in range(10)],
                "edges": [{"from": f"n{i}", "to": f"n{i + 1}", "bidirectional": i == 0} for i in range(9)],
            }), encoding="utf-8")
            ran = subprocess.run([sys.executable, "-B", str(ROOT / "tools/diagram/canvas.py"),
                                  "--in", str(src), "--out", str(out)], stdout=subprocess.PIPE, check=True, text=True)
            info = json.loads(ran.stdout)
            self.assertEqual((info["nodes"], info["edges"]), (10, 9))
            self.assertLessEqual(len(out.read_text(encoding="utf-8").splitlines()), 30)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["edges"][0]["fromEnd"], "arrow")


if __name__ == "__main__":
    unittest.main()
