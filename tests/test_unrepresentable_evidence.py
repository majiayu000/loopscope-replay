"""A JSON integer outside the finite measurement range must not abort validation."""
import json
from pathlib import Path
import tempfile
import unittest

from test_pipeline import run


class UnrepresentableEvidence(unittest.TestCase):
    def check(self, claim, number, external=False):
        with tempfile.TemporaryDirectory() as tmp:
            report, article = (Path(tmp) / name for name in ("run.json", "article.json"))
            data = {"steps": [], "count": 731}
            story = {
                "title": "Synthetic review", "headline": "Reviewed the sample.",
                "summary": {"task": "Count rows.", "result": "Review complete."},
                "phases": [], "footer": claim,
            }
            if external:
                story["external"] = [{"value": number, "source": "Offline report"}]
            else:
                data["measurement"] = {"nested": [number]}
            report.write_text(json.dumps(data), encoding="utf-8")
            article.write_text(json.dumps(story), encoding="utf-8")
            return run("check.py", report, article)

    def test_out_of_range_integer_does_not_hide_valid_finite_evidence(self):
        for number in (10 ** 400, -(10 ** 400)):
            for external in (False, True):
                with self.subTest(number_sign=number > 0, external=external):
                    result = self.check("Measured 731 rows.", number, external)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertNotIn("Traceback", result.stderr)

    def test_unrepresentable_integer_cannot_support_an_unrelated_claim(self):
        for external in (False, True):
            result = self.check("Measured 934 rows.", 10 ** 400, external)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("footer: '934' not found", result.stdout)
            self.assertNotIn("Traceback", result.stderr)
