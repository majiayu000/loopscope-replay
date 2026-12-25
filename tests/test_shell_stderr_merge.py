"""A shell stderr merge preserves a test command's own exit status."""
import json
from pathlib import Path
import re
import tempfile
import unittest

from test_pipeline import article, run
from test_recap import review


class StderrMergeEvidence(unittest.TestCase):
    def test_a_final_stderr_merge_keeps_runner_options_and_command_boundaries(self):
        for command in ("python3 -m unittest test_demo 2>&1", "pytest -q\t2>&1 ",
                        "cd project && cargo test 2>&1"):
            with self.subTest(command=command):
                self.assertEqual(review({"edit": True}, {command: 0})["state"], "test")
        for command in ("pytest --collect-only 2>&1", "jest --listTests 2>&1",
                        "make test -n 2>&1", "pytest -q || true 2>&1",
                        "pytest -q 2>&1 | cat", "pytest -q; echo done 2>&1",
                        "pytest\necho done 2>&1", "pytest 'unterminated 2>&1"):
            with self.subTest(command=command):
                self.assertEqual(review({"edit": True}, {command: 0})["state"], "unverified")

    def test_cli_keeps_return_codes_in_the_recap_and_last_test_index(self):
        command = "python3 -m unittest test_demo 2>&1"
        def step(n, edits=(), commands=()):
            return {"step": n, "calls": [{"edits": list(edits), "commands": list(commands)}]}
        steps = [
            step(1, commands=[{"cmd": command, "exit_code": 1}]),
            step(2, edits=[{"path": "demo.py"}]),
            step(3, commands=[{"cmd": command, "exit_code": 0}]),
        ]
        with tempfile.TemporaryDirectory() as d:
            log, story, page = [Path(d) / name for name in ("run.json", "article.json", "page.html")]
            log.write_text(json.dumps({"agent": "Demo", "steps": steps}), encoding="utf-8")
            story.write_text(json.dumps(article(phases=[{"title": "Verify", "steps": [1, 3]}])), encoding="utf-8")
            built = run("build.py", log, story, "-o", page)
            self.assertEqual(built.returncode, 0, built.stderr)
            html = page.read_text(encoding="utf-8")
        self.assertIn("2 test runs", html)
        self.assertEqual(json.loads(re.search(r"const tests = (.+);", html)[1]), [[1, 1], [3, 0]])
        recap = json.loads(re.search(r"const recap = (.+);", html)[1])
        self.assertEqual(recap["state"], "repeat")
        self.assertEqual([p["role"] for p in recap["points"]], ["failed", "edit", "repeat"])
