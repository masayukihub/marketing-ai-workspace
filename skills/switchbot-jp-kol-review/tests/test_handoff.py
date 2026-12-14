from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from handoff import main, prepare


def spot(where, state="仍见", **fields):
    return dict(where=where, state=state, evidence="仅供内部查看的稿件摘录", **fields)


def sample():
    prior = {"case_id": "P01_D3", "version": "r1", "items": [
        {"id": "K03", "decision": "请修正", "basis": "规格单", "points": [spot("首图"), spot("L6")]},
        {"id": "K04", "decision": "保留作者表达", "points": [spot("实测")]},
        {"id": "K05", "decision": "品牌内部确认", "points": [spot("价格")]},
    ]}
    current = {"case_id": "P01_D3", "version": "r2", "previous_version": "r1", "items": [
        {"id": "K03", "decision": "请修正", "basis": "规格单", "to_author": True,
         "action": "只改图", "faq_topic": "bundle",
         "points": [spot("首图", ja="冒頭の画像に「別売」と添えていただけると助かります。"),
                    spot("L8", "已改", **{"from": "L6"})]},
        {"id": "K04", "decision": "保留作者表达", "points": [spot("实测")]},
        {"id": "K05", "decision": "品牌内部确认", "points": [spot("价格", "未核")]},
        {"id": "K06", "decision": "建议补充", "points": [spot("图注", ja="写真に型番も添えていただけるとうれしいです。")],
         "action": "补型号", "to_author": True, "faq_topic": "bundle"}
    ]}
    return current, prior


class HandoffTests(unittest.TestCase):
    def test_dedup_coverage_and_redaction(self):
        report = prepare(*sample())
        self.assertEqual(report["campaign"]["author_issues"], 2)
        self.assertEqual(report["campaign"]["missing_locations"], 1)
        self.assertEqual(len(report["campaign"]["faq_candidates"]), 1)
        self.assertEqual(report["internal"]["items"][0]["status"], "部分解决")
        self.assertIn("別売", report["author"])
        self.assertIn("もし可能", report["author"])
        for label in ("内部", "实测", "价格", "K03", "L8", "图注", "规格单"):
            self.assertNotIn(label, report["author"])
        self.assertNotIn("摘录", repr(report["campaign"]))
        self.assertNotIn("別売", repr(report["campaign"]))

    def test_missing_id_point_or_old_version(self):
        for fn in (lambda cur: cur["items"].pop(1),
                   lambda cur: cur.update(previous=["K03"]),
                   lambda cur: cur.update(case_id="Another"),
                   lambda cur: cur.update(previous_version="r0"),
                   lambda cur: cur.update(version="r1"),
                   lambda cur: cur["items"][0]["points"].pop(),
                   lambda cur: cur["items"][0]["points"][1].pop("from"),
                   lambda cur: cur["items"][3].update(id="K01"),
                   lambda cur: cur["items"][3].update(id="K3")):
            cur, old = sample()
            fn(cur)
            with self.assertRaises(ValueError):
                prepare(cur, old)

    def test_author_fields_fail_closed(self):
        for fn in (lambda cur: cur["items"][0]["points"][1].update(ja="古い依頼です。"),
                   lambda cur: cur["items"][2].update(to_author=True, action="待核"),
                   lambda cur: cur["items"][1].update(to_author=True, action="删实测"),
                   lambda cur: cur["items"][3]["points"][0].pop("ja"),
                   lambda cur: cur["items"][0].update(faq_topic="踏み込んだ個人情報")):
            cur, old = sample()
            fn(cur)
            with self.assertRaises(ValueError):
                prepare(cur, old)

    def test_no_private_payload(self):
        for s in ["確認してね https://example.test", "連絡先は example＠example.jp", "０９０－１２３４－５６７８です",
                  "社内用です", "変更を\nお願いします", "変更を\u200bお願いします", "参考に token=abcd"]:
            cur, old = sample()
            cur["items"][0]["points"][0]["ja"] = s
            with self.assertRaises(ValueError):
                prepare(cur, old)

    def test_greetings_follow_medium_and_stage(self):
        cur, old = sample()
        old.update(medium="video", stage="published")
        msg = prepare(cur, old)["author"]
        self.assertTrue(msg.startswith("動画の公開"))
        self.assertNotIn("記事", msg)
        self.assertNotIn("以下の点", msg)
        cur.update(medium="script", stage="draft")
        self.assertTrue(prepare(cur, old)["author"].startswith("台本を"))
        cur.update(medium="post", stage="published")
        self.assertTrue(prepare(cur, old)["author"].startswith("ご投稿"))
        cur.update(medium="untrusted text")
        with self.assertRaises(ValueError):
            prepare(cur, old)

    def test_actor_change_requires_evidence(self):
        cur, old = sample()
        cur["items"][1].update(to_author=True, action="纠正标题", decision="请修正", basis="稿内对照",
                               points=[spot("实测", ja="実測環境の記載だけお願いします。")])
        with self.assertRaises(ValueError):
            prepare(cur, old)
        cur["items"][1]["change_basis"] = "新增绝对断言，保留原实测"
        self.assertIn("実測環境", prepare(cur, old)["author"])

    def test_partial_regression_requires_new_evidence(self):
        cur, old = sample()
        old.update(previous=["K03", "K04", "K05"])
        old["items"][0]["points"][0]["state"] = "已改"
        with self.assertRaises(ValueError):
            prepare(cur, old)
        cur["items"][0]["change_basis"] = "首图更新后删掉了另售说明"
        self.assertEqual(prepare(cur, old)["campaign"]["pending_internal"], 1)

    def test_closed_or_missing_not_requeued(self):
        cur, old = sample()
        cur["items"].pop()
        cur["items"][0].update(to_author=False, points=[spot("首图", "已改"), spot("L6", "未核")])
        self.assertEqual(prepare(cur, old)["author"], "")
        cur["items"][0]["points"][1].update(state="已改")
        self.assertEqual(prepare(cur, old)["internal"]["items"][0]["status"], "已解决")
        with self.assertRaises(ValueError):
            prepare(cur)

    def test_initial_and_recheck_then_third_round(self):
        cur, old = sample()
        self.assertEqual(prepare(old)["author"], "")
        with patch("sys.argv", ["handoff", "b", "--prior", "a", "--view", "author"]), \
                patch.object(Path, "read_text", side_effect=[json.dumps(cur), json.dumps(old)]), \
                redirect_stdout(StringIO()) as captured:
            main()
        self.assertIn("冒頭の画像", captured.getvalue())
        rev3 = json.loads(json.dumps(cur))
        rev3.update(version="r3", previous_version="r2", stage="published")
        rev3["items"][0]["points"][1].pop("from")
        result = prepare(rev3, cur)
        self.assertIn("掲載", result["author"])
        self.assertEqual(result["campaign"]["status_counts"]["仍可选"], 1)

if __name__ == "__main__":
    unittest.main()
