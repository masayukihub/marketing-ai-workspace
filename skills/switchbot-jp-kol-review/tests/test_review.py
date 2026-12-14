from io import BytesIO
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import review


class ReviewTests(unittest.TestCase):
    def test_blank_lines(self):
        with patch.object(Path, "read_text", return_value="見出し\n  \n本文\n"):
            for ext in (".md", ".txt"):
                self.assertEqual(review.read(Path("a" + ext)), [("L1", "見出し"), ("L3", "本文")])

    def test_docx(self):
        package = BytesIO()
        with ZipFile(package, "w") as z:
            z.writestr("word/document.xml", """<w:document xmlns:w="urn:test"><w:body>
                <w:p/><w:p><w:r><w:t>前</w:t></w:r>
                  <w:del><w:r><w:t>削除</w:t></w:r></w:del>
                  <w:ins><w:r><w:t>後</w:t></w:r></w:ins>
                  <w:drawing><w:txbxContent><w:p><w:r><w:t>他</w:t></w:r></w:p>
                  </w:txbxContent></w:drawing></w:p>
                <w:tbl><w:tr><w:tc><w:p><w:r><w:t>表</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
                </w:body></w:document>""")
        self.assertEqual(list(review.paragraphs(package)), [("P2", "前後"), ("P3", "表")])

    def test_subtitles(self):
        time = "01:02:03,456 --> 01:02:04,012"
        self.assertEqual(list(review.subtitles(f"8\n{time}\n一\n二", False)), [(time, "一⏎二")])
        time = "01:02.300 --> 00:01:04.000"
        vtt = f"WEBVTT\n\nNOTE 注記\n\n名前\n{time} line:90% align:start\n一"
        self.assertEqual(list(review.subtitles(vtt, True)), [(time, "一")])

    def test_bad_timecodes(self):
        for bad in ("00:60.100", "01:00.12", "61:03.000", "不明", "00:01.000", "00:02.300"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                list(review.subtitles(f"{bad} --> 00:01.000\n本文", True))
        with self.assertRaises(ValueError):
            list(review.subtitles("1\n00:00:02,000 --> 00:00:03,000\n文\n\n2\n不明\n本文", False))

    def test_diff(self):
        old = [("L1", "旧文"), ("L2", "A"), ("L3", "B"), ("L4", "C"), ("L5", "末尾")]
        new = [("L1", "新文"), ("L2", "C"), ("L3", "A"), ("L4", "B"), ("L5", "B")]
        lines = list(review.changes(old, new))
        self.assertIn("移动\tL4 → L2\tC", lines)
        self.assertIn("改写候选\tL1 → L1\t旧文 → 新文", lines)
        self.assertEqual(list(review.changes(old, old[1:])), ["删除\tL1\t旧文"])
        self.assertEqual(list(review.changes(old[1:], old)), ["新增\tL1\t旧文"])
        self.assertEqual(list(review.changes(old, old)), [])

    def test_retiming(self):
        old = [("00:01.000 --> 00:02.000", "同文")]
        new = [("00:03.000 --> 00:04.000", "同文")]
        self.assertEqual(list(review.changes(old, new)), [f"重定时\t{old[0][0]} → {new[0][0]}\t同文"])


if __name__ == "__main__":
    unittest.main()
