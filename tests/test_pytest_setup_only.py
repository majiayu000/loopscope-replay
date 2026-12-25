"""Fixture setup or planning is not evidence that test bodies were executed."""
import json
import re
from pathlib import Path
import tempfile
import unittest

from test_pipeline import article, run
from test_recap import review


class PytestSetupEvidence(unittest.TestCase):
    def test_fixture_only_or_plan_does_not_verify_an_edit(self):
        for runner in ("pytest", "python3 -m pytest"):
            for option in ("--setup-only", "--setuponly", "--setup-plan", "--setupplan"):
                with self.subTest(runner=runner, option=option):
                    self.assertEqual(review({"edit": True}, {f"{runner} -q '{option}' tests": 0})["state"],
                                     "unverified")

    def test_execution_and_positional_controls(self):
        for cmd in ("pytest --setup-show tests", "python3 -m pytest --setupshow",
                    "pytest -k 'mentions --setup-only'", "pytest -- --setup-plan"):
            with self.subTest(cmd=cmd):
                self.assertEqual(review({"edit": True}, {cmd: 0})["state"], "test")

    def test_replay_cli_does_not_present_fixture_only_as_test_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            log, story, output = [Path(directory) / n for n in ("run.json", "article.json", "out.html")]
            steps = [
                {"step": 1, "calls": [{"edits": [{"path": "sample.py"}], "commands": []}]},
                {"step": 2, "calls": [{"edits": [], "commands": [
                    {"cmd": command, "exit_code": 0} for command in (
                        "pytest --setup-plan", "python3 -m pytest --setup-only",
                        "pytest --setuponly", "pytest --setupplan")]}]},
            ]
            story.write_text(json.dumps(article(phases=[{"title": "Fix", "steps": [1, 2]}])),
                             encoding="utf-8")
            for real_test in (False, True):
                with self.subTest(real_test=real_test):
                    if real_test:
                        steps[1]["calls"][0]["commands"].append(
                            {"cmd": "pytest --setup-show", "exit_code": 0})
                    log.write_text(json.dumps({"agent": "Demo", "steps": steps}), encoding="utf-8")
                    result = run("build.py", log, story, "-o", output)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    page = output.read_text(encoding="utf-8")
                    tests = json.loads(re.search(r"const tests = (.*);", page)[1])
                    recap = json.loads(re.search(r"const recap = (.*);", page)[1])
                    self.assertEqual(recap["state"], "test" if real_test else "unverified")
                    self.assertEqual(tests, [[2, 0]] if real_test else [])
