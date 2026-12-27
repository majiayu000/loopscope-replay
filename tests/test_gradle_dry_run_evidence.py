"""A planned Gradle test is a recorded command, not evidence of test execution."""
import json
from pathlib import Path
import re
import tempfile
import unittest

from test_pipeline import run
from test_recap import build


class GradleDryRunEvidence(unittest.TestCase):
    def test_plan_and_simulation_options(self):
        for cmd in ("gradle test --dry-run", "gradle test -m", "gradle test --test-dry-run",
                    "cd app && CI=1 /opt/bin/gradle test '--dry-run' # preview",
                    "gradle test --tests 'sample.*' --test-dry-run",
                    "gradle test --no-daemon --dry-run --info"):
            with self.subTest(cmd=cmd):
                self.assertFalse(build.runs_tests(cmd))

    def test_normal_runs_and_arguments_that_only_look_like_flags(self):
        for cmd in ("gradle test", "gradle test --no-test-dry-run", "gradle test --tests Sample",
                    "gradle test --tests=Example.dry-run", "gradle test --tests '--dry-run'",
                    "gradle test -Pnote=--dry-run", "gradle test --test-dry-run integrationTest",
                    "gradle test --tests Sample # --test-dry-run"):
            with self.subTest(cmd=cmd):
                self.assertTrue(build.runs_tests(cmd))

    def test_export_preserves_commands_without_crediting_dry_runs(self):
        steps = [
            {"step": 1, "calls": [{"edits": [{"path": "Demo.java"}], "commands": []}]},
            {"step": 2, "calls": [{"edits": [], "commands": [
                {"cmd": "gradle test -m", "exit_code": 1},
                {"cmd": "gradle test --test-dry-run", "exit_code": 0},
            ]}]},
        ]
        actual = {"step": 3, "calls": [{"edits": [], "commands": [{"cmd": "gradle test", "exit_code": 0}]}]}
        with tempfile.TemporaryDirectory() as tmp:
            data, article, output = (Path(tmp) / p for p in ("run.json", "article.json", "index.html"))
            for extra, expected_tests, state in (([], [], "unverified"), ([actual], [[3, 0]], "test")):
                with self.subTest(state=state):
                    rows = steps + extra
                    data.write_text(json.dumps({"agent": "Demo", "synthetic": True, "steps": rows}), encoding="utf-8")
                    article.write_text(json.dumps({"title": "Check the change", "lang": "en", "phases": [
                        {"title": "Verify", "steps": [1, len(rows)]}]}), encoding="utf-8")
                    result = run("build.py", data, article, "-o", output)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    page = output.read_text(encoding="utf-8")
                    self.assertEqual(json.loads(re.search(r"const tests = (.*);", page)[1]), expected_tests)
                    self.assertEqual(json.loads(re.search(r"const recap = (.*);", page)[1])["state"], state)
                    self.assertIn("1 failed", page)
                    self.assertNotIn("test runs", re.search(r'<span class="ev">(.*?)</span>', page)[1])
                    self.assertEqual("1 test run" in page, bool(extra))
                    payload = re.search(r'<script id="run-data" type="application/json">(.*?)</script>', page)[1]
                    self.assertEqual(json.loads(payload)["steps"], rows)
