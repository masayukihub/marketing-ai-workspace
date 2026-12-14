import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sales_window import assess


class SalesWindow(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(date_jst=f"2030-01-0{i}", units=i, kind="actual") for i in range(1, 8)]
        self.group = dict(brand="demo", project="p", sku="A", variant="black", bundle="single",
                          channel="official", scope="excl-kits", rows=self.rows)
        self.data = dict(expected_through_jst="2030-01-07", series=[self.group])

    def result(self):
        return assess(self.data)["series"][0]

    def test_only_verified_zeros(self):
        self.assertEqual(self.result()["units_7d"], 28)
        self.rows[-1]["units"] = 0
        self.assertIsNone(self.result()["units_7d"])
        self.rows[-1]["zero_verified"] = True
        r = self.result()
        self.assertEqual((r["last_actual"],r["last_positive"],r["units_7d"]),
                         ("2030-01-07","2030-01-06",21))

    def test_mixed_placeholders_and_future(self):
        self.rows[:] = self.rows[:1] + [dict(row, kind=kind) for row,kind in zip(
            self.rows[1:], ("formula_zero", "blank", "forecast", "unknown"))]
        self.rows.append(dict(date_jst="2030-01-08", units=8, kind="actual"))
        r = self.result()
        self.assertEqual(r["last_actual"], "2030-01-01")
        self.assertEqual(len(r["missing"]),6)
        self.assertFalse(r["complete"])

    def test_separate_bundles(self):
        self.data["series"].append(dict(self.group, bundle="kit", rows=[]))
        a, b = assess(self.data)["series"]
        self.assertEqual(a["units_7d"],28)
        self.assertIsNone(b["units_7d"])
        self.data["series"].append(copy.deepcopy(self.group))
        with self.assertRaises(ValueError):
            assess(self.data)

    def test_conflicting_day(self):
        self.rows.append(dict(self.rows[0]))
        self.assertEqual(self.result()["units_7d"],28)
        self.rows[-1]["units"] = 4
        self.assertEqual(self.result()["conflicting"],["2030-01-01"])
        self.assertIsNone(self.result()["units_7d"])

    def test_invalid_units(self):
        for n in (-1, None, True, "3"):
            self.rows[1]["units"] = n
            with self.assertRaises(ValueError):
                self.result()
