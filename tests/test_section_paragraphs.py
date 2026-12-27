"""The checker and renderer must agree on the shape of article sections."""
import json
from pathlib import Path
import tempfile
import unittest

from test_pipeline import article, run


class SectionParagraphs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.report, self.article, self.page = (root / n for n in ("run.json", "article.json", "page.html"))
        self.report.write_text(json.dumps({"agent": "Demo", "synthetic": True, "steps": []}), encoding="utf-8")

    def write(self, **parts):
        self.article.write_text(json.dumps(article(steps={}, phases=[], **parts)), encoding="utf-8")

    def test_rejects_malformed_sections_without_touching_the_existing_page(self):
        for part in ("before", "after"):
            for value, location in [
                ({"paragraphs": []}, ""),
                ([None], "[0]"),
                ([{"paragraphs": "Counted 731 files."}], "[0].paragraphs"),
                ([{"paragraphs": {"text": "Counted 731 files."}}], "[0].paragraphs"),
                ([{"paragraphs": ["First", 731]}], "[0].paragraphs[1]"),
            ]:
                with self.subTest(part=part, value=value):
                    self.write(**{part: value})
                    self.page.write_bytes(b"previous replay")
                    for result in (run("check.py", self.report, self.article),
                                   run("build.py", self.report, self.article, "-o", self.page)):
                        self.assertNotEqual(result.returncode, 0, result.stdout)
                        self.assertIn(part + location + ":", result.stderr)
                        self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(self.page.read_bytes(), b"previous replay")

    def test_optional_and_populated_paragraph_lists_keep_their_semantics(self):
        self.write(before=[{"heading": "Appendix"}, {"paragraphs": []}],
                   after=[{"paragraphs": ["First paragraph.", "Second paragraph."]}])
        checked = run("check.py", self.report, self.article)
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        built = run("build.py", self.report, self.article, "-o", self.page)
        self.assertEqual(built.returncode, 0, built.stderr)
        self.assertIn("<p>First paragraph.</p>\n<p>Second paragraph.</p>", self.page.read_text(encoding="utf-8"))

        self.write(after=[{"paragraphs": ["Counted 731 files."]}])
        checked = run("check.py", self.report, self.article)
        self.assertEqual(checked.returncode, 1)
        self.assertIn("after[0].paragraphs[0]: '731' not found", checked.stdout)
