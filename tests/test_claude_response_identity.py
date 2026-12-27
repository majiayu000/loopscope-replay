"""Only identifiable Claude response fragments can share usage counters."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_pipeline import SCRIPTS


class ClaudeResponseIdentity(unittest.TestCase):
    def test_anonymous_responses_stay_separate_from_identified_fragments(self):
        def assistant(second, content, count, identity=None, **row):
            message = {
                "model": "claude-sonnet-4-5",
                "content": [{"type": "text", "text": content}],
                "usage": {"input_tokens": count, "output_tokens": count},
            }
            if identity is not None:
                message["id"] = identity
            return {"type": "assistant", "timestamp": f"2026-01-01T00:00:{second:02}Z",
                    "message": message, **row}

        rows = [
            {"type": "user", "timestamp": "2026-01-01T00:00:00Z", "message": {"content": "First request"}},
            assistant(1, "First anonymous response", 3),
            assistant(2, "Identified response", 5, "response"),
            assistant(3, "Fragment of identified response", 7, "response"),
            assistant(4, "Request fallback", 11, requestId="request", uuid="first-row"),
            assistant(5, "Fragment using the request fallback", 13, requestId="request", uuid="second-row"),
            assistant(6, "UUID fallback", 17, uuid="uuid-fallback"),
            assistant(7, "Fragment using the UUID fallback", 19, uuid="uuid-fallback"),
            {"type": "user", "timestamp": "2026-01-01T00:00:08Z", "message": {"content": "Second request"}},
            assistant(9, "Second anonymous response", 23),
        ]
        with tempfile.TemporaryDirectory() as temp:
            source, output = (Path(temp) / name for name in ("claude.jsonl", "run.json"))
            source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            subprocess.run([sys.executable, SCRIPTS / "extract.py", source, "--home", temp, "--no-git-identity",
                            "-o", output], check=True, capture_output=True)
            run = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual([(step["turn"], step["output"], step["messages"]) for step in run["steps"]], [
            (1, 3, ["First anonymous response"]),
            (1, 7, ["Identified response", "Fragment of identified response"]),
            (1, 13, ["Request fallback", "Fragment using the request fallback"]),
            (1, 19, ["UUID fallback", "Fragment using the UUID fallback"]),
            (2, 23, ["Second anonymous response"]),
        ])
        self.assertEqual(run["derived"]["tokens"]["output"], 65)
        self.assertEqual([(turn["first_step"], turn["last_step"]) for turn in run["derived"]["turns"]],
                         [(1, 4), (5, 5)])

    def test_unusable_ids_do_not_mask_valid_fallbacks_or_close_a_new_request(self):
        def request(second):
            return {"type": "user", "timestamp": f"2026-01-01T00:00:{second:02}Z",
                    "message": {"content": f"Request {second}"}}

        def response(second, identity, fallback, count, stop=None):
            return {"type": "assistant", "timestamp": f"2026-01-01T00:00:{second:02}Z",
                    "message": {"id": identity, "model": "fixture", "stop_reason": stop,
                                "usage": {"output_tokens": count}}, **fallback}

        for identity, fields in (("   ", lambda key: {"requestId": key}),
                                 ({"invalid": True}, lambda key: {"requestId": key}),
                                 (None, lambda key: {"requestId": ["invalid"], "uuid": key})):
            with self.subTest(identity=identity), tempfile.TemporaryDirectory() as temp:
                root = Path(temp) / "profile"
                source = root / "projects/demo/sample.jsonl"
                source.parent.mkdir(parents=True)
                rows = [request(0), response(1, identity, fields("old"), 3), request(2),
                        response(3, identity, fields("new"), 5),
                        response(4, identity, fields("old"), 7, "end_turn")]
                source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
                output = Path(temp) / "run.json"
                subprocess.run([sys.executable, SCRIPTS / "extract.py", source, "--home", temp,
                                "--no-git-identity", "-o", output], check=True, capture_output=True)
                report = json.loads(output.read_text(encoding="utf-8"))
                listing = subprocess.check_output(
                    [sys.executable, SCRIPTS / "sessions.py", "--agent", "claude", "--json"],
                    env={**os.environ, "HOME": temp, "CLAUDE_CONFIG_DIR": str(root)})
                self.assertEqual([(s["turn"], s["output"]) for s in report["steps"]], [(1, 7), (2, 5)])
                self.assertEqual(report["status"], "unfinished")
                self.assertFalse(json.loads(listing)[0]["finished"])

    def test_null_assistant_text_does_not_discard_other_blocks(self):
        rows = [
            {"type": "user", "timestamp": "2026-01-01T00:00:00Z",
             "message": {"content": "First request"}},
            {"type": "assistant", "timestamp": "2026-01-01T00:00:01Z",
             "message": {"model": "claude-sonnet-4-5", "usage": {"output_tokens": 4},
                         "content": [{"type": "text", "text": None},
                                     {"type": "text", "text": "  "},
                                     {"type": "text", "text": "Keep this answer"}]}},
        ]
        with tempfile.TemporaryDirectory() as temp:
            source, output = (Path(temp) / name for name in ("claude.jsonl", "run.json"))
            source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result = subprocess.run([sys.executable, SCRIPTS / "extract.py", source, "--home", temp,
                                     "--no-git-identity", "-o", output], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            step, = json.loads(output.read_text(encoding="utf-8"))["steps"]
        self.assertEqual(step["messages"], ["Keep this answer"])
        self.assertEqual(step["output"], 4)

    def test_null_usage_counters_are_unmeasured(self):
        rows = [
            {"type": "user", "timestamp": "2026-01-01T00:00:00Z",
             "message": {"content": "First request"}},
            {"type": "assistant", "timestamp": "2026-01-01T00:00:01Z",
             "message": {"model": "claude-sonnet-4-5",
                         "usage": {"input_tokens": None, "output_tokens": 4}}},
            {"type": "assistant", "timestamp": "2026-01-01T00:00:02Z",
             "message": {"model": "claude-sonnet-4-5",
                         "usage": {"input_tokens": 0, "output_tokens": 0}}},
        ]
        with tempfile.TemporaryDirectory() as temp:
            source, output = (Path(temp) / name for name in ("Claude.jsonl", "run.json"))
            source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result = subprocess.run([sys.executable, SCRIPTS / "extract.py", source, "--home", temp,
                                     "--no-git-identity", "-o", output], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            first, second = json.loads(output.read_text(encoding="utf-8"))["steps"]
        self.assertEqual(first["output"], 4)
        self.assertIsNone(first["cost_usd"])
        self.assertEqual(second["cost_usd"], 0)
