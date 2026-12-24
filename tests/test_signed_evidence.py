"""Keep the direction of measured and reported deltas in evidence checks."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import FIX, article, extract, run


class SignedEvidence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        source = Path(tmp.name) / "synthetic.jsonl"
        rows = [json.loads(line) for line in (FIX / "codex.jsonl").read_text().splitlines()]
        for row in rows:
            if row["type"] == "token_usage_record":
                usage = row["payload"]["usage"]
                if usage["input_tokens"] == 22000:
                    usage["input_tokens"] = 7655
            if row["type"] == "response_item" and row["payload"].get("role") == "assistant":
                row["payload"]["content"][0]["text"] = "Measured change: -97531."
        source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
        result, data, self.run_path = extract(source, tmp.name)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([s["input_delta"] for s in data["steps"]], [None, 1000, -13345, 15345])

    def check(self, body, **extra):
        path = self.run_path.with_name("article.json")
        path.write_text(json.dumps(article(steps={"1": {"title": "Measured change", "body": body}}, **extra)),
                        encoding="utf-8")
        return run("check.py", self.run_path, path)

    def test_signed_deltas_must_match_numeric_evidence(self):
        for claim in ("Change: -13,345", "Change: −13,345", "变化：-13345", "Change: +1,000"):
            with self.subTest(claim=claim):
                result = self.check(claim)
                self.assertEqual(result.returncode, 0, result.stdout)
        for claim in ("Change: 13,345", "Change: -1,000", "变化：−1000"):
            with self.subTest(claim=claim):
                result = self.check(claim)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("not found in run.json", result.stdout)

    def test_logged_text_and_external_facts_preserve_direction(self):
        for claim, expected in (("Logged change: -97531", 0), ("Logged change: 97531", 1),
                                ("External change: -41.24", 0), ("External change: 41.24", 1)):
            with self.subTest(claim=claim):
                result = self.check(claim, external=[{"value": -41.237, "source": "Synthetic measurement"}])
                self.assertEqual(result.returncode, expected, result.stdout)

    def test_fractional_evidence_keeps_sign_in_percentage_conversion(self):
        for claim, expected in (("Measured ratio: -76.5%", 0), ("Measured ratio: 76.5%", 1)):
            with self.subTest(claim=claim):
                result = self.check(claim, external=[{"value": -0.765, "source": "Synthetic measurement"}])
                self.assertEqual(result.returncode, expected, result.stdout)

    def test_legacy_exemptions_remain(self):
        for claim in ("Small count: -3", "See `-97532`", "Recorded 20,000 and 1,000", "Review Python312"):
            with self.subTest(claim=claim):
                result = self.check(claim)
                self.assertEqual(result.returncode, 0, result.stdout)
