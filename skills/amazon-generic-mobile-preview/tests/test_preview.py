"""Offline fixture tests. No product material, credentials, network or browser needed."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

CLI = Path(__file__).resolve().parents[1] / "scripts/preview.py"


def picture(path, n):
    Image.new("RGB", (29, 35), (n, 100, 120)).save(path)


class Preview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.g = self.root / "input"
        self.g.mkdir()
        self.p = self.root / "project"
        self.m = self.p / "data/listing-assets.json"
        for i in (10, 2, 3):
            picture(self.g / f"g{i}.png", i)

    def run_cli(self, command, out, *args, fail=False):
        cmd = [sys.executable, "-B", str(CLI), command, "--project", str(self.p),
               "--out", str(self.root / out)]
        if command == "create":
            cmd += ["--images", str(self.g), "--title", "日文 <script>alert(0)</script> $css"]
        result = subprocess.run(cmd + list(map(str, args)), capture_output=True, text=True)
        if fail:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_sort_escape_and_copy(self):
        picture(self.g / "z-cover.png", 50)
        before = {p.name:p.read_bytes() for p in self.g.iterdir()}
        result = self.run_cli("create", "r1")
        self.assertEqual(result["gallery"], ["z-cover.png", "g2.png", "g3.png", "g10.png"])
        self.assertFalse(result["notes"])
        self.assertEqual({p.name:p.read_bytes() for p in self.g.iterdir()}, before)
        for f in (self.root / "r1").rglob("*.html"):
            html = f.read_text()
            self.assertIn("&lt;script&gt;alert(0)&lt;/script&gt; $css", html)
            self.assertNotIn("<script>alert", html)
            self.assertEqual(html.count("<img data-gallery"), 4)
            self.assertEqual(html.count("src=\"data:image/"), 0 if f.name == "index.html" else 4)
        for e in json.loads(self.m.read_text())["images"]:
            self.assertEqual((self.p / e["src"]).read_bytes(), before[e["original"]])
        self.run_cli("verify", "r1")

    def test_one_replacement_and_full_refresh(self):
        a = self.root / "details"
        a.mkdir()
        picture(a / "A01.jpg", 85)
        picture(a / "A02.jpg", 90)
        meta = self.root / "meta.json"
        meta.write_text(json.dumps({"delivery":"指定", "styles":["A", "B"], "price":"￥100",
                                    "aPlusModules":{"order":[1,0], "navTitles":["甲","乙"]}}))
        self.run_cli("create", "r1", "--aplus", a, "--meta", meta)
        prior = json.loads(self.m.read_text())
        old_html = (self.root / "r1/preview.html").read_bytes()
        picture(self.root / "new.png", 45)
        self.run_cli("update", "r2", "--replace", f'G02={self.root / "new.png"}')
        curr = json.loads(self.m.read_text())
        self.assertNotEqual(curr["images"][1], prior["images"][1])
        curr["images"][1] = prior["images"][1]
        self.assertEqual(curr, prior)
        self.assertEqual((self.root / "r1/preview.html").read_bytes(), old_html)
        self.run_cli("verify", "r2")
        self.run_cli("update", "r3", "--images", self.g, "--main", "g10.png")
        latest = json.loads(self.m.read_text())
        self.assertEqual(latest["images"][0]["original"], "g10.png")
        latest.pop("images")
        prior.pop("images")
        self.assertEqual(latest, prior)
        self.assertEqual(len(list((self.root / "r3/site/assets").iterdir())), 5)
        self.run_cli("build", "r4")
        self.run_cli("verify", "r4")

    def test_detail_slot_follows_display_order(self):
        detail = self.root / "detail"
        detail.mkdir()
        picture(detail / "a.png", 81)
        picture(detail / "b.png", 82)
        meta = self.root / "meta.json"
        meta.write_text('{"aPlusModules":{"order":[1,0],"navTitles":["A","B"]}}')
        self.run_cli("create", "v1", "--aplus", detail, "--meta", meta)
        before = json.loads(self.m.read_text())
        picture(self.root / "edit.png", 83)
        result = self.run_cli("update", "v2", "--replace", f'A01={self.root / "edit.png"}')
        self.assertEqual(result["detail_order"], ["edit.png", "a.png"])
        after = json.loads(self.m.read_text())
        self.assertEqual(after["aPlusImages"][1]["original"], "edit.png")
        after["aPlusImages"][1] = before["aPlusImages"][1]
        self.assertEqual(after, before)
        self.run_cli("update", "v3", "--replace", f'A00={self.root / "edit.png"}', fail=True)
        self.run_cli("verify", "v2")

    def test_corrupt_and_ambiguous(self):
        picture(self.g / "hero.png", 23)
        picture(self.g / "main.png", 24)
        res = self.run_cli("create", "r1")
        self.assertIn("2 explicit", res["notes"][0])
        old = self.m.read_bytes()
        saved = set((self.p / "assets").iterdir())
        picture(self.g / "a.png", 31)
        (self.g / "z.png").write_bytes(b"not an image")
        self.run_cli("update", "r2", "--images", self.g, fail=True)
        self.run_cli("update", "r2", "--replace", f'G99={self.g / "a.png"}', fail=True)
        self.assertEqual(old, self.m.read_bytes())
        self.assertEqual(saved, set((self.p / "assets").iterdir()))
        self.assertFalse((self.root / "r2").exists())

    def test_paths_and_no_clobber(self):
        self.run_cli("create", "input/out", fail=True)
        self.run_cli("create", "r1", "--name", "../out", fail=True)
        self.run_cli("create", "r1")
        self.run_cli("build", "r1", fail=True)
        self.run_cli("update", "r2", "--images", self.p / "assets", fail=True)
        self.run_cli("verify", "r1")
        (self.root / "r1/site/temp").write_text("unexpected")
        self.run_cli("verify", "r1", fail=True)

    def test_tamper(self):
        self.run_cli("create", "r1")
        path = self.root / "r1/preview-Feishu.html"
        path.write_text(path.read_text().replace("日文", "tamper"))
        self.run_cli("verify", "r1", fail=True)
        asset = next((self.p / "assets").iterdir())
        picture(asset, 66)
        self.assertIn("Changed asset", self.run_cli("build", "r2", fail=True))

    def test_legacy_only_when_requested(self):
        self.run_cli("create", "r1", "--light-bars", fail=True)
        for i in range(6):
            picture(self.g / f"x{i}.png", 111+i)
        self.run_cli("create", "r1", "--light-bars", fail=True)
        self.run_cli("create", "r1", "--light-bars", "--main", "g3.png")
        (self.g / "g2.png").unlink()
        self.run_cli("update", "r2", "--images", self.g, "--main", "g3.png", fail=True)

    def test_one_image_and_invalid_order(self):
        (self.g / "g10.png").unlink()
        (self.g / "g2.png").unlink()
        meta = self.root / "meta.json"
        meta.write_text('{"aPlusModules":{"order":[0,0]}}')
        self.run_cli("create", "r1", "--meta", meta, fail=True)
        self.assertFalse(self.p.exists())
        self.run_cli("create", "r1")
        self.assertNotIn("<button data-go", (self.root / "r1/preview.html").read_text())


if __name__ == "__main__":
    unittest.main()
