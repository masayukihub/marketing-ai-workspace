"""Synthetic records only. No network, credentials, real evidence or filesystem writes."""
import copy
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("bridge", Path(__file__).resolve().parents[1] / "scripts/check_campaign.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


class CampaignBridge(unittest.TestCase):
    def setUp(self):
        product = dict(sku="D1", variant="white", bundle="single")
        terms = dict(price=8200, msrp=10000, channel="official", currency="JPY", tax="included", status="approved")
        self.offer = dict(terms, id="O", product_id="P", source="S", audience="owners",
                          start="2030-12-03T10:00:00+09:00", end="2030-12-06T00:00:00+09:00")
        self.module = dict(id="M", medium="EDM", product_id="P", offer_id="O", channel="official",
                           audience="owners", use_at=self.offer["start"], price=8200)
        self.ledger = dict(brand="DEMO", project="sample", market="JP", synthetic=True,
                           products=[dict(product, id="P", source="S", status="approved", name="Demo")],
                           sources=[dict(id="S", status="approved", revision="r1", evidence_ref="synthetic")],
                           offers=[self.offer], modules=[self.module])
        self.period = dict(start="2030-12-03T01:00:00Z", end="2030-12-05T14:59:59Z", status="confirmed")
        self.price = dict(terms, id="o1", product_id="p1", campaign_offer_id="O", audience_ids=["owners"],
                          source_ids=["s1"], period=self.period)
        self.card = dict(id="card", product_ids=["p1"], offer_ids=["o1"])
        self.issue = dict(id="01", channel_scope=["official"], modules=[self.card], audience_ids=["owners"],
                          send_at=self.period["end"])
        self.edm = dict(project_id="sample", brand="DEMO", market="JP", synthetic_example=True,
                        products=[dict(product, id="p1", source_ids=["s1"])], offers=[self.price],
                        sources=[dict(id="s1", status="approved", file="demo", approval_ref="synthetic")],
                        issues=[self.issue])

    def report(self):
        return bridge.compare(self.ledger, self.edm)

    def test_read_only_cross_timezone_inclusive_last_second(self):
        original = copy.deepcopy((self.ledger, self.edm))
        result = self.report()
        self.assertEqual(result["status"], "CONSISTENT")
        self.assertFalse(result["publish_authorized"] or result["production_ready"])
        self.assertEqual(original, (self.ledger, self.edm))
        self.issue["send_at"] = self.offer["start"]
        self.assertFalse(self.report()["findings"])

    def test_close_but_different(self):
        for row, field, value in [
            (self.edm, "market", "US"), (self.edm, "brand", ""), (self.edm, "project_id", "other"),
            (self.edm, "synthetic_example", False), (self.card, "product_ids", []),
            (self.price, "campaign_offer_id", "missing"), (self.issue, "audience_ids", ["*"]),
            (self.price, "audience_ids", []), (self.price, "channel", "amazon"),
            (self.price, "msrp", 10001), (self.price, "price", 8200.0), (self.offer, "price", 8201),
            (self.offer, "tax", "excluded"), (self.offer, "currency", "USD"), (self.module, "price", 8100),
            (self.module, "medium", "LINE"), (self.period, "end", self.offer["end"]),
            (self.period, "end", "2030-12-05T14:59:59.0Z"), (self.period, "start", "2030-12-03T01:00Z"),
            (self.issue, "send_at", None), (self.issue, "send_at", "2030-12-03T00:59:59Z"),
            (self.issue, "timing", "advance"), (self.period, "status", "tentative"),
            (self.edm["sources"][0], "approval_ref", ""), (self.ledger["sources"][0], "revision", ""),
            (self.edm["sources"][0], "market", "US"), (self.ledger["products"][0], "status", "draft"),
            (self.edm["products"][0], "sku", ""), (self.edm["products"][0], "variant", "black"),
            (self.edm["products"][0], "bundle", "double"),
        ]:
            with self.subTest(field=field, value=value):
                old = row.copy()
                row[field] = value
                self.assertEqual(self.report()["status"], "NEED_CONFIRMATION")
                row.clear()
                row.update(old)

    def test_comparison_basis_has_independent_amount_and_local_evidence(self):
        for row, sid in ((self.offer, "S"), (self.price, "s1")):
            row.update(msrp=12000, regular_price=10000, price=8000, discount_basis="regular_price",
                       discount_source_id=sid)
        self.module.update(price=8000, regular_price=10000)
        self.assertEqual(self.report()["status"], "CONSISTENT")
        for row, key, value in [
            (self.offer, "regular_price", 12000), (self.price, "regular_price", 0),
            (self.price, "discount_basis", "msrp"), (self.offer, "discount_basis", None),
            (self.offer, "discount_source_id", "missing"), (self.price, "discount_source_id", "S"),
            (self.module, "regular_price", 10000.0), (self.module, "regular_price", 12000),
        ]:
            with self.subTest(key=key, value=value):
                old = row[key]
                row[key] = value
                self.assertEqual(self.report()["status"], "NEED_CONFIRMATION")
                row[key] = old
        for key in ("regular_price", "discount_basis", "discount_source_id"):
            del self.offer[key]
        self.assertEqual(self.report()["status"], "NEED_CONFIRMATION")

    def test_expired_header_even_if_marked_advance(self):
        self.issue.update(send_at=self.offer["end"], timing="advance", offer_ids=["o1"], product_ids=["p1"])
        result = self.report()
        self.assertEqual(result["references"], 2)
        self.assertEqual(result["findings"][0]["path"], "01/header/o1")
        self.assertIn("发送时已过期", result["findings"][0]["issues"])

    def test_no_vacuous_pass_or_ambiguous_ids(self):
        self.card["offer_ids"] = []
        self.assertTrue(self.report()["findings"])
        self.ledger["offers"].append(self.offer)
        with self.assertRaises(ValueError):
            self.report()
