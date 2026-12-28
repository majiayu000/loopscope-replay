"""Reject unpaired surrogates before replacing an existing UTF-8 replay."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_pipeline import article, run


class ReplayJsonUnicode(unittest.TestCase):
    def exercise(self, where, token, expected, key=False):
        note = {"title": "Read"}
        report = {"agent": "Example", "synthetic": True, "steps": [{"step": 1, "calls": []}]}
        story = article(phases=[{"title": "Read", "steps": [1, 1]}], steps={"1": note})
        target = report if where == "run" else note
        target["extra"] = [{"TOKEN": None}] if key else ["TOKEN"]

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log, art, dest = root / "run.json", root / "article.json", root / "out.html"
            for path, data in ((log, report), (art, story)):
                path.write_text(json.dumps(data).replace('"TOKEN"', token), encoding="utf-8-sig")
            dest.write_text("previous replay", encoding="utf-8")
            for result in (run("check.py", log, art), run("build.py", log, art, "-o", dest)):
                if expected is None:
                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    self.assertIn(f"{where}.json: expected valid Unicode text", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                else:
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            page = dest.read_text(encoding="utf-8")
            if expected is None:
                self.assertEqual(page, "previous replay")
                return
            block = re.search(rf'<script id="{where}-data" type="application/json">(.*?)</script>', page, re.S)
            self.assertIsNotNone(block)
            embedded = json.loads(block[1])
            actual = embedded if where == "run" else embedded["steps"]["1"]
            self.assertEqual(actual["extra"], [{expected: None}] if key else [expected])

    def test_reject_unpaired_surrogates_without_replacing_previous_page(self):
        for where in ("run", "article"):
            for token in (r'"\ud800"', r'"\udfff"'):
                for key in (False, True):
                    with self.subTest(where=where, token=token, key=key):
                        self.exercise(where, token, None, key)

    def test_preserve_unicode_pairs_and_literal_backslashes(self):
        for where in ("run", "article"):
            for token, expected in ((r'"\ud83d\ude00"', "😀"),
                                    ('"核对 café 😀"', "核对 café 😀"),
                                    (r'"\\ud800"', r"\ud800")):
                for key in (False, True):
                    with self.subTest(where=where, token=token, key=key):
                        self.exercise(where, token, expected, key)
