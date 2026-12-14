import json
import sys
import tempfile
import unittest
from pathlib import Path
from datetime import datetime
from copy import deepcopy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from design_board import render, compare, asset


class Board(unittest.TestCase):
    def setUp(self):
        self.p = json.loads((ROOT / "assets/project-input.example.json").read_text())
        self.p["issues"] = self.p["issues"][:1]
        self.issue = self.p["issues"][0]
        self.issue["design"] = dict(audience="ご家族", goal="查看条件", question="能用吗", direction="使用场景")

    def test_escape_and_scope(self):
        self.issue["modules"][0]["copy"]["headline"] = '<script>bad()</script>@@mode@@'
        html, notices = render(self.p, ROOT)
        self.assertIn('&lt;script&gt;bad()', html)
        self.assertNotIn('<script>bad()', html)
        self.assertIn('data-module-hash', html)
        self.assertNotIn('DEMO-NOT-VALID', html)
        self.assertNotIn('¥8,000', html)
        self.assertTrue(notices)

    def test_live_price(self):
        offer = self.p["offers"][0]
        self.p["sources"][0]["status"] = offer["status"] = "confirmed"
        self.issue["period"] = deepcopy(offer["period"])
        self.issue["period"]["status"] = offer["period"]["status"] = "confirmed"
        when = datetime.fromisoformat("2030-10-11T00:00:00+09:00")
        html,_ = render(self.p, ROOT, now=when)
        self.assertIn("¥8,000", html)
        self.assertNotIn("¥8,000", render(self.p, ROOT, now=when.replace(year=2031))[0])
        self.issue["period"]["start"] = "2030-10-01T00:00:00+09:00"
        self.assertNotIn("¥8,000", render(self.p, ROOT, now=when)[0])

    def test_experiment(self):
        b = deepcopy(self.issue)
        b["id"] = "other"
        b["subject_options"][0]["subject"] = "他の件名"
        self.assertEqual(compare([self.issue,b],"experiment","subject"), [])
        b["modules"][0]["copy"]["headline"] = "違う"
        with self.assertRaises(ValueError):
            compare([self.issue,b],"experiment","subject")

    def test_segment(self):
        b = deepcopy(self.issue)
        b["id"] = "other"
        b["subject_options"][0]["subject"] = "別のお知らせ"
        self.assertTrue(any("相同" in s for s in compare([self.issue,b],"segment",None)))

    def test_asset_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for x in ("../x.png", "https://example.invalid/abc", "/etc/hosts"):
                with self.assertRaises(ValueError):
                    asset(base, {"image":x, "alt":"image"})

    def test_stale_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "a.gif").write_bytes(b"GIF89a")
            with self.assertRaisesRegex(ValueError, "图片内容"):
                asset(base, {"image":"a.gif","image_sha256":"old","alt":"demo"})

    def test_theme_controls(self):
        self.issue["design"]["paper"] = "red; color: white"
        with self.assertRaises(ValueError):
            render(self.p, ROOT)
        b = deepcopy(self.issue)
        b["design"]["paper"] = "#eeeeee"
        b["subject_options"][0]["subject"] = "件名"
        with self.assertRaises(ValueError):
            compare([self.issue,b],"experiment","subject")

    def test_sample(self):
        item = ROOT / "assets/design-example.json"
        data = json.loads(item.read_text())
        html, notices = render(data, item.parent, mode="segment")
        self.assertEqual(notices, [])
        self.assertEqual(html.count("<article "),2)
