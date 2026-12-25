"""Pytest's cache inspection reports success without executing tests."""
import json
import re
from pathlib import Path
import tempfile
import unittest

from test_pipeline import article, run
from test_recap import review


class PytestCacheEvidence(unittest.TestCase):
    def test_cache_inspection_is_not_test_evidence(self):
        for runner in ("pytest", "python3 -m pytest"):
            for option in ("--cache-show", "--cache-show='cache/*'",
                           "--cache-show 'cache/*'", "--cache-show=", "--cache-show ''"):
                with self.subTest(runner=runner, option=option):
                    cmd = f"{runner} -q {option}"
                    self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "unverified")

    def test_cache_clearing_and_positional_controls(self):
        for cmd in ("pytest --cache-clear", "python -m pytest --cache-clear -q",
                    "pytest -k 'mentions --cache-show=cache/*'",
                    "pytest -- --cache-show", "pytest -- --cache-show=cache"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "test")

    def test_shell_comments_do_not_change_pytest_evidence(self):
        for command in (
            "pytest -q # --cache-show", "python3 -m pytest -q # --cache-show=cache/nodeids",
            "pytest --cache-clear # --cache-show", "pytest -q # '--cache-show",
            "pytest -k 'case' # --cache-show",
        ):
            with self.subTest(command=command):
                self.assertEqual(review({"edit": True}, {command: 0})["state"], "test")
        for command in (
            "pytest --cache-show # ignored", "pytest -q case#one --cache-show",
            "pytest -q '#argument' --cache-show", r"pytest -q \#argument --cache-show",
            r"pytest -q a\ #b --cache-show", "pytest -q ''#b --cache-show",
            "pytest -q ${selection:-case # inside} --cache-show",
        ):
            with self.subTest(command=command):
                self.assertEqual(review({"edit": True}, {command: 0})["state"], "unverified")

    def test_rendered_cache_inspection_does_not_verify_an_edit(self):
        with tempfile.TemporaryDirectory() as directory:
            log, story, output = [Path(directory) / name for name in ("run.json", "article.json", "out.html")]
            calls = [
                {"edits": [{"path": "sample.py"}], "commands": []},
                {"edits": [], "commands": [
                    {"cmd": cmd, "exit_code": 0} for cmd in (
                        "pytest --cache-show", "python3 -m pytest --cache-show=cache/*")]},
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
