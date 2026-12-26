"""Go's dry-run build flag prints a test plan without executing it."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_pipeline import run


class GoDryRunEvidence(unittest.TestCase):
    def test_replay_distinguishes_plans_from_test_runs(self):
        cases = [
            ("go test -n ./...", 0, False),
            ("go test ./... --n=true", 0, False),
            ("cd app && /opt/bin/go test '-n' # show plan", 0, False),
            ("go test -n=false -n", 0, False),
            ("go test -n -c=false", 0, False),
            ("go test -c -n=false", 0, False),
            ("go test -n", 1, False),
            ("go test -x ./...", 0, True),
            ("go test -n=false", 0, True),
            ("go test -n -n=false", 0, True),
            ("go test -run -n", 0, True),
            ("go test -run=-n", 0, True),
            ("go test -args -n", 0, True),
            ("go test ./... # -n", 0, True),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            data, story, page = (Path(tmp) / name for name in ("run.json", "article.json", "index.html"))
            story.write_text(json.dumps({"lang": "en", "title": "Review",
                                         "phases": [{"title": "Check", "steps": [1, 2]}]}), encoding="utf-8")
            for cmd, code, is_test in cases:
                with self.subTest(cmd=cmd):
                    steps = [
                        {"step": 1, "calls": [{"edits": [{"path": "example.go"}], "commands": []}]},
                        {"step": 2, "calls": [{"edits": [], "commands": [{"cmd": cmd, "exit_code": code}]}]},
                    ]
                    data.write_text(json.dumps({"synthetic": True, "agent": "Demo", "steps": steps}), encoding="utf-8")
                    result = run("build.py", data, story, "-o", page)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    rendered = page.read_text(encoding="utf-8")
                    tests = json.loads(re.search(r"const tests = (.*);", rendered)[1])
                    recap = json.loads(re.search(r"const recap = (.*);", rendered)[1])
                    self.assertEqual(tests, [[2, code]] if is_test else [])
                    self.assertEqual(recap["state"], "test" if is_test else "unverified")
                    self.assertEqual("1 test run" in rendered, is_test)
