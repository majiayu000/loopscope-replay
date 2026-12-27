"""An explicit zero Go test repetition count is not passing test evidence."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_pipeline import run
from test_recap import build


CASES = [
    ("go test -count=0", False),
    ("go test -count=+0", False),
    ("go test -count=-0", False),
    ("go test -count=00", False),
    ("go test -count=0x0", False),
    ("go test -count=0b0", False),
    ("go test -count=0o0", False),
    ("go test -count=0_0", False),
    ("go test -count=0x_0", False),
    ("go test -count=-0b_0", False),
    ("go test -count=0X00", False),
    ("go test -count=000_0", False),
    ("go test -count=0_", False),
    ("go test -count=0x", False),
    ("go test -count=0xG", False),
    ("go test -count=-1", False),
    ("go test -count=bad -count=1", False),
    ("go test -count=0 -v -short", False),
    ("go test -count=0 -args -test.v", False),
    ("go test -count 0 ./...", False),
    ("go test --count=0 ./...", False),
    ("go test -test.count=0", False),
    ("go test -args -test.count=0", False),
    ("go test -count=1 -count=0", False),
    ("go test -count=1 -args -test.count=0", False),
    ("go test -count=0 -cpu 1,2", False),
    ("go test -bench . -bench='' -count=0", False),
    ("cd app && /opt/bin/go test '-count=0' # skip repetitions", False),
    ("go test -count=0 -count=1", True),
    ("go test -count=0 -test.count=1", True),
    ("go test -count=0 -args -test.count=1", True),
    ("go test -count=0 -bench .", True),
    ("go test -count=0 -args -test.bench .", True),
    ("go test -count=0 -fuzz FuzzProbe", True),
    ("go test -run -count=0", True),
    ("go test -ldflags '-count=0'", True),
    ("go test # -count=0", True),
    ("go test -count=1", True),
    ("go test -count=0 -count=0x1", True),
    ("go test -count=0 -count=01", True),
    ("go test -args -custom -test.count=0", True),
    ("go test -custom -count=0", True),
    ("go test", True),
]


class GoZeroCountEvidence(unittest.TestCase):
    def test_command_classification(self):
        for cmd, expected in CASES:
            with self.subTest(cmd=cmd):
                self.assertEqual(build.runs_tests(cmd), expected)

    def test_export_preserves_commands_and_only_credits_actual_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, story, page = (Path(tmp) / name for name in ("run.json", "article.json", "index.html"))
            story.write_text(json.dumps({"lang": "en", "title": "Verify the change",
                                         "phases": [{"title": "Check", "steps": [1, 2]}]}), encoding="utf-8")
            for cmd, expected in CASES:
                with self.subTest(cmd=cmd):
                    steps = [
                        {"step": 1, "calls": [{"edits": [{"path": "sample.go"}], "commands": []}]},
                        {"step": 2, "calls": [{"edits": [], "commands": [{"cmd": cmd, "exit_code": 0}]}]},
                    ]
                    data.write_text(json.dumps({"synthetic": True, "agent": "Demo", "steps": steps}), encoding="utf-8")
                    result = run("build.py", data, story, "-o", page)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    rendered = page.read_text(encoding="utf-8")
                    self.assertEqual(json.loads(re.search(r"const tests = (.*);", rendered)[1]),
                                     [[2, 0]] if expected else [])
                    self.assertEqual(json.loads(re.search(r"const recap = (.*);", rendered)[1])["state"],
                                     "test" if expected else "unverified")
                    self.assertEqual("1 test run" in rendered, expected)
                    payload = json.loads(re.search(r'<script id="run-data" type="application/json">(.*?)</script>', rendered)[1])
                    self.assertEqual(payload["steps"], steps)
