from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
from legacy_edm import diagnose


def record(**kwargs):
    return dict(delivered=100, opens=50, clicks=10, reported_click_rate=0.2) | kwargs


class LegacyTests(unittest.TestCase):
    def check_one(self, data):
        out = diagnose({"records": [data]})
        self.assertFalse(out["unique_rate_verified"])
        return out["diagnostics"][0]

    def test_formula(self):
        self.assertEqual(self.check_one(record())["result"], "clicks_per_open")
        self.assertEqual(self.check_one(record(reported_click_rate="10%"))["result"], "clicks_per_delivered")
        self.assertEqual(self.check_one(record(reported_click_rate=10))["result"], "undetermined")

    def test_multiple(self):
        for row in [record(clicks=0, reported_click_rate=0), record(delivered=50)]:
            self.assertEqual(self.check_one(row)["result"], "ambiguous")

    def test_missing(self):
        row = record()
        del row["delivered"]
        result = self.check_one(row)
        self.assertIn("missing_delivered", result["issues"])
        self.assertEqual(result["result"], "undetermined")
        self.assertEqual(result["compatible"], ["clicks_per_open"])

    def test_bad_record(self):
        for data in [None, {}, record(clicks=-2), record(clicks=1.5), record(opens=0),
                     record(reported_click_rate="NaN"), record(clicks="Infinity")]:
            self.assertEqual(self.check_one(data)["result"], "undetermined")

    def test_threshold(self):
        self.assertEqual(self.check_one(record(reported_click_rate="0.2001"))["result"], "clicks_per_open")
        self.assertEqual(self.check_one(record(reported_click_rate="0.2002"))["result"], "undetermined")
        with self.assertRaises(ValueError):
            diagnose({"records": []}, "-1")

    def test_no_original_content(self):
        out = diagnose({"records": [record(theme="PRIVATE", other="PRIVATE")]})
        self.assertNotIn("PRIVATE", str(out))
        self.assertIn("empty_records", diagnose({"records": []})["issues"])
        with self.assertRaises(ValueError):
            diagnose([])


if __name__ == "__main__":
    unittest.main()
