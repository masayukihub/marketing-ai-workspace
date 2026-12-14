import copy
import unittest
from test_project_tools import edm, project


class OfferWindow(unittest.TestCase):
    def setUp(self):
        self.p=project()
        self.p["issues"]=self.p["issues"][:1]
        self.issue=self.p["issues"][0]
        self.issue.update(send_at="2030-10-10T00:00:00+09:00",audience_ids=["owners"])
        self.coupon=self.p["coupons"][0]
        self.coupon["audience_ids"]=["owners"]

    def result(self):
        return edm.validate_project(self.p)

    def test_exact_start_across_timezone(self):
        self.issue["send_at"]="2030-10-09T15:00:00Z"
        self.assertTrue(self.result()["ok"])
        self.issue["send_at"]="2030-10-09T14:59:59Z"
        self.assertFalse(self.result()["ok"])

    def test_expired_coupon_even_when_campaign_overlaps(self):
        self.issue["send_at"]="2030-10-15T00:00:00+09:00"
        self.coupon["period"]["end"]="2030-10-14T23:59:59+09:00"
        self.assertFalse(self.result()["ok"])
        self.issue["timing"]="advance"
        self.assertFalse(self.result()["ok"])

    def test_partial_coverage(self):
        self.p["offers"][0]["period"]["end"]="2030-10-12T12:00:00+09:00"
        self.assertTrue(self.result()["ok"])
        self.assertTrue(any("部分时段" in e["message"] for e in self.result()["pending"]))

    def test_preview_is_explicit_and_still_pending(self):
        self.issue.update(send_at="2030-10-09T10:00:00+09:00",timing="advance")
        self.assertTrue(self.result()["ok"])
        self.assertTrue(any("预告" in e["message"] for e in self.result()["pending"]))
        self.issue["modules"][1]["timing"]="live"
        self.assertFalse(self.result()["ok"])

    def test_local_advance(self):
        self.coupon["period"]["start"]="2030-10-11T10:00:00+09:00"
        self.assertFalse(self.result()["ok"])
        self.issue["modules"][3]["timing"]="advance"
        self.assertTrue(self.result()["ok"])

    def test_missing_or_naive(self):
        self.issue.pop("send_at")
        self.assertTrue(any(x["path"].endswith(".send_at") for x in self.result()["pending"]))
        self.issue["send_at"]="2030-10-10T10:00:00"
        self.assertFalse(self.result()["ok"])

    def test_coupon_audience(self):
        self.issue["audience_ids"]=["owners","prospects"]
        self.assertFalse(self.result()["ok"])
        self.coupon["audience_ids"]=["*"]
        self.assertTrue(self.result()["ok"])

    def test_multi_channel_partial(self):
        self.issue["channel_scope"].append("official")
        self.assertTrue(any("部分渠道" in e["message"] for e in self.result()["pending"]))
        self.issue["modules"][3]["channel_scope"]=["amazon"]
        self.assertFalse(any("部分渠道" in e["message"] for e in self.result()["pending"]))
        self.issue["modules"][3]["channel_scope"]=["official"]
        self.assertFalse(self.result()["ok"])

    def test_rounding_cannot_justify_overstatement(self):
        self.p["offers"][0].update(msrp=100000,price=80001,discount_percent=20)
        self.assertFalse(self.result()["ok"])


class Recheck(unittest.TestCase):
    def setUp(self):
        self.old=project()
        self.new=copy.deepcopy(self.old)
        self.new["revision"]+=1
        self.module=self.new["issues"][0]["modules"][0]
        snap=edm.snapshot_project(self.old)
        self.review={"project_id":snap["project_id"],"revision":snap["revision"],
                     "comments":[{"id":"E01-A","issue_id":"01","module_id":"hero","kind":"text",
                     "module_hash":snap["issues"]["01"]["modules"][0]["hash"],
                     "field":"headline","before":"デモ用の見出し","after":"新しい見出し"}]}

    def check(self):
        return edm.recheck(self.old,self.new,self.review)["checks"][0]

    def test_recheck_replacement_and_alternative(self):
        self.assertEqual(self.check()["result"],"original_text_remains")
        self.module["copy"]["headline"]="新しい見出し"
        self.assertEqual(self.check()["result"],"replacement_found")
        self.assertFalse(self.check()["resolved"])
        self.module["copy"]["headline"]="別案"
        self.assertEqual(self.check()["result"],"alternative_text")
        self.new["issues"][0]["modules"].pop(0)
        self.assertEqual(self.check()["result"],"missing_location")

    def test_guard_project_revision_and_duplicates(self):
        for key in ("project_id","revision"):
            with self.assertRaises(edm.ProjectError):
                edm.review_plan(self.old,{**self.review,key:"other"})
        self.review["comments"]*=2
        with self.assertRaises(edm.ProjectError): self.check()

    def test_changed_scope_or_bad_hash(self):
        self.new["issues"][0]["audience_ids"]=["new"]
        self.assertTrue(self.check()["module_changed"])
        self.review["comments"][0]["module_hash"]="invalid"
        self.assertEqual(self.check()["result"],"invalid_baseline")

    def test_different_module_image_rejected(self):
        issue=edm.snapshot_project(self.old)["issues"]["01"]
        self.review["comments"][0].update(kind="image",image_sha256="a"*64)
        manifest={"entries":[{"issue_id":"01","input_hash":issue["artifact_hash"],
                  "files":[{"module_ids":["footer"],"sha256":"a"*64}]}]}
        self.assertFalse(edm.review_plan(self.old,self.review,manifest)["ok"])
