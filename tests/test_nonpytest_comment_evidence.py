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

    def test_comment_operators_do_not_hide_tests_or_turn_chains_into_evidence(self):
        for command in (
            "make test # ordinary suite; slow suite later",
            "python3 -m unittest # unit & integration",
            "npm test # CI | optional lint",
            "cd project && pytest -q # optional && docs",
            "cargo test 2>&1 # include stderr; keep results",
        ):
            with self.subTest(command=command):
                self.assertEqual(review({"edit": True}, {command: 0})["state"], "test")
        for command in (
            "pytest || true # ignore; explain",
            "pytest | cat # pipeline & notes",
            "pytest; printf done # grouped | commands",
            "pytest # first; comment\nfalse",
            "pytest -k '#quoted' || true",
            r"pytest -k \#escaped || true",
            "pytest -k case#tag || true",
            "make test -n # plan; do not execute",
            "npm test --silent --help # usage | output",
        ):
            with self.subTest(command=command):
                self.assertEqual(review({"edit": True}, {command: 0})["state"], "unverified")

    def test_newer_failure_with_comment_displaces_an_earlier_pass_in_export(self):
        failed = "python3 -m unittest test_sample # unit & integration"
        steps = [
            {"step": 1, "calls": [{"edits": [{"path": "sample.py"}], "commands": []}]},
            {"step": 2, "calls": [{"edits": [], "commands": [{"cmd": "python3 -m unittest", "exit_code": 0}]}]},
            {"step": 3, "calls": [{"edits": [], "commands": [{"cmd": failed, "exit_code": 1}]}]},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            data, story, out = (Path(tmp) / n for n in ("run.json", "article.json", "out.html"))
            data.write_text(json.dumps({"synthetic": True, "agent": "Demo", "steps": steps}), encoding="utf-8")
            story.write_text(json.dumps(article(phases=[{"title": "Verify", "steps": [1, 3]}])), encoding="utf-8")
            result = run("build.py", data, story, "-o", out)
            self.assertEqual(result.returncode, 0, result.stderr)
            page = out.read_text(encoding="utf-8")
            tests = json.loads(re.search(r"const tests = (.*);", page)[1])
            recap = json.loads(re.search(r"const recap = (.*);", page)[1])
            with self.subTest("timeline"):
                self.assertEqual(tests, [[2, 0], [3, 1]])
            with self.subTest("recap"):
                self.assertEqual(recap["state"], "failed")
            payload = json.loads(re.search(r'<script id="run-data" type="application/json">(.*?)</script>', page)[1])
            self.assertEqual(payload["steps"], steps)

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
