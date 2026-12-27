"""Filtered Playwright discovery must not verify edits in a replay."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_pipeline import run
from test_recap import build


class PlaywrightListEvidence(unittest.TestCase):
    def test_identifies_the_list_switch_among_filters_and_options(self):
        for args in ("--list demo.spec.ts", "demo.spec.ts --list --project=desktop",
                     "--project desktop mobile --list", "--grep 'row tests' --quiet --list",
                     "--grep --list --list", "--reporter=list --list", "--list # discover"):
            with self.subTest(args=args):
                self.assertFalse(build.runs_tests("playwright test " + args))
        for args in ("demo.spec.ts", "-- --list", "--grep --list", "--grep=--list",
                     "--reporter list", "--test-list smoke.txt", "--project demo # --list"):
            with self.subTest(args=args):
                self.assertTrue(build.runs_tests("playwright test " + args))

    def test_filtered_listing_is_visible_but_cannot_verify_an_edit(self):
        listing = {"cmd": "playwright test demo.spec.ts --list --project=desktop", "exit_code": 0}

        def step(n, commands=None, edits=None):
            return {"step": n, "calls": [{"commands": commands or [], "edits": edits or []}]}

        with tempfile.TemporaryDirectory() as tmp:
            data, story, page = (Path(tmp) / name for name in ("run.json", "article.json", "page.html"))
            for code, actual, expected, state in ((0, False, [], "unverified"), (1, False, [], "unverified"),
                                                  (0, True, [[3, 0]], "test")):
                with self.subTest(code=code, actual=actual):
                    rows = [step(1, edits=[{"path": "demo.ts"}]), step(2, commands=[{**listing, "exit_code": code}])]
                    if actual:
                        rows.append(step(3, commands=[{"cmd": "playwright test --grep --list", "exit_code": 0}]))
                    data.write_text(json.dumps({"agent": "Synthetic", "steps": rows}), encoding="utf-8")
                    story.write_text(json.dumps({"title": "Review", "lang": "en", "phases": [
                        {"title": "Check", "steps": [1, len(rows)]}]}), encoding="utf-8")
                    result = run("build.py", data, story, "-o", page)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    html = page.read_text(encoding="utf-8")
                    self.assertIn(listing["cmd"], html)
                    self.assertEqual(json.loads(re.search(r"const tests = (.*);", html)[1]), expected)
                    self.assertEqual(json.loads(re.search(r"const recap = (.*);", html)[1])["state"], state)
                    self.assertEqual("1 test run" in html, actual)
