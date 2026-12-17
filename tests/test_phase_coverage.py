"""Replay stages must cover every recorded step, even unannotated ones."""
import json
from pathlib import Path
import tempfile
import unittest

from test_pipeline import article, extract, run


class PhaseCoverage(unittest.TestCase):
    def check(self, first, second):
        with tempfile.TemporaryDirectory() as tmp:
            proc, _, log = extract("codex.jsonl", tmp)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            story = article(steps={}, phases=[{"title": "Inspect", "steps": first},
                                               {"title": "Report", "steps": second}])
            path = Path(tmp) / "article.json"
            path.write_text(json.dumps(story), encoding="utf-8")
            return run("check.py", log, path)

    def test_omitted_steps_are_diagnosed(self):
        for first, second, missing in [([2, 2], [3, 4], "1"), ([1, 1], [4, 4], "2, 3"),
                                       ([1, 2], [3, 3], "4")]:
            with self.subTest(first=first, second=second):
                proc = self.check(first, second)
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn("phases: uncovered steps: " + missing, proc.stdout)

    def test_notes_remain_optional_when_stages_cover_all_steps(self):
        proc = self.check([1, 1], [2, 4])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("steps without an annotation", proc.stdout)
