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


if __name__ == "__main__":
    unittest.main()
