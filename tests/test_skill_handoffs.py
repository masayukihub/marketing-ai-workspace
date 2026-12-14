"""Run the independent activity, email and review checks on one synthetic offer."""
import copy
import importlib.util
import json
import unittest
from pathlib import Path


SKILLS = Path(__file__).resolve().parents[1] / "skills"


def module(name, script):
    spec = importlib.util.spec_from_file_location(script, SKILLS / name / "scripts" / (script + ".py"))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


campaign = module("switchbot-japan-campaign", "campaign_check")
email = module("switchbot-japan-edm", "edm_project")
bridge = module("switchbot-japan-edm", "check_campaign")
review = module("switchbot-jp-edm-review", "handoff")


class Handoffs(unittest.TestCase):
    def setUp(self):
        ledger = SKILLS / "switchbot-japan-campaign" / "assets" / "ledger.example.json"
        self.ledger = json.loads(ledger.read_text(encoding="utf-8"))
        self.offer = self.ledger["offers"][0]
        self.offer.update(msrp=12000, regular_price=10000, discount_basis="regular_price",
                          discount_source_id="S")
        # Keep the email data independent so cross-checks cannot pass by construction.
        period = dict(start="2030-12-03T01:00:00Z", end="2030-12-05T14:59:59Z", status="confirmed")
        self.price = dict(id="price", product_id="item", channel="official", currency="JPY",
                          tax="included", msrp=12000, regular_price=10000, price=8200,
                          discount_basis="regular_price", discount_percent=18,
                          discount_source_id="file1", campaign_offer_id="O", audience_ids=["existing"],
                          source_ids=["file1"], status="approved", period=period)
        card = dict(id="top", type="product", product_ids=["item"], offer_ids=["price"],
                    copy={"headline": "デモ商品"})
        issue = dict(id="01", channel_scope=["official"], audience_ids=["existing"],
                     send_at="2030-12-05T23:59:59+09:00", period=period.copy(),
                     subject_options=[dict(subject=f"テスト {i}", preheader="テスト用") for i in range(3)],
                     modules=[card, dict(id="end", type="footer", footer_id="common")])
        self.project = dict(schema_version=1, project_id="sample", brand="DEMO", market="JP",
                            revision=1, synthetic_example=True, coupons=[], issues=[issue],
                            sources=[dict(id="file1", status="approved", approval_ref="test", file="demo")],
                            products=[dict(id="item", sku="D1", variant="white", bundle="single",
                                           name="デモ", model="D1", color="white", source_ids=["file1"])],
                            footers=[dict(id="common", source_ids=["file1"])], offers=[self.price])

    def test_price_and_effective_period(self):
        self.assertFalse(campaign.inspect(self.ledger)["issues"])
        result = email.validate_project(self.project)
        self.assertEqual(result["status"], "data_checks_passed", result)
        self.assertEqual(result["discounts"]["price"]["display_percent"], 18)
        report = bridge.compare(self.ledger, self.project)
        self.assertEqual(report["status"], "CONSISTENT", report)
        self.assertFalse(report["publish_authorized"] or report["production_ready"])
        self.price["period"]["end"] = self.offer["end"]
        self.assertEqual(bridge.compare(self.ledger, self.project)["status"], "NEED_CONFIRMATION")

    def test_price_change_only_reopens_references(self):
        previous = copy.deepcopy(self.ledger)
        self.offer.update(price=8000, percent_off=20)
        changes = campaign.compare(self.ledger, previous)
        affected = campaign.handoff(self.ledger, changes, previous)["by_medium"]
        self.assertEqual(set(affected), {"LINE", "EDM"})
        self.assertEqual(affected["EDM"][0]["action"], "confirm")
        self.assertEqual(bridge.compare(self.ledger, self.project)["status"], "NEED_CONFIRMATION")
        self.ledger["modules"][0]["price"] = 8000
        self.price.update(price=8000, discount_percent=20)
        self.assertFalse(campaign.inspect(self.ledger)["issues"])
        self.assertEqual(email.validate_project(self.project)["discounts"]["price"]["saving_jpy"], 2000)
        self.assertFalse(bridge.compare(self.ledger, self.project)["findings"])

    def test_edit_recheck_is_evidence_only(self):
        notes = dict(project_id="sample", revision=1, comments=[
            dict(id="E01", issue_id="01", module_id="top", kind="text", field="headline",
                 before="デモ商品", after="デモ商品（単品）", send=True, approved=True)])
        ticket = review.handoff(email.snapshot_project(self.project), notes)
        self.assertNotIn("send", ticket["comments"][0])
        revised = copy.deepcopy(self.project)
        revised["revision"] += 1
        revised["issues"][0]["modules"][0]["copy"]["headline"] = "デモ商品（単品）"
        result = email.recheck(self.project, revised, ticket)
        self.assertEqual(result["checks"][0]["result"], "replacement_found")
        self.assertFalse(result["checks"][0]["resolved"] or result["approval_changed"])
        self.assertTrue(result["manual_review_required"])
        with self.assertRaises(ValueError):
            review.handoff(email.snapshot_project(revised), notes)
