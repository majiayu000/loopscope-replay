"""RSpec dry runs still record commands, but execute no examples or hooks."""
import json
from pathlib import Path
import re
import tempfile
import unittest

from test_pipeline import run
from test_recap import build


class RspecDryRunEvidence(unittest.TestCase):
    def test_only_the_runner_option_denotes_a_dry_run(self):
        for cmd in ("rspec --dry-run", "rspec spec/demo_spec.rb --dry-run",
                    "cd app && CI=1 /opt/bin/rspec --format documentation '--dry-run' # plan",
                    "rspec --format=documentation --dry-run 2>&1",
                    "POSIXLY_CORRECT=1 rspec --dry-run spec/demo_spec.rb"):
            with self.subTest(cmd=cmd):
                self.assertFalse(build.runs_tests(cmd))
        for cmd in ("rspec", "rspec spec/demo_spec.rb", "rspec -- --dry-run",
                    "rspec --example '--dry-run'", "rspec --example=--dry-run",
                    "rspec --unfamiliar --dry-run", "rspec spec/demo_spec.rb # --dry-run",
                    "POSIXLY_CORRECT=1 rspec spec/demo_spec.rb --dry-run",
                    "rspec --no-dry-run", "rspec --dry-run=false"):
            with self.subTest(cmd=cmd):
                self.assertTrue(build.runs_tests(cmd))

    def test_html_retains_dry_run_without_verifying_the_edit(self):
        def step(n, cmd=None):
            return {"step": n, "calls": [{"edits": [] if cmd else [{"path": "demo.rb"}],
                                         "commands": [{"cmd": cmd, "exit_code": 0}] if cmd else []}]}

        with tempfile.TemporaryDirectory() as tmp:
            data, article, out = (Path(tmp) / n for n in ("run.json", "article.json", "index.html"))
            for actual, tests, state in (([], [], "unverified"),
                                         ([step(3, "rspec spec/demo_spec.rb")], [[3, 0]], "test")):
                with self.subTest(state=state):
                    rows = [step(1), step(2, "rspec --dry-run")] + actual
                    data.write_text(json.dumps({"agent": "Demo", "synthetic": True, "steps": rows}),
                                    encoding="utf-8")
                    article.write_text(json.dumps({"title": "Verify", "lang": "en", "phases": [
                        {"title": "Verify", "steps": [1, len(rows)]}]}), encoding="utf-8")
                    result = run("build.py", data, article, "-o", out)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    page = out.read_text(encoding="utf-8")
                    self.assertEqual(json.loads(re.search(r"const tests = (.*);", page)[1]), tests)
                    self.assertEqual(json.loads(re.search(r"const recap = (.*);", page)[1])["state"], state)
                    chips = re.search(r'<span class="ev">(.*?)</span>', page)[1]
                    self.assertEqual(chips, "1 file edited" + (" · 1 test run" if actual else ""))
                    payload = re.search(r'<script id="run-data" type="application/json">(.*?)</script>', page)[1]
                    self.assertEqual(json.loads(payload)["steps"], rows)
