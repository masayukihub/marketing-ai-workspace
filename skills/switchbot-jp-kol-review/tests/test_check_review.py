from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_review import validate


def ledger(*states, decision="请修正", send=False):
    return {"previous": ["R7"], "items": [
        {"id": "R7", "decision": decision, "basis": "稿件内对照",
         "action": "修正图注", "to_author": send,
         "points": [{"where": str(i), "state": state, "evidence": "对应原句或缺件说明"}
                    for i, state in enumerate(states)]}]}


class TestHandoff(unittest.TestCase):
    def test_coverage(self):
        for states, expected in [(("已改",), "已解决"), (("未核",), "无法核验"),
                                 (("已改", "未核"), "部分解决"), (("已改", "仍见"), "部分解决"),
                                 (("仍见", "未核"), "待修改")]:
            self.assertEqual(validate(ledger(*states)), {"R7": expected})

    def test_new(self):
        data = ledger("仍见", send=True)
        del data["previous"]
        self.assertEqual(validate(data), {"R7": "请修正"})

    def test_unknown_closed_or_non_boolean(self):
        data = ledger("已改")
        data["previous"] = []
        with self.assertRaises(ValueError):
            validate(data)
        data = ledger("仍见")
        data["items"][0]["to_author"] = "false"
        with self.assertRaises(ValueError):
            validate(data)

    def test_protect(self):
        for data in (ledger("已改", send=True), ledger("未核", send=True),
                     ledger("已改", "未核", send=True), ledger("仍见", decision="品牌内部确认", send=True),
                     ledger("仍见", decision="保留作者表达", send=True)):
            with self.assertRaises(ValueError):
                validate(data)

    def test_missing(self):
        for field in ("basis", "points", "action"):
            data = ledger("仍见", send=True)
            del data["items"][0][field]
            with self.assertRaises(ValueError):
                validate(data)
        data = ledger("仍见")
        del data["items"][0]["points"][0]["evidence"]
        with self.assertRaises(ValueError):
            validate(data)

    def test_ids(self):
        data = ledger("已改")
        data["previous"].append("R8")
        with self.assertRaises(ValueError):
            validate(data)
        data["previous"].pop()
        data["items"] *= 2
        with self.assertRaises(ValueError):
            validate(data)
