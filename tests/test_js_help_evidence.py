"""Printing runner help cannot verify a change, even when it exits successfully."""
import json
from pathlib import Path
import re
import tempfile
import unittest

from test_pipeline import run
from test_recap import build


class JavascriptRunnerHelp(unittest.TestCase):
    def test_direct_help_options_are_not_test_executions(self):
        for runner in ("vitest", "vitest run", "jest", "playwright test"):
            for flag in ("-h", "--help"):
                with self.subTest(runner=runner, flag=flag):
                    self.assertFalse(build.runs_tests(f"{runner} {flag}"))
        self.assertFalse(build.runs_tests("cd web && CI=1 ./node_modules/.bin/jest '--help' # usage"))

    def test_jest_show_config_is_not_a_test_execution(self):
        for command in ("jest --showConfig", "cd web && CI=1 ./node_modules/.bin/jest '--showConfig' # config",
                        "jest --showConfig 2>&1"):
            with self.subTest(command=command):
                self.assertFalse(build.runs_tests(command))

    def test_filters_and_forwarded_words_are_not_help_switches(self):
        for command in ("vitest run help.spec.ts", "jest -- --help", "playwright test --grep=help",
                        "jest parser.spec.js # --help", "vitest -t 'show --help'",
                        "jest -- --showConfig", "jest --showSeed", "jest -t 'show --showConfig'"):
            with self.subTest(command=command):
                self.assertTrue(build.runs_tests(command))

    def test_export_keeps_help_in_commands_but_out_of_test_evidence(self):
        def step(n, command=None, code=0):
            edits = [] if command else [{"path": "demo.ts"}]
            commands = [{"cmd": command, "exit_code": code}] if command else []
            return {"step": n, "calls": [{"edits": edits, "commands": commands}]}

        steps = [step(1), step(2, "vitest --help"), step(3, "jest --help", 1),
                 step(4, "playwright test --help"), step(5, "jest --showConfig")]
        with tempfile.TemporaryDirectory() as tmp:
            report, article, output = (Path(tmp) / name for name in ("run.json", "article.json", "page.html"))
            for actual, tests, state in (([], [], "unverified"), ([step(6, "vitest run")], [[6, 0]], "test")):
                with self.subTest(state=state):
                    rows = steps + actual
                    report.write_text(json.dumps({"agent": "Example", "steps": rows}), encoding="utf-8")
                    article.write_text(json.dumps({"title": "Check the change", "lang": "en", "phases": [
                        {"title": "Verify", "steps": [1, len(rows)]}]}), encoding="utf-8")
                    result = run("build.py", report, article, "-o", output)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    page = output.read_text(encoding="utf-8")
                    self.assertEqual(json.loads(re.search(r"const tests = (.*);", page)[1]), tests)
                    self.assertEqual(json.loads(re.search(r"const recap = (.*);", page)[1])["state"], state)
                    payload = re.search(r'<script id="run-data" type="application/json">(.*?)</script>', page)[1]
                    self.assertEqual(json.loads(payload)["steps"], rows)
                    self.assertIn("1 failed", page)
                    self.assertEqual("1 test run" in page, bool(actual))
