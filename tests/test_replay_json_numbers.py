"""Imported numbers must survive the offline player's strict JSON decoder."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_pipeline import article, run


class ReplayJsonNumbers(unittest.TestCase):
    def exercise(self, where, token, valid):
        report = {"agent": "Example", "synthetic": True, "steps": [{"step": 1, "calls": []}]}
        note = {"title": "Read the row"}
        story = article(phases=[{"title": "Read", "steps": [1, 1]}], steps={"1": note})
        (report if where == "run" else note)["extra"] = {"sample": ["TOKEN"]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log, art, dest = root / "run.json", root / "article.json", root / "out.html"
            for path, data in ((log, report), (art, story)):
                path.write_text(json.dumps(data).replace('"TOKEN"', token), encoding="utf-8-sig")
            dest.write_text("previous replay", encoding="utf-8")
            for result in (run("check.py", log, art), run("build.py", log, art, "-o", dest)):
                self.assertEqual(result.returncode, 0 if valid else 1, result.stdout + result.stderr)
                if not valid:
                    self.assertIn(f"{where}.json: expected a finite JSON number", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
            page = dest.read_text(encoding="utf-8")
            if not valid:
                self.assertEqual(page, "previous replay")
                return
            block = re.search(rf'<script id="{where}-data" type="application/json">(.*?)</script>', page, re.S)
            self.assertIsNotNone(block)
            embedded = json.loads(block[1], parse_constant=self.fail)
            target = embedded if where == "run" else embedded["steps"]["1"]
            self.assertEqual(target["extra"]["sample"], [json.loads(token)])

    def test_reject_constants_and_overflow_before_replacing_replay(self):
        for where in ("run", "article"):
            for token in ("NaN", "Infinity", "-Infinity", "1e400", "-1e400"):
                with self.subTest(where=where, token=token):
                    self.exercise(where, token, False)

    def test_keep_finite_measurements_null_and_quoted_text(self):
        for where in ("run", "article"):
            for token in ("1.25e2", "1e308", "null", '"Infinity"', '"NaN"', "1" + "0" * 400):
                with self.subTest(where=where, token=token):
                    self.exercise(where, token, True)
