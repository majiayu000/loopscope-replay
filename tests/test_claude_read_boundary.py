"""Absolute read targets must be inside the recorded repository, not share its prefix."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import extract


class ClaudeReadBoundary(unittest.TestCase):
    def replay(self, repo, targets):
        rows = [{"type": "user", "cwd": repo, "timestamp": "2026-01-01T00:00:00Z",
                 "message": {"content": "Review files"}}]
        for i, (tool, target) in enumerate(targets):
            identity = f"call{i}"
            inp = {"file_path": target} if tool == "Read" else {"path": target, "pattern": "sample"}
            rows.extend([
                {"type": "assistant", "timestamp": "2026-01-01T00:00:01Z",
                 "message": {"id": identity, "model": "claude-sonnet-4-5",
                             "usage": {"input_tokens": 4, "output_tokens": 5},
                             "content": [{"type": "tool_use", "id": identity,
                                          "name": tool, "input": inp}]}},
                {"type": "user", "timestamp": "2026-01-01T00:00:02Z",
                 "message": {"content": [{"type": "tool_result", "tool_use_id": identity,
                                          "content": f"synthetic preview {i}"}]}},
            ])
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "claude.jsonl"
            source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result, data, _ = extract(source, tmp, repo=repo)
            self.assertEqual(result.returncode, 0, result.stderr)
            return [s["calls"][0]["commands"][0] for s in data["steps"]]

    def test_outside_prefix_and_parent_targets_keep_only_size(self):
        repo = "/Users/alice/proj"
        for tool in ("Read", "Grep", "Glob"):
            targets = [(tool, path) for path in (repo + "-other/file", repo + "/../outside/file",
                                                  "/repository/file", "/repo/file")]
            for i, command in enumerate(self.replay(repo, targets)):
                with self.subTest(tool=tool, target=targets[i][1]):
                    self.assertEqual(command["cmd"], f"{tool} (file outside the repo)")
                    self.assertIsNone(command["output"])
                    self.assertEqual(command["output_chars"], len(f"synthetic preview {i}"))
                    self.assertEqual(command["exit_code"], 0)

    def test_repo_root_children_and_temp_aliases_remain_visible(self):
        repo = "/private/tmp/example"
        paths = [repo, repo + "/child", "/tmp/example/child", repo + "/./child",
                 repo + "/sub/../child", "child"]
        for i, command in enumerate(self.replay(repo, [("Read", p) for p in paths])):
            with self.subTest(path=paths[i]):
                self.assertEqual(command["output"], f"synthetic preview {i}")
                self.assertEqual(command["exit_code"], 0)
