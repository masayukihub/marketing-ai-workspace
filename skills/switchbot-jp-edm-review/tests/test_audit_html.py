import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from audit_html import audit, main


def review(html, encoding="utf-8"):
    with patch.object(Path, "read_bytes", return_value=html.encode(encoding)):
        return audit(Path("sample.html"))


class AuditTests(unittest.TestCase):
    def test_modules_labels_and_preview(self):
        result = review("""<html><head><title>商品案内</title></head><body>
        <div style="display: none">予告<span>特典</span>&zwnj;</div>
        <section data-module-id="hero"><div data-module-id="price">
        <a href="https://www.switchbot.jp/a">予約<span hidden>別案</span><b>する</b></a></div>
        <a href="https://www.switchbot.jp/a">価格を見る</a></section>
        <a href="#terms">詳細</a></body></html>""")
        self.assertEqual(result["title"], "商品案内")
        self.assertEqual(result["preview_candidates"][0]["text"], "予告特典")
        self.assertEqual(result["links"][0]["text"], "予約する")
        self.assertEqual(result["links"][0]["line"], 4)
        self.assertEqual([a["module_id"] for a in result["links"]], ["price", "hero", None])
        self.assertEqual(result["clues"]["repeated_targets"], [["L1", "L2"]])
        self.assertFalse(result["risks"])

    def test_template_and_placeholder_are_different(self):
        result = review("""<a href="{{S30_PREORDER_URL}}">予約</a><a href="#">詳細</a>
        <a href="{{UNSUBSCRIBE_URL}}">配信停止</a><a href="">購入</a>
        <a href="javascript:void(0)">条件</a><a href="mailto:test@switchbot.jp">お問い合わせ</a>
        <a hidden href="https://switchbot.jp/">配信停止</a>""")
        self.assertEqual(result["risks"]["link_temporary"], ["L2", "L4", "L5"])
        self.assertEqual(result["risks"]["link_template"], ["L1", "L3"])
        self.assertEqual(result["links"][0]["variable"], "S30_PREORDER_URL")
        self.assertEqual(result["clues"]["unsubscribe"], ["L3"])
        self.assertEqual(result["clues"]["contact"], ["L6"])

    def test_images_and_channel_evidence(self):
        result = review("""<a href="https://item.rakuten.co.jp/shop/p">
        <img src="data:image/jpeg;base64,abcdef" alt="Amazonで購入"></a>
        <img src="https://cdn.site.jp/placeholder.png"><img alt="" src="cid:footer">
        <a href="https://tracking.site.jp/">楽天市場</a>
        <a href="https://www.amazon.co.jp/">Amazon公式ストア</a>""")
        self.assertEqual(result["counts"], {"images": 3, "links": 3, "base64_images": 1})
        self.assertEqual(result["clues"]["image_only_links"], ["L1"])
        self.assertEqual(result["clues"]["empty_alt"], ["I3"])
        self.assertEqual(result["risks"]["missing_alt"], ["I2"])
        self.assertEqual(result["risks"]["possible_placeholder_image"], ["I2"])
        self.assertEqual(result["risks"]["channel_mismatch"], [
            {"id": "L1", "label_channel": "Amazon", "domain_channel": "楽天"}])

    def test_no_private_url_details(self):
        secret = "secretValue"
        url = f"https://user:{secret}@site.jp/{secret}?token={secret}#{secret}"
        result = review(f'<a href="{url}">{url}</a><img src="{url}" alt="me@site.jp">')
        self.assertEqual(result["links"][0]["domain"], "site.jp")
        self.assertNotIn(secret, json.dumps(result))
        self.assertNotIn("me@site.jp", json.dumps(result))

    def test_japanese_encoding(self):
        result = review('<meta charset="Shift_JIS"><span class="preheader">送料無料</span>', "cp932")
        self.assertEqual(result["preview_candidates"][0]["text"], "送料無料")

    def test_encoded_paths_and_redirects_are_not_mismatches(self):
        result = review("""<a href="https://www.amazon.co.jp/%EF%BC%A1">Amazon</a>
        <a href="https://go.switchbot.jp/click?to={{destination}}">楽天</a>
        <a href="https://www.amazon.co.jp.site.jp/">楽天</a>""")
        self.assertFalse(result["risks"])
        self.assertEqual(result["links"][0]["domain"], "www.amazon.co.jp")

    def test_section_location(self):
        report = review('<section id="intro"><img src="x.png" alt=""><a href="#">予約</a></section>')
        self.assertEqual(report["images"][0]["module_id"], "intro")
        self.assertEqual(report["links"][0]["module_id"], "intro")

    def test_cli_keeps_order_and_continues_after_error(self):
        html = b'<a href="#">buy</a>'
        with patch.object(Path, "read_bytes", side_effect=[html, FileNotFoundError(), html]), \
                patch.object(sys, "argv", ["audit_html.py", "B.html", "missing.html", "A.html"]), \
                redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(), 1)
        report = json.loads(out.getvalue())
        self.assertTrue(report["untested"])
        self.assertEqual([f["file"] for f in report["files"]], ["B.html", "missing.html", "A.html"])
        self.assertEqual(report["files"][1]["error"], "FileNotFoundError")
        self.assertEqual(report["files"][2]["bytes"], len(html))
        self.assertEqual(report["files"][2]["links"][0]["id"], "L1")


if __name__ == "__main__":
    unittest.main()
