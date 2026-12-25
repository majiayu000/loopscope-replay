"""Pytest fixture listing aliases do not execute tests."""
import json
import re
from pathlib import Path
import tempfile
import unittest

from test_pipeline import article, run
from test_recap import review


class PytestFuncargsEvidence(unittest.TestCase):
    def test_fixture_listing_alias_does_not_verify_an_edit(self):
        for runner in ("pytest", "python3 -m pytest"):
            for option in ("--funcargs", "--fixtures", "--fixtures-per-test"):
                with self.subTest(runner=runner, option=option):
                    cmd = f"{runner} -q {option}"
                    self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "unverified")

    def test_execution_and_positional_controls(self):
        for cmd in ("pytest --cache-clear", "pytest -- --funcargs",
                    "python3 -m pytest -k 'mentions --funcargs'", "pytest --setup-show"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "test")
        for cmd in ("pytest --cache-show", "python3 -m pytest --cache-show=cache/*"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "unverified")

    def test_rendered_fixture_listing_does_not_verify_an_edit(self):
        with tempfile.TemporaryDirectory() as directory:
            log, story, output = [Path(directory) / name for name in ("run.json", "article.json", "out.html")]
            calls = [
                {"edits": [{"path": "sample.py"}], "commands": []},
                {"edits": [], "commands": [
                    {"cmd": cmd, "exit_code": 0} for cmd in (
                        "pytest --funcargs", "python3 -m pytest --funcargs")]},
            ]
            story.write_text(json.dumps(article(phases=[{"title": "Fix", "steps": [1, 2]}])),
                             encoding="utf-8")
            for execution in (False, True):
                with self.subTest(execution=execution):
                    if execution:
                        calls[1]["commands"].append({"cmd": "pytest --cache-clear", "exit_code": 0})
                    log.write_text(json.dumps({"agent": "Demo", "steps": [
                        {"step": 1, "calls": [calls[0]]}, {"step": 2, "calls": [calls[1]]}]}),
                        encoding="utf-8")
                    result = run("build.py", log, story, "-o", output)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    page = output.read_text(encoding="utf-8")
                    tests = json.loads(re.search(r"const tests = (.*);", page)[1])
                    recap = json.loads(re.search(r"const recap = (.*);", page)[1])
                    self.assertEqual(recap["state"], "test" if execution else "unverified")
                    self.assertEqual(tests, [[2, 0]] if execution else [])
