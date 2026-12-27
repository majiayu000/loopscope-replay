"""npm logging modifiers do not turn help/version into test execution."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_pipeline import run
from test_recap import build

CASES = [
    ("npm test --silent --help", False),
    ("npm test --help --silent", False),
    ("npm test --quiet --version", False),
    ("npm run test --silent --help", False),
    ("npm test -s --help", False),
    ("npm run test -q --version", False),
    ("npm test --silent --quiet --help=true", False),
    ("npm test --silent", True),
    ("npm test -s", True),
    ("npm run test -q", True),
    ("npm test -- --help", True),
    ("npm test --silent -- --version", True),
    ("npm test --help=false --silent", True),
    ("npm test --version=false --quiet", True),
    ("npm test --loglevel --help", True),
    ("npm test --silent --help fixture", True),
]


class NpmQuietInformation(unittest.TestCase):
    def test_classification(self):
        for command, expected in CASES:
            with self.subTest(command=command):
                self.assertEqual(build.runs_tests(command), expected)

    def test_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, article, page = (Path(tmp) / n for n in ("run.json", "article.json", "page.html"))
            article.write_text(json.dumps({"lang": "en", "title": "Verify", "phases": [
                {"title": "Check", "steps": [1, 2]}]}), encoding="utf-8")
            for command, expected in CASES:
                with self.subTest(command=command):
                    steps = [
                        {"step": 1, "calls": [{"edits": [{"path": "sample.js"}], "commands": []}]},
                        {"step": 2, "calls": [{"edits": [], "commands": [{"cmd": command, "exit_code": 0}]}]},
                    ]
                    data.write_text(json.dumps({"synthetic": True, "agent": "Demo", "steps": steps}), encoding="utf-8")
                    result = run("build.py", data, article, "-o", page)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    html = page.read_text(encoding="utf-8")
                    self.assertEqual(json.loads(re.search(r"const tests = (.*);", html)[1]),
                                     [[2, 0]] if expected else [])
                    self.assertEqual(json.loads(re.search(r"const recap = (.*);", html)[1])["state"],
                                     "test" if expected else "unverified")
                    payload = json.loads(re.search(r'<script id="run-data" type="application/json">(.*?)</script>', html)[1])
                    self.assertEqual(payload["steps"], steps)
