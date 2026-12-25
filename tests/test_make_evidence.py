"""Make's planning/query modes do not establish that a test recipe ran."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_pipeline import run


class MakeTestEvidence(unittest.TestCase):
    def test_make_modes_in_rendered_replays(self):
        # Exercise the ordinary build CLI and all three consumers of test evidence.
        cases = [
            ("make test -n", 0, False), ("make test --dry-run", 0, False),
            ("make test --just-print", 0, False), ("make test --recon", 0, False),
            ("make test -q", 1, False), ("make test --question", 1, False),
            ("cd src && /usr/bin/make test '-n' # preview", 0, False),
            ("make test", 0, True), ("make test OPT=-n", 0, True),
            ("make test -f -n", 0, True), ("make test -- -q", 0, True),
        ]
        article = {"lang": "en", "title": "Build replay",
                   "phases": [{"title": "Edit and check", "steps": [1, 2]}]}
        with tempfile.TemporaryDirectory() as tmp:
            data, art, out = (Path(tmp) / name for name in ("run.json", "article.json", "index.html"))
            art.write_text(json.dumps(article), encoding="utf-8")
            for cmd, code, is_test in cases:
                with self.subTest(cmd=cmd):
                    session = {"agent": "Synthetic", "steps": [
                        {"step": 1, "calls": [{"edits": [{"path": "demo.py"}], "commands": []}]},
                        {"step": 2, "calls": [{"edits": [], "commands": [{"cmd": cmd, "exit_code": code}]}]},
                    ]}
                    data.write_text(json.dumps(session), encoding="utf-8")
                    res = run("build.py", data, art, "-o", out)
                    self.assertEqual(res.returncode, 0, res.stderr)
                    page = out.read_text(encoding="utf-8")
                    tests = json.loads(re.search(r"const tests = (.*);", page)[1])
                    recap = json.loads(re.search(r"const recap = (.*);", page)[1])
                    self.assertEqual(tests, [[2, code]] if is_test else [])
                    self.assertEqual(recap["state"], "test" if is_test else "unverified")
                    self.assertEqual("1 test run" in page, is_test)
