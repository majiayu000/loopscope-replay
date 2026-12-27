"""Vitest discovery is not evidence that edited code was tested."""
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

from test_pipeline import SCRIPTS, run

sys.path.insert(0, str(SCRIPTS))
from build import runs_tests


class VitestListEvidence(unittest.TestCase):
    def test_distinguish_list_subcommand_from_test_filters(self):
        for command in (
            "vitest list", "vitest list demo.spec.ts --json",
            "vitest list --filesOnly", "cd app && CI=1 ./node_modules/.bin/vitest 'list' # discover",
        ):
            with self.subTest(command=command):
                self.assertFalse(runs_tests(command))
        for command in (
            "vitest", "vitest run", "vitest run list", "vitest list.spec.ts",
            "vitest --config list", "vitest run -t 'list all' # list",
        ):
            with self.subTest(command=command):
                self.assertTrue(runs_tests(command))

    def test_listing_after_an_edit_does_not_verify_the_change(self):
        def step(number, commands=(), edits=()):
            return {"step": number, "calls": [{"edits": list(edits), "commands": [
                {"cmd": cmd, "exit_code": code} for cmd, code in commands]}]}

        edit = step(1, edits=[{"path": "demo.ts"}])
        listing = "vitest list --filesOnly"
        cases = [
            ([edit, step(2, [(listing, 0)])], [], "unverified"),
            ([edit, step(2, [(listing, 1)])], [], "unverified"),
            ([edit, step(2, [(listing, 0)]), step(3, [("vitest run list.spec.ts", 0)])],
             [[3, 0]], "test"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            data, story, page = (Path(tmp) / name for name in ("run.json", "article.json", "index.html"))
            for steps, expected, state in cases:
                with self.subTest(steps=steps):
                    data.write_text(json.dumps({"agent": "Synthetic", "steps": steps}), encoding="utf-8")
                    story.write_text(json.dumps({"lang": "en", "title": "Review", "phases": [
                        {"title": "Check", "steps": [1, len(steps)]}]}), encoding="utf-8")
                    result = run("build.py", data, story, "-o", page)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    html = page.read_text(encoding="utf-8")
                    self.assertEqual(json.loads(re.search(r"const tests = (.*);", html)[1]), expected)
                    self.assertEqual(json.loads(re.search(r"const recap = (.*);", html)[1])["state"], state)
                    self.assertEqual("1 test run" in html, bool(expected))
