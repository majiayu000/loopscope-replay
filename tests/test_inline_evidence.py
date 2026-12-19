"""Use the same inline-code boundaries for rendering and numeric evidence."""
import json
import tempfile
import unittest

from test_pipeline import FIX, article, extract, run


class InlineEvidence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        status, _, self.run_path = extract(FIX / "codex.jsonl", tmp.name)
        self.assertEqual(status.returncode, 0, status.stderr)

    def check(self, body):
        path = self.run_path.with_name("article.json")
        data = article(lang="en", steps={"1": {"title": "Read evidence", "body": body}})
        path.write_text(json.dumps(data), encoding="utf-8")
        return run("check.py", self.run_path, path)

    def test_code_with_a_literal_backtick_exempts_its_number(self):
        result = self.check("Read " + "``literal 987 steps ` later``" + ".")
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_unmatched_runs_do_not_hide_a_prose_count(self):
        result = self.check("Text ``` showed 987 steps `` today.")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("showed 987 steps", result.stdout)

    def test_simple_code_keeps_its_exemption_but_not_the_following_prose(self):
        result = self.check("Read `987 steps`; found 976 rows.")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertNotIn("'987' not found", result.stdout)
        self.assertIn("'976' not found", result.stdout)
        self.assertIn("found 976 rows", result.stdout)

    def test_money_precision_ignores_code_but_still_checks_prose(self):
        literal_only = self.check("The fixture stores `$123.4567` verbatim.")
        self.assertEqual(literal_only.returncode, 0, literal_only.stdout)

        with_prose = self.check("The fixture stores `$123.4567`; the run cost $456.7891.")
        self.assertEqual(with_prose.returncode, 1, with_prose.stdout)
        self.assertNotIn("$123.4567' is too precise", with_prose.stdout)
        self.assertIn("$456.7891' is too precise", with_prose.stdout)
        self.assertIn("$456.7891' not found", with_prose.stdout)
