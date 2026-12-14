"""Verify changes on actual generated files. Set PREVIEW_BROWSER=1 for Chromium."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class Viewports(unittest.TestCase):
    def test_visible_slot_selection(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            from check_browser import CENTERED, IN_VIEW, interact, slot_targets
        finally:
            sys.path.pop(0)
        targets = slot_targets(["G2", "A02"], 3, 3)
        self.assertEqual(targets, {"G02": 1, "A02": 1})
        for invalid in (["X01"], ["A00"], ["G04"], ["A04"], ["G02", "G2"]):
            with self.assertRaises(ValueError):
                slot_targets(invalid, 3, 3)
        page = MagicMock()
        elements = {}
        page.locator.side_effect = lambda selector: elements.setdefault(selector, MagicMock())
        report = {"interactions": {}, "screenshots": []}
        interact(page, 3, report, None, targets)
        elements['[data-go="1"]'].click.assert_called_once()
        page.wait_for_function.assert_called_with(CENTERED, arg=1)
        for kind in ("gallery", "aplus"):
            images = elements[f"img[data-{kind}]"]
            images.nth.assert_called_once_with(1)
            target = images.nth.return_value
            target.scroll_into_view_if_needed.assert_called_once()
            target.evaluate.assert_called_once_with(IN_VIEW)
            target.screenshot.assert_not_called()
        self.assertEqual(report["interactions"]["slots"], {"G02": True, "A02": True})
        elements["img[data-aplus]"].nth.return_value.evaluate.return_value = False
        with self.assertRaisesRegex(ValueError, "A02"):
            interact(page, 3, report, None, targets)
        self.assertFalse(report["interactions"]["slots"]["A02"])

    def test_geometry_requires_real_content(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            from check_browser import validate_geometry
        finally:
            sys.path.pop(0)
        view = dict(viewport=390, phone=375, pageWidth=390, contentWidth=375)
        validate_geometry(view, False)
        with self.assertRaises(ValueError):
            validate_geometry(view, True)
        view.update(phone=390)
        with self.assertRaises(ValueError):
            validate_geometry(view, True)
        view.update(contentWidth=390)
        validate_geometry(view, True)
        view.update(viewport=1440, phone=1120, pageWidth=1440, desktopColumns=False)
        with self.assertRaises(ValueError):
            validate_geometry(view, True)
        view.update(desktopColumns=True, contentWidth=573)
        validate_geometry(view, True)
        view.update(pageWidth=1442)
        with self.assertRaises(ValueError):
            validate_geometry(view, True)


class Revision(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for folder in ("gallery", "detail"):
            (self.root / folder).mkdir()
            for i in (1, 2):
                Image.new("RGB", (90 + 15*i, 80), (i*90, 106, len(folder)*10)).save(
                    self.root / folder / f'{i}.png')
        Image.new("RGB", (92, 80), "white").save(self.root / "new.png")
        (self.root / "meta.json").write_text(json.dumps(dict(
            title="商品テスト", styles=["黒", "白"], price="サンプル",
            description="テストです", aPlusModules={"order":[1,0],"navTitles":["甲","乙"]})))

    def call(self, script, *args, passed=True):
        p = subprocess.run([sys.executable, "-B", str(SCRIPTS / script), *args],
                           cwd=self.root, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0 if passed else 1, p.stderr + p.stdout[:700])
        return json.loads(p.stdout)

    def create(self, responsive=False):
        self.call("preview.py", "create", "--images", "gallery", "--aplus", "detail",
                  "--meta", "meta.json", "--project", "project", "--out", "r1",
                  *(["--responsive"] if responsive else []))

    def pair(self, responsive=False):
        self.create(responsive)
        self.call("preview.py", "update", "--project", "project", "--out", "r2",
                  "--replace", "A02=new.png")
        self.call("preview.py", "verify", "--project", "project", "--out", "r2")

    def test_only_visible_slot(self):
        self.pair()
        opts = ("compare.py","r1","r2","--only","A02")
        result = self.call(*opts, "--expect", "new.png")
        self.assertEqual(result["changed"], ["A02"])
        self.assertTrue(result["matches_replacement"])
        self.assertFalse(self.call(*opts, "--expect", "gallery/1.png", passed=False)["ok"])
        self.call("compare.py", "r1", "r2", "--only", "A01", passed=False)
        self.call("compare.py", "r2", "r2", "--only", "A02", passed=False)
        page = self.root / "r2/site/index.html"
        page.write_text(page.read_text().replace("商品テスト","異なる商品"))
        self.assertFalse(self.call(*opts, passed=False)["unchanged_rest"])

    def test_multiple_visible_slots_and_unchanged_surroundings(self):
        self.create(True)
        Image.new("RGB", (80, 90), "green").save(self.root / "a=b.png")
        Image.new("RGB", (63, 80), "blue").save(self.root / "third.png")
        args = ("--replace", "G02=new.png", "--replace", "A01=a=b.png",
                "--replace", "A02=third.png")
        result = self.call("preview.py", "update", "--project", "project", "--out", "r2", *args)
        self.assertEqual(result["gallery"], ["1.png", "new.png"])
        self.assertEqual(result["detail_order"], ["a=b.png", "third.png"])
        self.call("preview.py", "verify", "--project", "project", "--out", "r2")
        cmp = ("compare.py", "r1", "r2")
        report = self.call(*cmp, *args)
        self.assertEqual(report["changed"], ["A01", "A02", "G02"])
        self.assertEqual(report["matches_by_slot"], {"A01": True, "A02": True, "G02": True})
        self.assertTrue(report["unchanged_rest"])
        self.assertFalse(self.call(*cmp, *args[:-2], passed=False)["unchanged_rest"])
        mismatched = self.call(*cmp, *args[:-1], "A02=gallery/2.png", passed=False)
        self.assertFalse(mismatched["matches_by_slot"]["A02"])
        self.assertFalse(mismatched["matches_replacement"])
        self.call(*cmp, *args, "--replace", "G2=third.png", passed=False)
        self.call(*cmp, *args, "--replace", "G01=gallery/1.png", passed=False)
        page = self.root / "r2/site/index.html"
        html = page.read_text()
        for marker in ("</style>", "</script>", "甲"):
            self.assertIn(marker, html)
            page.write_text(html.replace(marker, " " + marker, 1))
            self.assertFalse(self.call(*cmp, *args, passed=False)["unchanged_rest"])

    def test_rejected_batch_leaves_no_partial_changes(self):
        self.create()
        (self.root / "broken.png").write_bytes(b"broken")
        (self.root / "alias.png").write_bytes((self.root / "new.png").read_bytes())
        (self.root / "linked.png").symlink_to(self.root / "new.png")
        def snapshot():
            return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        before = snapshot()
        for last in ("G01=detail/1.png", "G1=detail/2.png", "A03=gallery/2.png",
                     "G03=detail/2.png", "A00=gallery/2.png", "A01=", "A01=missing.png",
                     "A01=linked.png", "A01=alias.png", "A01=broken.png", "A01=detail/2.png",
                     "A01=project/index.html", "G02", "X01=new.png"):
            with self.subTest(last=last):
                proc = subprocess.run([sys.executable, "-B", str(SCRIPTS / "preview.py"),
                                       "update", "--project", "project", "--out", "r2",
                                       "--replace", "G01=new.png", "--replace", last],
                                      cwd=self.root, capture_output=True, text=True)
                self.assertEqual(proc.returncode, 1)
                self.assertNotIn("Traceback", proc.stderr)
                self.assertEqual(snapshot(), before)
                self.assertFalse((self.root / "r2").exists())
        self.call("preview.py", "verify", "--project", "project", "--out", "r1")

    def test_two_gallery_replacements_and_legacy_format(self):
        self.create()
        args = ("--replace", "G01=new.png", "--replace", "G02=gallery/1.png")
        self.call("preview.py", "update", "--project", "project", "--out", "r2", *args)
        self.assertEqual(self.call("compare.py", "r1", "r2", *args)["changed"], ["G01", "G02"])
        self.call("preview.py", "update", "--project", "project", "--out", "r3",
                  "--replace", "G02=gallery/2.png")
        single = self.call("compare.py", "r2", "r3", "--only", "G02", "--expect", "gallery/2.png")
        self.assertEqual(single["only"], "G02")
        self.assertEqual(set(single), {"before", "after", "changed", "only", "unchanged_rest",
                                       "matches_replacement", "ok"})
        self.assertEqual(single, self.call("compare.py", "r2", "r3", "--replace", "G02=gallery/2.png"))

    def test_tampered_asset(self):
        self.pair(True)
        next((self.root / "r2/site/assets").iterdir()).write_bytes(b"corrupted")
        result = self.call("compare.py","r1","r2","--only","A02", passed=False)
        self.assertIn("Changed bytes", result["error"])

    @unittest.skipUnless(os.environ.get("PREVIEW_BROWSER") == "1", "opt in to browser")
    def test_middle_slot_screenshots_and_bounds(self):
        for folder in ("gallery", "detail"):
            Image.new("RGB", (80, 80), "gold").save(self.root / folder / "3.png")
        (self.root / "meta.json").write_text('{"title":"Test","aPlusModules":{"order":[2,0,1]}}')
        self.create(True)
        Image.new("RGB", (80, 90), "blue").save(self.root / "blue.png")
        args = ("--replace", "G02=new.png", "--replace", "A02=blue.png")
        self.call("preview.py", "update", "--project", "project", "--out", "r2", *args)
        self.assertTrue(self.call("compare.py", "r1", "r2", *args)["ok"])
        cmd = ("check_browser.py", "r2/site/index.html")
        check = self.call(*cmd, "--responsive", "--slot", "G02", "--slot", "A02", "--shots", "shots")
        entry = check["files"][0]
        self.assertEqual(len(entry["screenshots"]), 12)
        for view in entry["views"]:
            if view["js"] and view["viewport"] in (375, 390, 1440):
                self.assertEqual(view["interactions"]["slots"], {"G02": True, "A02": True})
        for slot, rgb in (("G02", (255, 255, 255)), ("A02", (0, 0, 255))):
            with Image.open(self.root / f"shots/01-{slot}.png") as shot:
                self.assertEqual(shot.width, 375)
                self.assertEqual(shot.getpixel((shot.width // 2, shot.height // 2))[:3], rgb)
        bad = self.call(*cmd, "--slot", "A04", passed=False)
        self.assertIn("A04", bad["files"][0]["errors"][0])

    @unittest.skipUnless(os.environ.get("PREVIEW_BROWSER") == "1", "opt in to browser")
    def test_responsive_browser(self):
        self.pair(True)
        check = self.call("check_browser.py", "r2/preview.html", "r2/preview-Feishu.html",
                          "r2/site/index.html", "--responsive", "--shots", "shots")
        for entry in check["files"]:
            views = {v["viewport"]:v for v in entry["views"] if v["js"]}
            self.assertEqual(views[390]["contentWidth"], 390)
            self.assertTrue(views[1440]["desktopColumns"])
            self.assertEqual(len(entry["screenshots"]), 6)
            for w in (375, 390, 1440):
                self.assertTrue(views[w]["interactions"]["last"])
                self.assertTrue(views[w]["interactions"]["escape"])

    @unittest.skipUnless(os.environ.get("PREVIEW_BROWSER") == "1", "opt in to browser")
    def test_fixed_never_certifies_desktop(self):
        self.pair()
        self.call("check_browser.py", "r2/site/index.html")
        fail = self.call("check_browser.py", "r2/site/index.html", "--responsive", passed=False)
        for w in (390, 1440):
            self.assertTrue(any(f"{w}px" in msg for msg in fail["files"][0]["errors"]))


if __name__ == "__main__":
    unittest.main()
