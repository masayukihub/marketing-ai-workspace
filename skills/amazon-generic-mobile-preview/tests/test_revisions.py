"""Verify changes on actual generated files. Set PREVIEW_BROWSER=1 for Chromium."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class Viewports(unittest.TestCase):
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

    def pair(self, responsive=False):
        self.call("preview.py", "create", "--images", "gallery", "--aplus", "detail",
                  "--meta", "meta.json", "--project", "project", "--out", "r1",
                  *(["--responsive"] if responsive else []))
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

    def test_tampered_asset(self):
        self.pair(True)
        next((self.root / "r2/site/assets").iterdir()).write_bytes(b"corrupted")
        result = self.call("compare.py","r1","r2","--only","A02", passed=False)
        self.assertIn("Changed bytes", result["error"])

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
