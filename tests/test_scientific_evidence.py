"""Scientific notation must use its exponent in both prose and recorded evidence."""
import json
from pathlib import Path
import tempfile
import unittest

from test_pipeline import run


class ScientificEvidence(unittest.TestCase):
    def check(self, claim, **measurements):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report, article = root / "run.json", root / "article.json"
            report.write_text(json.dumps({"steps": [], **measurements}), encoding="utf-8")
            article.write_text(json.dumps({
                "title": "Synthetic review", "headline": "Reviewed the sample.",
                "summary": {"task": "Count rows.", "result": "Review complete."},
                "phases": [], "footer": claim,
            }), encoding="utf-8")
            return run("check.py", report, article)

    def test_exponent_cannot_be_dropped_from_an_unsupported_claim(self):
        for token in ("2e6", "−2E+6", ".2e7", "2.0e-8"):
            with self.subTest(token=token):
                result = self.check(f"Measured {token} rows.", measured=2)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(f"footer: {token!r} not found", result.stdout)

    def test_exponent_adjusts_displayed_rounding_precision(self):
        for token, expected in [("4.73e2", 0), ("4.7300e2", 1), ("-4.73e2", 1)]:
            with self.subTest(token=token):
                result = self.check(f"Measured {token} units.", measured=473.19)
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)

    def test_scientific_log_text_supports_its_full_value(self):
        for claim, expected in [
            ("Measured 93,700 rows.", 0), ("Measured 93.7 rows.", 1),
            ("Change: -.00731.", 0), ("Change: +.00731.", 1),
        ]:
            with self.subTest(claim=claim):
                result = self.check(claim, log="93.7E+3 rows; change: −7.31e−3.")
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)

    def test_tiny_measurement_cannot_be_supported_by_zero(self):
        for token in ("1e-12", "1e-323", "5e-324", "1e-9999", "1e9999"):
            with self.subTest(token=token):
                result = self.check(f"Change: {token}.", measured=0)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(f"footer: {token!r} not found", result.stdout)
        result = self.check("Change: 1e-12.", measured=1e-12)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_code_and_identifier_exemptions_still_apply(self):
        result = self.check("See `2e6`, Model2E6 and v1.2.3.")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_equivalent_notations_require_the_same_evidence(self):
        for fixed, scientific, measured, expected in (
            ("0.000000001", "1e-9", 0, 1),
            ("+0.0000000004", "+4e-10", -4e-10, 1),
            ("-0.0000000004", "-4e-10", 4e-10, 1),
            ("0.000000001", "1e-9", 1e-9, 0),
            ("0.000000001", "1e-9", 7e-10, 0),
            ("0.000000001", "1e-9", 4e-10, 1),
            # A decimal midpoint can lie slightly outside the binary half-unit.
            ("902.345679", "9.02345679e2", 902.3456785, 0),
            ("902.345679", "9.02345679e2", 902.3456784, 1),
        ):
            for token in (fixed, scientific):
                with self.subTest(token=token, measured=measured):
                    result = self.check(f"Change: {token}.", measured=measured)
                    self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                    if expected:
                        self.assertIn(f"footer: {token!r} not found", result.stdout)

    def test_underflowing_fixed_and_scientific_text_cannot_act_as_zero(self):
        for token in ("0." + "0" * 399 + "1", "1e-400"):
            with self.subTest(token=token):
                result = self.check(f"Change: {token}.", measured=0)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(f"footer: {token!r} not found", result.stdout)
            with self.subTest(log=token):
                result = self.check("Change: 0.0.", log=f"Measured {token}.")
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("footer: '0.0' not found", result.stdout)
