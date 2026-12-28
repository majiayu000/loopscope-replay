"""An imported replay article may omit notes, but may not index them by position."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_pipeline import article, run


class ArticleStepNotes(unittest.TestCase):
    def exercise(self, fields, diagnostic=None):
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            log, story, out = root / "run.json", root / "article.json", root / "out.html"
            phases = [{"title": "Start", "steps": [1, 1]}, {"title": "End", "steps": [2, 2]}]
            log.write_text(json.dumps({"synthetic": True, "agent": "Example", "steps": [
                {"step": 1, "calls": []}, {"step": 2, "calls": []}]}), encoding="utf-8")
            data = article(phases=phases)
            del data["steps"]
            data.update(fields)
            story.write_text(json.dumps(data), encoding="utf-8")
            out.write_text("previous replay", encoding="utf-8")
            results = [run("check.py", log, story), run("build.py", log, story, "-o", out)]
            for result in results:
                if diagnostic:
                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    self.assertIn(diagnostic, result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                else:
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            page = out.read_text(encoding="utf-8")
            if diagnostic:
                self.assertEqual(page, "previous replay")
            else:
                embedded = re.search(r'<script id="article-data" type="application/json">(.*?)</script>', page, re.S)
                self.assertIsNotNone(embedded)
                self.assertEqual(json.loads(embedded[1])["steps"], fields.get("steps", {}))

    def test_reject_invalid_annotation_shape_before_publication(self):
        for value, where in [
            ([{"title": "First action"}, {"title": "Second action"}], "article.steps: expected an object keyed by step number"),
            (None, "article.steps: expected an object keyed by step number"),
            ({"2": "Second action"}, "article.steps.2: expected a step note object"),
            ({"1": {"title": 0}}, "article.steps.1.title: expected text"),
            ({"2": {"body": ["Changed a row"]}}, "article.steps.2.body: expected text"),
        ]:
            with self.subTest(value=value):
                self.exercise({"steps": value}, where)

    def test_optional_keyed_annotations_round_trip(self):
        for fields in ({}, {"steps": {}}, {"steps": {"1": {"body": ""}, "2": {"title": "Second action"}}}):
            with self.subTest(fields=fields):
                self.exercise(fields)
