import csv
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import commerce_ops as ops


def item(i=1, **kw):
    return {"Brand": "Demo", "Handle": f"item-{i}", "Title": f"Light {i}", "Variant SKU": f"S{i}",
            "Variant Price": "320", "Image Src": f"https://test.invalid/{i}.jpg", **kw}


def metric(role="current", **kw):
    month = "02" if role == "current" else "01"
    return dict(Brand="Demo", Role=role, Channel="EDM", Campaign="Winter", Creative="A", Audience="New",
                Definition="unique", Attribution="7d-click", Currency="USD",
                Start=f"2026-{month}-01", End=f"2026-{month}-07", Delivered="100", Opens="50", Clicks="10") | kw


class Checks(unittest.TestCase):
    def setUp(self):
        # All temporary fixtures are generated here and removed after each test.
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def table(self, name, rows):
        path = self.root / (name + ".csv")
        with path.open("w", encoding="utf-8-sig", newline="") as fp:
            w = csv.DictWriter(fp, fieldnames=sorted(set().union(*(r.keys() for r in rows))))
            w.writeheader()
            w.writerows(rows)
        return path

    def diff(self, old, new, **kw):
        return ops.catalog(self.table("old", old), self.table("new", new), "Demo", "USD", **kw)

    def test_bulk(self):
        data = [item(i) for i in range(775)]
        a = self.table("old", data)
        b = self.table("new", [item(0, **{"Variant Price": "399"})] + data[1:])
        start = time.perf_counter()
        x = ops.catalog(a, b, "Demo", "USD")
        y = ops.catalog(b, b, "Demo", "USD")
        elapsed = time.perf_counter() - start
        self.assertEqual((len(x["candidates"]), x["unchanged"], y["unchanged"]), (1, 774, 775))
        self.assertEqual(y["candidates"], [])
        print(f"775 products, two complete comparisons: {elapsed:.3f}s")

    def test_brand_isolation(self):
        with self.assertRaises(ValueError):
            self.diff([item()], [item(Brand="Other")])
        data = item()
        del data["Brand"]
        with self.assertRaises(ValueError):
            self.diff([data], [item()])
        self.assertEqual(self.diff([data], [item()], current_brand="Demo")["unchanged"], 1)

    def test_duplicates_and_scope(self):
        out = self.diff([item()], [item(2, **{"Variant SKU": "s1"}), item(3), item(3)])
        self.assertEqual(len(out["review"]), 3)
        self.assertEqual(out["outside_candidate_scope"], 1)
        self.assertFalse(out["candidates"])

    def test_changed_gallery_and_new_variant(self):
        red = item(**{"Option1 Value": "Red"})
        blue = item(**{"Option1 Value": "Blue", "Variant SKU": "Blue", "Image Src": "https://test.invalid/b"})
        change = self.diff([red], [red, blue])["candidates"][0]
        self.assertIn("images", change["fields"])
        self.assertEqual(change["variants"][0]["sku"], "Blue")
        self.assertIn("existing_variants_omitted", self.diff([red, blue], [red])["review"]["item-1"])

    def test_price_and_images(self):
        for row in [item(**{"Variant Price": "300"}), item(**{"Variant Price": "NaN"}),
                    item(**{"Currency": "JPY"}), item(**{"Image Src": "broken"})]:
            self.assertIn("item-1", self.diff([item()], [row], minimum="300")["review"])

    def test_priority(self):
        rows = [item(Source="A"), item(Source="B", **{"Variant Price": "399"})]
        self.assertTrue(self.diff([item()], rows)["review"])
        self.assertEqual(self.diff([item()], rows, preferred_source="A")["unchanged"], 1)
        self.assertEqual(self.diff([item()], rows, preferred_source="B")["candidates"][0]["source"], "B")

    def test_pages(self):
        (self.root / "index.html").write_text('<a href="a">A</a><img src="/missing"><a href="#bad">B</a>')
        (self.root / "a.html").write_text('<select name="id"><option value="1">A</option></select>')
        config = self.root / "ids.json"
        config.write_text('{"a.html":["1","2"]}')
        out = ops.pages(self.root, config)
        self.assertEqual([p["reason"] for p in out["review"]], ["missing_target", "missing_anchor", "variant_mismatch"])
        self.assertEqual(out["review"][-1]["missing"], ["2"])

    def test_segmentation(self):
        for other in [metric(Attribution="1d"), metric(Audience="Repeat"), metric(Currency="JPY"),
                      metric(Channel="KOL", Delivered="", Opens="", Views="300")]:
            out = ops.brief(self.table("results", [metric("baseline"), other]), "Demo")
            self.assertEqual(len(out["review"]), 2)
            self.assertTrue(all("ratio_delta" not in r for r in out["observations"]))

    def test_bad_metrics(self):
        for rows in [[metric(), metric()], [metric(Delivered="0")], [metric(Clicks="121")],
                     [metric("baseline"), metric(End="2026-02-20")]]:
            out = ops.brief(self.table("results", rows), "Demo")
            self.assertTrue(out["review"])
            self.assertFalse(out["next_checks"])

    def test_unverified(self):
        out = ops.brief(self.table("raw", [metric("baseline", Attribution="TBD"), metric(Attribution="TBD")]), "Demo")
        self.assertTrue(out["review"])
        self.assertNotIn("ratio_delta", out["observations"][0])

    def test_gallery_reorder(self):
        additional = item(**{"Title": "", "Variant SKU": "", "Variant Price": "", "Image Src": "https://test.invalid/2"})
        out = self.diff([item(), additional], [additional, item()])
        self.assertEqual(len(out["candidates"][0]["gallery"]["reordered"]), 2)

    def test_cli(self):
        path = self.table("results", [metric("baseline"), metric(Clicks="5")])
        r = subprocess.run([sys.executable, "-B", ops.__file__, "brief", str(path), "--brand", "Demo"],
                           check=True, capture_output=True, text=True)
        out = json.loads(r.stdout)
        self.assertEqual(out["observations"][0]["ratio_delta"]["unique_click_per_delivery"], -.05)
        self.assertEqual(len(out["next_checks"]), 1)
        self.assertTrue(out["internal_only"])


if __name__ == "__main__":
    unittest.main()
