"""Validate metadata tags through the documented offline check and build CLIs."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import article, run


class ArticleTags(unittest.TestCase):
    def cli(self, **fields):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            run_path = tmp / "run.json"
            run_path.write_text(json.dumps({
                "synthetic": True, "agent": "Synthetic", "steps": [],
            }), encoding="utf-8")
            art_path = tmp / "article.json"
            art_path.write_text(json.dumps(article(phases=[], steps={}, **fields)), encoding="utf-8")
            out = tmp / "replay.html"
            checked = run("check.py", run_path, art_path)
            built = run("build.py", run_path, art_path, "-o", out)
            return checked, built, out.read_text(encoding="utf-8") if out.exists() else None

    def test_optional_tags_and_valid_lists(self):
        for fields in ({}, {"tags": []}, {"tags": ["offline", "中文"]}):
            with self.subTest(fields=fields):
                checked, built, page = self.cli(**fields)
                self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
                self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
                if fields.get("tags"):
                    self.assertIn('<meta name="tags" content="offline, 中文">', page)
                else:
                    self.assertNotIn('<meta name="tags"', page)

    def test_invalid_tags_are_rejected_by_both_commands(self):
        for tags, message in [
            ("ops", "tags: expected a list of tags"),
            ({"ops": True}, "tags: expected a list of tags"),
            (["ops", 7], "tags[1]: expected text"),
            (None, "tags: expected a list of tags"),
        ]:
            with self.subTest(tags=tags):
                checked, built, page = self.cli(tags=tags)
                for result in (checked, built):
                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    self.assertIn(message, result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                self.assertIsNone(page)
