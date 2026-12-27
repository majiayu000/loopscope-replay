"""A Claude Bash result need not establish a completed command's exit status."""
import json
from pathlib import Path
import re
import tempfile
import unittest

from test_pipeline import article, extract, run


class ClaudeBackgroundBash(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def export(self, results):
        rows = [{"type": "user", "timestamp": "2026-01-01T00:00:00Z",
                 "message": {"content": "Check the project"}}]
        for i, (failed, detail, request_background) in enumerate(results, 1):
            key = f"bash-{i}"
            command = {"command": "pytest"}
            if request_background:
                command["run_in_background"] = True
            rows.append({"type": "assistant", "timestamp": f"2026-01-01T00:00:{2*i:02}Z",
                         "message": {"id": f"response-{i}", "content": [
                             {"type": "tool_use", "id": key, "name": "Bash", "input": command}
                         ]}})
            if failed is not None:
                rows.append({"type": "user", "timestamp": f"2026-01-01T00:00:{2*i+1:02}Z",
                             "message": {"content": [{"type": "tool_result", "tool_use_id": key,
                                                      "is_error": failed, "content": "Recorded output"}]},
                             "toolUseResult": detail})
        log = self.root / "authored.jsonl"
        log.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
        proc, data, path = extract(log, self.root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return data, path

    def assert_unconfirmed_retry(self, detail, request_background=False):
        data, path = self.export([(True, {}, False), (False, detail, request_background)])
        story = self.root / "article.json"
        story.write_text(json.dumps(article(steps={}, phases=[
            {"title": "First run", "steps": [1, 1]},
            {"title": "Retry", "steps": [2, 2]},
        ])), encoding="utf-8")
        page = self.root / "index.html"
        built = run("build.py", path, story, "-o", page)
        self.assertEqual(built.returncode, 0, built.stderr)
        html = page.read_text(encoding="utf-8")
        recap = json.loads(re.search(r"const recap = (.*);", html)[1])
        self.assertEqual(recap["state"], "unknown")
        self.assertEqual(recap["points"][-1], {"step": 2, "role": "repeat", "code": None})
        self.assertIn('<span class="ev">No result · 1 test run</span>', html)
        retry = data["steps"][1]["calls"][0]["commands"][0]
        self.assertIsNone(retry["exit_code"])
        self.assertEqual(retry["output"], "Recorded output")
        self.assertEqual(data["derived"]["failed_commands"], 1)

    def test_background_retry_has_no_passing_result_in_the_replay(self):
        self.assert_unconfirmed_retry({"backgroundTaskId": "job-2"}, request_background=True)

    def test_interrupted_foreground_retry_has_no_passing_result_in_the_replay(self):
        self.assert_unconfirmed_retry({"interrupted": True})

    def test_interruption_requires_a_boolean_and_preserves_explicit_errors(self):
        data, _ = self.export([
            (True, {"interrupted": True}, False),
            (False, {"interrupted": False}, False),
            (False, {"interrupted": None}, False),
            (False, {"interrupted": "false"}, False),
            (False, {"interrupted": 1}, False),
        ])
        self.assertEqual([s["calls"][0]["commands"][0]["exit_code"] for s in data["steps"]],
                         [1, 0, 0, 0, 0])

    def test_only_recorded_background_launches_suppress_success(self):
        data, _ = self.export([
            (False, {"backgroundTaskId": "auto-job"}, False),
            (True, {"backgroundTaskId": "failed-job"}, True),
            (False, {}, False),
            (False, {"backgroundTaskId": None}, False),
            (False, {"backgroundTaskId": " "}, False),
            (False, {"backgroundTaskId": False}, False),
            (None, {}, True),
        ])
        codes = [s["calls"][0]["commands"][0]["exit_code"] for s in data["steps"]]
        self.assertEqual(codes, [None, 1, 0, 0, 0, 0, None])
