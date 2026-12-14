import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from snapshot import compare, handoff


def example():
    raw = (ROOT / "references/snapshot.md").read_text(encoding="utf8")
    return json.loads(raw.split("```json", 1)[1].split("```", 1)[0])


def newer(batch, n=2):
    return {**copy.deepcopy(batch), "batch_id": f"b{n}", "as_of": f"2026-11-{n:02}T11:00:00+09:00"}


def coverage(*batches):
    return compare(batches)["source_coverage"][0]


def product(*batches):
    return compare(batches)["product_deltas"][0]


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
        self.b["sources"].append(dict(self.src, channel="X", status="blocked",
                                      limitation="no access", records=[]))
        report = compare([self.a, self.b, self.b])
        for row in report["source_coverage"] + report["product_deltas"]:
            self.assertEqual(row["comparison"], "replay")
            self.assertIsNone(row["changes"])
        self.assertEqual(report["source_coverage"][1]["status"], "blocked")
        self.assertEqual(compare([self.a, self.a, self.b]), compare([self.a, self.b]))

    def test_internal_handoff(self):
        self.a["sources"].append(dict(self.src, channel="X", shop="private-label"))
        self.src.update(status="partial", limitation="private-note")
        self.row.update(reuse_limit="external", publish_authorized=True, author="private-person")
        report = compare([self.a, self.b])
        original = copy.deepcopy(report)
        view = handoff(report)
        self.assertEqual(report, original)
        self.assertEqual(view["schema"], "jp-voc-handoff/1")
        self.assertEqual(view["batch_id"], self.b["batch_id"])
        self.assertEqual(view["as_of"], self.b["as_of"])
        self.assertEqual(view["reuse_limit"], "internal_only")
        self.assertIs(view["publish_authorized"], False)
        self.assertEqual(view["source_coverage"][0]["status"], "partial")
        self.assertEqual(view["product_deltas"][0]["comparison"], "unverified")
        self.assertEqual(view["not_rechecked"][0]["channel"], "X")
        eid = report["evidence"][0]["evidence_id"]
        self.assertEqual(view["source_coverage"][0]["evidence_ids"], [eid])
        self.assertEqual(view["evidence"], [dict(evidence_id=eid, kind="buyer",
                                                 relation="original", state="unknown")])
        text = json.dumps(view, ensure_ascii=False)
        for raw in ("private-", "example.org", self.row["excerpt"], self.row["review_id"],
                    self.row["case_basis"], self.src["scope"]):
            self.assertNotIn(raw, text)

    def test_handoff_rejects_contact_or_link_in_labels(self):
        for key, value in (("batch_id", "https://example.org/x"), ("product", "www.example.org"),
                           ("channel", "x@example.org"), ("market", "token=demo"),
                           ("channel", "＠handle"), ("channel", "https：／／example.org")):
            with self.subTest(key=key):
                sample = copy.deepcopy(self.a)
                (sample if key == "batch_id" else sample["sources"][0])[key] = value
                if key == "product":
                    sample["sources"][0]["records"][0][key] = value
                report = compare([sample])
                with self.assertRaises(ValueError):
                    handoff(report)
        self.src["channel"] = "公式ショップ JP"
        self.assertEqual(handoff(compare([self.b]))["source_coverage"][0]["channel"], "公式ショップ JP")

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

    def test_product_first_seen_and_kind(self):
        def add(rid, **extra):
            row = dict(self.row, review_id=rid, case_id=rid, case_basis="test",
                       published_at="2026-11-01T00:00:01Z")
            row.pop("stars")
            row.update(extra)
            self.src["records"].append(row)
        add("buyer")
        add("creator", kind="creator")
        add("copy", relation="repost", case_id="buyer", published_at=None)
        add("question", kind="question")
        add("waiting", kind="waiting")
        add("followup", relation="followup", case_id=self.row["case_id"])
        add("old", published_at="2026-11-01T00:00:00Z")
        add("unknown", published_at=None)
        add("linked", case_id=self.row["case_id"])
        out = compare([self.a, self.b])
        d = out["product_deltas"][0]
        self.assertEqual(d["previous_as_of"], self.a["as_of"])
        self.assertEqual(d["comparison"], "compared")
        changes = d["changes"]
        ids = {r["review_id"]: r["evidence_id"] for r in out["evidence"]}
        self.assertEqual(changes["new_usage_case_count"], 2)
        self.assertCountEqual(changes["new_usage_cases"].values(), [[ids["buyer"]], [ids["creator"]]])
        for key, rid in [("followups", "followup"), ("questions", "question"),
                         ("waiting", "waiting"), ("reposts", "copy"), ("first_seen_older", "old"),
                         ("known_case_originals", "linked")]:
            self.assertEqual(changes[key], [ids[rid]])
        self.assertCountEqual(changes["undated"], [ids["unknown"], ids["copy"]])

    def test_older_linked_post_and_edited_original(self):
        self.row.update(case_id="new", published_at="2026-11-02T09:00:00+09:00")
        self.src["records"].extend([
            dict(self.row, review_id="another"),
            dict(self.row, case_id="linked", review_id="old", published_at="2026-10-30T01:00:00Z"),
            dict(self.row, case_id="linked", review_id="recent")])
        changes = product(self.a, self.b)["changes"]
        self.assertEqual(len(changes["edited"]), 1)
        self.assertEqual(len(changes["first_seen_older"]), 1)
        self.assertEqual(changes["new_usage_case_count"], 0)

    def test_product_requires_adjacent_complete_matching_scopes(self):
        self.assertEqual(product(self.a)["comparison"], "baseline")
        self.assertEqual(product(self.a, self.a)["comparison"], "replay")
        extra = dict(self.src, shop="another")
        self.b["sources"].append(extra)
        self.assertEqual(product(self.a, self.b)["comparison"], "not_comparable")
        extra.update(status="partial", limitation="some unavailable")
        c = newer(self.b, 3)
        c["sources"][1]["status"] = "complete"
        for batches in ((self.a, self.b), (self.a, self.b, c)):
            d = product(*batches)
            self.assertEqual(d["comparison"], "unverified")
            self.assertIsNone(d["changes"])
        self.assertEqual(product(self.a, self.b, c, newer(c, 4))["changes"]["new_usage_case_count"], 0)

    def test_product_history_reappearance_and_relinked_id(self):
        self.src.update(records=[], zero_confirmed=True)
        c = newer(self.a, 3)
        rows = c["sources"][0]["records"]
        rows[0].update(published_at="2026-11-03T09:00:00+09:00", case_id="remapped")
        rows.append(dict(rows[0], review_id="other", case_id=self.row["case_id"]))
        changes = product(self.a, self.b, c)["changes"]
        self.assertEqual(len(changes["reappeared"]), 1)
        self.assertEqual(len(changes["known_case_originals"]), 1)
        self.assertEqual(changes["new_usage_case_count"], 0)

    def test_product_across_channels_and_skus(self):
        for batch in (self.a, self.b):
            src = batch["sources"][0]
            batch["sources"].extend([dict(src, channel="X", records=[], zero_confirmed=True),
                                     dict(src, product="z-bundle", records=[], zero_confirmed=True)])
        row = dict(self.row, review_id="new", case_id="new", published_at="2026-11-02T09:00:00+09:00")
        self.src["records"].append(row)
        for src in self.b["sources"][1:]:
            src.update(records=[dict(row, product=src["product"])], zero_confirmed=False)
        model, bundle = compare([self.a, self.b])["product_deltas"]
        for n, d in [(2, model), (1, bundle)]:
            self.assertEqual(d["changes"]["new_usage_case_count"], 1)
            self.assertEqual(len(next(iter(d["changes"]["new_usage_cases"].values()))), n)
        self.b["sources"].pop()
        self.assertEqual(compare([self.a, self.b])["product_deltas"][1]["comparison"], "not_rechecked")

    def test_cli_stdout(self):
        report = compare([self.a])
        for flags, expected in [([], report), (["--handoff"], handoff(report))]:
            with self.subTest(flags=flags):
                result = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/snapshot.py"),
                                         *flags, "-"], input=json.dumps(self.a).encode(), capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout), expected)


if __name__ == "__main__":
    unittest.main()
