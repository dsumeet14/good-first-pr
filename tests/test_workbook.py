"""Issue text is untrusted: whatever a title says, it must land in the workbook as plain text."""
import glob
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = glob.glob(os.path.join(ROOT, "skills", "*", "scripts", "build_workbook.py"))[0]

try:
    import openpyxl
except ImportError:
    openpyxl = None


@unittest.skipUnless(openpyxl, "needs openpyxl")
class UntrustedText(unittest.TestCase):
    def build(self, *flags):
        issue = {"key": "acme/app#1", "repo": "acme/app", "number": 1, "title": "=1+1 @bob", "url": "https://github.com/acme/app/issues/1",
                 "score": 70, "fit_pct": 70, "landability_pct": 70, "effort": "S", "resume_value": "Low", "labels": [], "why": "=2+2 from @bob"}
        skip = {"key": "acme/app#2", "repo": "acme/app", "title": "=HYPERLINK(1) @bob", "url": "javascript:alert(1)", "reason": "Claimed by @bob", "stage": "vetted"}
        with tempfile.TemporaryDirectory() as run:
            for name, doc in (("vetted.json", {"ranked": [issue], "skipped": [skip], "meta": {}}), ("repos.json", {"repos": {}}), ("profile.json", {})):
                with open(os.path.join(run, name), "w", encoding="utf-8") as f:
                    json.dump(doc, f)
            out = os.path.join(run, "out.xlsx")
            subprocess.run([sys.executable, SCRIPT, "--run", run, "--out", out, *flags], check=True, capture_output=True)
            wb = openpyxl.load_workbook(out)
            cells = [c for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None]
            wb.close()
            return cells

    def test_no_formulas_and_no_unsafe_links(self):
        for flags in ((), ("--mask-people",)):
            cells = self.build(*flags)
            self.assertTrue(any(str(c.value).startswith("=1+1") for c in cells))
            self.assertFalse([c.coordinate for c in cells if c.data_type == "f"], flags)
            self.assertFalse([c.coordinate for c in cells if c.hyperlink and not c.hyperlink.target.startswith("https://")], flags)

    def test_mask_people(self):
        self.assertFalse([c.value for c in self.build("--mask-people") if "@bob" in str(c.value)])


if __name__ == "__main__":
    unittest.main()
