import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from snapshot import compare


def example():
    raw = (ROOT / "references/snapshot.md").read_text(encoding="utf8")
    return json.loads(raw.split("```json", 1)[1].split("```", 1)[0])


def newer(batch, n=2):
    return {**copy.deepcopy(batch), "batch_id": f"b{n}", "as_of": f"2026-11-{n:02}T11:00:00+09:00"}


def coverage(*batches):
    return compare(batches)["source_coverage"][0]


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.a = example()
        self.b = newer(self.a)
        self.src = self.b["sources"][0]
        self.row = self.src["records"][0]

    def test_baseline(self):
        c = coverage(self.a)
        self.assertEqual(c["comparison"], "baseline")
        self.assertIsNone(c["changes"])
        self.assertEqual(c["observed_count"], 1)

    def test_replay_same_batch(self):
        self.assertFalse(any(coverage(self.a, self.a)["changes"].values()))

    def test_duplicate_merged(self):
        self.src["records"].append(self.row.copy())
        self.assertEqual(coverage(self.b)["observed_count"], 1)

    def test_conflicting_id(self):
        self.src["records"].append(dict(self.row, stars=5))
        self.assertRaises(ValueError, compare, [self.b])

    def test_changed_quote(self):
        self.row["excerpt"] += " 便利。"
        c = coverage(self.a, self.b)["changes"]
        self.assertEqual(len(c["edited"]), 1)
        self.assertEqual(c["added"], [])

    def test_repost_across_channels(self):
        self.b["sources"].append(dict(self.src, channel="X", shop="public",
            records=[dict(self.row, relation="repost", review_id="r-19", source_url="https://example.org/a")]))
        r = compare([self.b])
        self.assertEqual(len(r["evidence"]), 2)
        self.assertEqual(r["product_cases"][0]["observed_cases"], 1)

    def test_repost_alone(self):
        self.row["relation"] = "repost"
        self.assertEqual(compare([self.b])["product_cases"][0]["observed_cases"], 0)

    def test_followup(self):
        self.a["sources"][0]["records"][0]["state"] = self.row["state"] = "open"
        self.src["records"].append(dict(self.row, relation="followup", review_id="r-20",
                                           excerpt="解決しました。", state="resolved"))
        c = coverage(self.a, self.b)["changes"]
        self.assertEqual(c["added"], c["followups"])
        self.assertEqual(len(c["resolved"]), 1)
        self.assertEqual(compare([self.a, self.b])["product_cases"][0]["observed_cases"], 1)
        self.assertFalse(any(coverage(self.b, newer(self.b, 3))["changes"].values()))

    def test_no_basis(self):
        del self.row["case_basis"]
        self.assertRaises(ValueError, compare, [self.b])

    def test_same_quote_distinct_sources(self):
        row = dict(self.row, review_id="different")
        del row["case_id"], row["case_basis"]
        self.src["records"].append(row)
        self.assertEqual(compare([self.b])["product_cases"][0]["observed_cases"], 2)

    def test_case_separate_for_bundle(self):
        self.b["sources"].append(dict(self.src, product="bundle", records=[dict(self.row, product="bundle")]))
        self.assertEqual(len(compare([self.b])["product_cases"]), 2)

    def test_blocked(self):
        self.src.update(status="blocked", records=[], limitation="no access")
        c = coverage(self.a, self.b)
        self.assertEqual(c["previous_complete_at"], self.a["as_of"])
        self.assertIsNone(c["observed_count"])
        self.assertIsNone(c["changes"])
        d = coverage(self.a, self.b, newer(self.a, 3))
        self.assertEqual(d["previous_batch_id"], self.a["batch_id"])
        self.assertFalse(any(d["changes"].values()))

    def test_partial(self):
        self.src.update(status="partial", limitation="only first page")
        c = coverage(self.a, self.b)
        self.assertEqual(c["observed_count"], 1)
        self.assertIsNone(c["changes"])

    def test_zero(self):
        self.src["records"] = []
        self.assertRaises(ValueError, compare, [self.b])
        self.src["zero_confirmed"] = True
        c = coverage(self.a, self.b)
        self.assertEqual(len(c["changes"]["not_seen"]), 1)
        self.assertEqual(c["observed_count"], 0)
        self.assertEqual(c["changes"]["resolved"], [])

    def test_scope_change(self):
        for field in ("shop", "source_url", "channel", "scope", "market"):
            b = copy.deepcopy(self.b)
            b["sources"][0][field] += "-alt"
            c = coverage(self.a, b)
            self.assertEqual(c["comparison"], "not_comparable")
            self.assertIsNone(c["changes"])
            self.assertEqual(len(compare([self.a, b])["not_rechecked"]), 1)

    def test_question_not_issue(self):
        self.row.pop("stars")
        self.row.update(kind="question", state="open")
        self.assertRaises(ValueError, compare, [self.b])
        self.row["state"] = "unknown"
        case = next(iter(compare([self.b])["product_cases"][0]["cases"].values()))
        self.assertEqual(case["direct_kinds"], ["question"])

    def test_untrusted_fields(self):
        for field, value in [
            ("product", "other"), ("batch_id", "other"), ("rating_scope", "parent"),
            ("stars", 7), ("source_url", "https://example.org/x?prev_access_key=x"),
            ("published_at", "2028-01-01T00:00:00+09:00"), ("published_at", "2026-01-01")
        ]:
            b = copy.deepcopy(self.b)
            b["sources"][0]["records"][0][field] = value
            with self.subTest(field=field):
                self.assertRaises(ValueError, compare, [b])

    def test_batch_mismatch(self):
        self.assertRaises(ValueError, compare, [self.b, self.a])
        self.b["batch_id"] = self.a["batch_id"]
        self.assertRaises(ValueError, compare, [self.a, self.b])

    def test_cli_stdout(self):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/snapshot.py"),
                                 "-"], input=json.dumps(self.a).encode(), capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), compare([self.a]))


if __name__ == "__main__":
    unittest.main()
