from pathlib import Path
import sys
import os
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dynamic_check as dc

CASES = {"red": {"id":"1", "alt":"red"}, "blue":{"id":"2", "alt":"blue"}}
HTML = """<nav><a data-qa-nav href="#item">Item</a></nav>
<section id="item"><select data-qa-option><option>red</option><option>blue</option></select>
<input type="hidden" data-qa-variant><img data-qa-image></section>
<script>
const picker=document.querySelector('select');
picker.onchange=()=>{
  const img=document.querySelector('img');
  document.querySelector('input').value=String(picker.selectedIndex+1);
  img.alt=picker.value;
  img.src='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="60" height="60"><rect width="60" height="60" fill="'+picker.value+'"/></svg>');
};
picker.onchange();
</script>"""


class DynamicTests(unittest.TestCase):
    def test_guard(self):
        self.assertIn("connect-src 'none'", dc.prepare(HTML, CASES))
        for tag in ("<form>", "<iframe>", "<link>", '<meta http-equiv="refresh">'):
            with self.assertRaises(ValueError):
                dc.prepare(tag + HTML, CASES)
        with self.assertRaises(ValueError):
            dc.prepare(HTML, {"red": CASES["red"]})

    def test_real_render(self):
        out = dc.run(HTML, CASES)
        if out["status"] == "blocked":
            if os.environ.get("PREVIEW_BROWSER")=="1":
                self.fail(out["reason"])
            self.skipTest(out["reason"])
        self.assertEqual(out["status"], "passed", out)
        self.assertEqual([r["width"] for r in out["widths"]], [1440, 390])
        broken = dc.run(HTML.replace("#item", "#wrong"), CASES)
        self.assertEqual(broken["status"], "failed")


if __name__ == "__main__":
    unittest.main()
