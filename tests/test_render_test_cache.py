"""A render classifies repeated commands once without dropping evidence."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_pipeline import SCRIPTS, article

sys.path.insert(0, str(SCRIPTS))
import build


class RenderTestCache(unittest.TestCase):
    def test_repeated_commands_only_classified_once_per_render(self):
        with tempfile.TemporaryDirectory() as directory:
            log, story, output = [Path(directory) / name for name in ("run.json", "article.json", "out.html")]
            steps = []
            for n in range(1, 5):
                commands = [{"cmd": "pytest", "exit_code": int(n == 1)}]
                commands += [{"cmd": "pytest --collect-only", "exit_code": 0}] * 256
                steps.append({"step": n, "calls": [{"edits": [], "commands": commands}]})
            log.write_text(json.dumps({"agent": "Demo", "steps": steps}), encoding="utf-8")
            story.write_text(json.dumps(article()), encoding="utf-8")
            with patch.object(sys, "argv", ["build.py", str(log), str(story), "-o", str(output)]):
                with patch.object(build, "runs_tests", wraps=build.runs_tests) as classify:
                    build.main()
                    observed = classify.call_count
            page = output.read_text(encoding="utf-8")
            self.assertIn("2 test runs", page)
            self.assertIn("[[1, 1], [2, 0], [3, 0], [4, 0]]", page)
            self.assertEqual(observed, 2)

    def test_cargo_nonexecution_does_not_appear_as_test_evidence(self):
        from test_pipeline import run

        with tempfile.TemporaryDirectory() as directory:
            log, story, output = [Path(directory) / name for name in ("run.json", "article.json", "out.html")]
            steps = [
                {"step": 1, "calls": [{"edits": [{"path": "src/lib.rs"}], "commands": []}]},
                {"step": 2, "calls": [{"edits": [], "commands": [
                    {"cmd": cmd, "exit_code": 0} for cmd in
                    ("cargo test --help", "cargo nextest r --no-run", "cargo nextest run -h",
                     "cargo test -- --list", "go test -c", "go test -list .", "go test -args -h", "npm test --help")
                ]}]},
            ]
            log.write_text(json.dumps({"agent": "Demo", "steps": steps}), encoding="utf-8")
            story.write_text(json.dumps(article(phases=[{"title": "Fix", "steps": [1, 2]}])), encoding="utf-8")
            res = run("build.py", log, story, "-o", output)
            self.assertEqual(res.returncode, 0, res.stderr)
            page = output.read_text(encoding="utf-8")
            self.assertIn("const tests = [];", page)
            self.assertIn('"state": "unverified"', page)
            self.assertNotIn("8 test runs", page)
