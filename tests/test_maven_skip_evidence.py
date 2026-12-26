"""Explicit Maven test-skip properties are not test execution evidence."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_pipeline import run


class MavenSkipEvidence(unittest.TestCase):
    def test_build_distinguishes_skipped_checks_from_test_runs(self):
        cases = [
            ("mvn test -DskipTests", 0, False),
            ("mvn test -q -DskipTests=true", 0, False),
            ("mvn test -Dmaven.test.skip=true", 1, False),
            ("cd app && /opt/bin/mvn test '-Dmaven.test.skip=true' # compile only", 0, False),
            ("mvn test", 0, True),
            ("mvn test -DskipTests=false", 0, True),
            ("mvn test -Dmaven.test.skip=false", 0, True),
            ("mvn test -B -Dtest=SampleTest -Dmaven.test.skip -ntp", 0, False),
            ("mvn test -DskipTests -DskipTests=false", 0, True),
            ("mvn test -DskipITs", 0, True),
            ("mvn test -Dnote=-DskipTests", 0, True),
            ("mvn test -f -DskipTests", 0, True),
            ("mvn test # -DskipTests", 0, True),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            data, art, out = (Path(tmp) / name for name in ("run.json", "article.json", "index.html"))
            art.write_text(json.dumps({"lang": "en", "title": "Build replay",
                                      "phases": [{"title": "Edit and check", "steps": [1, 2]}]}),
                           encoding="utf-8")
            for cmd, code, is_test in cases:
                with self.subTest(cmd=cmd):
                    steps = [
                        {"step": 1, "calls": [{"edits": [{"path": "Sample.java"}], "commands": []}]},
                        {"step": 2, "calls": [{"edits": [], "commands": [{"cmd": cmd, "exit_code": code}]}]},
                    ]
                    data.write_text(json.dumps({"agent": "Synthetic", "steps": steps}), encoding="utf-8")
                    result = run("build.py", data, art, "-o", out)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    page = out.read_text(encoding="utf-8")
                    tests = json.loads(re.search(r"const tests = (.*);", page)[1])
                    recap = json.loads(re.search(r"const recap = (.*);", page)[1])
                    self.assertEqual(tests, [[2, code]] if is_test else [])
                    self.assertEqual(recap["state"], "test" if is_test else "unverified")
                    self.assertEqual("1 test run" in page, is_test)
