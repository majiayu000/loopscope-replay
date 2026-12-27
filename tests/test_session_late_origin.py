"""A late Codex origin record still controls which sessions the picker offers."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_pipeline import SCRIPTS


class SessionLateOrigin(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.logs = self.home / "sessions/2026/01/01"
        self.logs.mkdir(parents=True)

    def log(self, name, rows, mtime):
        path = self.logs / f"rollout-{name}.jsonl"
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        os.utime(path, (mtime, mtime))

    def pick(self, *args):
        proc = subprocess.run([sys.executable, SCRIPTS / "sessions.py", "--agent", "codex",
                               "--json", *args], env={**os.environ, "HOME": str(self.home),
                               "CODEX_HOME": str(self.home)}, capture_output=True, check=True)
        return json.loads(proc.stdout)

    def test_latest_automatic_run_does_not_displace_the_manual_session(self):
        context = {"type": "turn_context", "payload": {"turn_id": "a", "cwd": "/project"}}
        request = {"type": "event_msg", "payload": {"type": "user_message", "message": "Check the draft"}}
        closed = {"type": "event_msg", "payload": {"type": "task_complete", "turn_id": "a"}}
        human_meta = {"type": "session_meta", "payload": {"source": "cli", "cwd": "/project"}}
        self.log("manual", [human_meta, context, request, closed], 100)
        for source in ({"source": "exec"}, {"originator": "codex_exec"},
                       {"source": {"subagent": "review"}}):
            with self.subTest(source=source):
                late = {"type": "session_meta", "payload": {**source, "cwd": "/project",
                        "timestamp": "2026-01-01T00:00:00Z"}}
                self.log("worker", [context, request, late, closed], 200)
                selected, = self.pick("--limit", "1")
                self.assertEqual(Path(selected["path"]).name, "rollout-manual.jsonl")
                selected, = self.pick("--all", "--limit", "1")
                self.assertTrue(selected["automated"])
                self.assertEqual((Path(selected["path"]).name, selected["prompt"], selected["started"]),
                                 ("rollout-worker.jsonl", "Check the draft", late["payload"]["timestamp"]))

    def test_origin_lookahead_keeps_the_request_boundary_and_head_limit(self):
        request = {"type": "event_msg", "payload": {"type": "user_message", "message": "Original request"}}
        unrelated = {"type": "turn_context", "payload": {"turn_id": "b", "cwd": "/another-project"}}
        origin = {"type": "session_meta", "payload": {"source": "exec"}}
        self.log("near", [request, unrelated, origin], 200)
        self.log("far", [request, *([{"type": "annotation"}] * 399), origin], 100)
        near, far = self.pick("--all")
        self.assertTrue(near["automated"])
        self.assertIsNone(near["cwd"])
        self.assertEqual(near["prompt"], "Original request")
        self.assertFalse(far["automated"])  # Outside the picker's bounded head.
