"""Nonbreaking grouping marks represent one quantity on both sides of evidence checks."""
import contextlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"
sys.path.insert(0, str(SCRIPTS))
import check


class UnicodeGroupedEvidence(unittest.TestCase):
    def check_claim(self, claim):
        run = {"steps": [{"step": 1}], "count": 21345, "record": "Seen 37\u202f815 rows", "price": 1234.5678}
        article = {"title": "Result", "headline": "Results", "summary": {"task": "Count rows", "result": claim},
                   "phases": [{"title": "Read", "steps": [1, 1]}]}
        output = io.StringIO()
        with patch.object(Path, "read_text", side_effect=[json.dumps(run), json.dumps(article)]), \
                patch.object(sys, "argv", ["check.py", "run.json", "article.json"]), contextlib.redirect_stdout(output):
            try:
                check.main()
            except SystemExit as error:
                return error.code, output.getvalue()
        return 0, output.getvalue()

    def test_grouped_claims_and_logged_evidence(self):
        for sep in ("\u00a0", "\u202f"):
            with self.subTest(sep=sep):
                status, output = self.check_claim(f"12{sep}003 rows")
                self.assertEqual(status, 1, output)
                self.assertIn("not found in run.json", output)
                self.assertEqual(self.check_claim(f"21{sep}345 rows")[0], 0)
                status, output = self.check_claim(f"$1{sep}234.5678")
                self.assertEqual(status, 1, output)
                self.assertIn("too precise", output)
        self.assertEqual(self.check_claim("37,815 rows")[0], 0)
        self.assertEqual(self.check_claim("12 and 3 rows")[0], 0)
        self.assertEqual(self.check_claim("`12\u202f003 rows`")[0], 0)
