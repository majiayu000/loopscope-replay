"""Leading-dot decimals are measurements in claims and in textual evidence."""
import json
from pathlib import Path
import tempfile
import unittest

from test_pipeline import article, run


class LeadingDecimalEvidence(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.report = Path(temp.name) / "run.json"
        self.story = Path(temp.name) / "article.json"
        self.report.write_text(json.dumps({
            "steps": [{"step": n} for n in range(1, 5)],
            "log": "Measured change: −.375", "cost": 0.1234,
        }), encoding="utf-8")

    def check(self, claim, **fields):
        self.story.write_text(json.dumps(article(steps={}, footer=claim, **fields)), encoding="utf-8")
        return run("check.py", self.report, self.story)

    def test_unrecorded_fractions_are_reported_in_full(self):
        for claim, token in (("Cost: $.87", "$.87"), ("变化为−.73秒", "−.73"),
                             ("Ratio: +.52", "+.52"), ("Change: .375", ".375")):
            with self.subTest(claim=claim):
                result = self.check(claim)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(f"footer: {token!r} not found in run.json", result.stdout)

    def test_matching_uses_the_value_and_displayed_precision(self):
        for claim in ("Change: -0.375", "Change: −.375", "Cost: $.12",
                      "See `$.8765`, Python3.77, release.88 and v1.2.3."):
            with self.subTest(claim=claim):
                result = self.check(claim)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = self.check("Cost: $.120")
        self.assertEqual(result.returncode, 1)
        self.assertIn("'$.120' not found", result.stdout)
        result = self.check("Ratio: 0.861", external=[{"value": "Measured .861", "source": "Fixture"}])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_precision_warning_also_covers_leading_dot_money(self):
        result = self.check("Cost: $.1234")
        self.assertEqual(result.returncode, 1)
        self.assertIn("'$.1234' is too precise", result.stdout)
        self.assertNotIn("not found", result.stdout)

    def test_grouped_prices_follow_the_same_precision_rule(self):
        facts = [{"value": 1234.5678, "source": "Synthetic invoice"}]
        for price in ("$1234.5678", "$1,234.5678"):
            with self.subTest(price=price):
                result = self.check(f"Cost: {price}", external=facts)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(f"{price!r} is too precise", result.stdout)
                self.assertNotIn("not found", result.stdout)
        for claim in ("Cost: $1,234.568", "Example: `$1,234.5678`"):
            with self.subTest(claim=claim):
                result = self.check(claim, external=facts)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
