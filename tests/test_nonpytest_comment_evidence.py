"""A shell comment cannot select or suppress non-pytest test runner modes."""
import json
import re
from pathlib import Path
import tempfile
import unittest

from test_pipeline import article, run
from test_recap import review


class ShellCommentEvidence(unittest.TestCase):
    def test_execution_with_commented_information_flags(self):
        for command in (
            "cargo test # --no-run",
            "cargo test -- # --list",
            "go test ./... # -c",
            "go test ./... # -list .",
            "python3 -m unittest # --help",
            "python -m unittest # -h",
        ):
            with self.subTest(command=command):
                self.assertEqual(review({"edit": True}, {command: 0})["state"], "test")

    def test_information_flags_with_trailing_comments(self):
        for command in (
            "npm test --help # show usage",
            "npm run test --version # installed npm",
            "playwright test --list # discovery",
            "jest --listTests # discovery",
            "make test -n # dry run",
            "cargo test --no-run # compile",
            "go test -c # compile",
        ):
            with self.subTest(command=command):
                self.assertEqual(review({"edit": True}, {command: 0})["state"], "unverified")

    def test_quotes_and_forwarded_arguments_keep_existing_semantics(self):
        for command in (
            "cargo test -- --skip '#' --list",
            "go test -run '#' -c",
            "npm test '--help'",
            "jest '--listTests'",
        ):
            with self.subTest(command=command):
                self.assertEqual(review({"edit": True}, {command: 0})["state"], "unverified")
        for command in ("npm test -- --help", "go test -run '# -c'", "cargo test -- --skip '# --list'"):
            with self.subTest(command=command):
                self.assertEqual(review({"edit": True}, {command: 0})["state"], "test")

    def test_replay_cli_preserves_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            log, story, output = [Path(directory) / n for n in ("run.json", "article.json", "out.html")]
            story.write_text(json.dumps(article(phases=[{"title": "Fix", "steps": [1, 3]}])), encoding="utf-8")
            steps = [
                {"step": 1, "calls": [{"edits": [{"path": "example.py"}], "commands": []}]},
                {"step": 2, "calls": [{"edits": [], "commands": [{"cmd": "npm test --help # usage", "exit_code": 0}]}]},
                {"step": 3, "calls": [{"edits": [], "commands": [{"cmd": "cargo test # --no-run", "exit_code": 0}]}]},
            ]
            log.write_text(json.dumps({"agent": "Demo", "steps": steps}), encoding="utf-8")
            result = run("build.py", log, story, "-o", output)
            self.assertEqual(result.returncode, 0, result.stderr)
            tests = json.loads(re.search(r"const tests = (.*);", output.read_text(encoding="utf-8"))[1])
            self.assertEqual(tests, [[3, 0]])
