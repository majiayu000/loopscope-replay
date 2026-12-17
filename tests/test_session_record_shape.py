"""Session listing ignores JSON values that are not log records."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts/sessions.py"


class SessionRecordShape(unittest.TestCase):
    def test_head_and_tail_skip_non_object_json(self):
        for agent in ("codex", "claude"):
            with self.subTest(agent=agent), tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp)
                if agent == "codex":
                    logfile = home / ".codex/sessions/2026/12/17/rollout-authored.jsonl"
                    rows = [
                        None, [],
                        {"type": "session_meta", "payload": {"cwd": tmp}},
                        {"type": "event_msg", "payload": {"type": "user_message", "message": "authored"}},
                        {"type": "event_msg", "payload": {"type": "task_complete"}},
                        42, "end",
                    ]
                else:
                    logfile = home / ".claude/projects/authored/log.jsonl"
                    rows = [None, [],
                            {"type": "user", "cwd": tmp, "message": {"content": "authored"}},
                            {"type": "assistant", "message": {"stop_reason": "end_turn"}},
                            42, "end"]
                logfile.parent.mkdir(parents=True)
                logfile.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
                proc = subprocess.run([sys.executable, SCRIPT, "--agent", agent, "--json"],
                                      capture_output=True, text=True, env={**os.environ, "HOME": tmp})
                self.assertEqual(proc.returncode, 0, proc.stderr)
                result, = json.loads(proc.stdout)
                self.assertEqual(result["prompt"], "authored")
                self.assertEqual(result["status"], "finished")
