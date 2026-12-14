import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sku_audit import audit


def row(handle, sku="X", price="10", **kwargs):
    return dict(brand="Example", currency="USD", status="ACTIVE", handle=handle, title="Product",
                variant="Blue", sku=sku, price=price) | kwargs


class SkuTests(unittest.TestCase):
    def scan(self, *rows):
        return audit(rows, "Example", "USD")

    def test_pair_grouping(self):
        result = self.scan(row("a"), row("b", price="11"), row("b", "Y"), row("a", "Y", "22"))
        self.assertEqual(result["coverage"]["different_price_same_title"], 2)
        self.assertEqual(result["coverage"]["review_pairs"], 1)
        self.assertEqual(result["review_pairs"][0]["skus"], ["X", "Y"])

    def test_three_handles(self):
        out = self.scan(row("a"), row("b", price="10.00"), row("c", price="12", title="Other"))
        self.assertEqual(out["coverage"]["different_price_different_titles"], 1)
        self.assertEqual(out["coverage"]["review_pairs"], 2)
        self.assertEqual(out["coverage"]["affected_products"], 3)

    def test_exact_sku(self):
        out = self.scan(row("a"), row("b", sku="x"), row("c", sku=" X "), row("d", price="10.00"))
        self.assertEqual(out["coverage"]["shared_skus"], 1)
        self.assertFalse(out["conflicts"])

    def test_identity_scope(self):
        out = self.scan(row("a"), row("a", price="12"), row("b", status="draft"))
        self.assertFalse(out["shared"])
        for attribute in ({"brand": "Two"}, {"currency": "JPY"}, {"status": ""}):
            with self.assertRaises(ValueError):
                self.scan(row("a"), row("b", **attribute))

    def test_invalid(self):
        out = self.scan(row("a", price="NaN"), row("b", sku=" "))
        self.assertEqual(len(out["excluded"]), 2)
        with self.assertRaises(ValueError):
            self.scan(row("a"), row("a", title="Other"))


if __name__ == "__main__":
    unittest.main()
