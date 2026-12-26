"""An unsupported JSON nesting depth must not abort the recent-session listing."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts/sessions.py"


class SessionDecoderDepth(unittest.TestCase):
    def test_sessions_keep_valid_rows_around_decoder_depth_failure(self):
        deep = '{"type":"token_usage_record","unused":' + "[" * 2000 + "0" + "]" * 2000 + "}\n"
        # CPython 3.12 raised the C decoder depth budget. If this interpreter
        # can parse the fixture, it remains a legitimate usage record.
        try:
            json.loads(deep)
        except RecursionError:
            expected_calls = 1
        else:
            expected_calls = 2
        for agent in ("codex", "claude"):
            with tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp)
                if agent == "codex":
                    logfile = home / ".codex/sessions/2026/12/17/rollout-authored.jsonl"
                    rows = [
                        {"type": "session_meta", "payload": {"cwd": tmp}},
                        {"type": "event_msg", "payload": {"type": "user_message", "message": "authored"}},
                        {"type": "token_usage_record", "usage": {"input": 1}},
                        {"type": "event_msg", "payload": {"type": "task_complete"}},
                    ]
                else:
                    logfile = home / ".claude/projects/authored/log.jsonl"
                    rows = [
                        {"type": "user", "cwd": tmp, "message": {"content": "authored"}},
                        {"type": "assistant", "message": {"stop_reason": "end_turn"}},
                    ]
                logfile.parent.mkdir(parents=True)
                lines = [json.dumps(row) + "\n" for row in rows]
                env = {**os.environ, "HOME": tmp, "USERPROFILE": tmp,
                       "CLAUDE_CONFIG_DIR": "", "CODEX_HOME": ""}
                cmd = [sys.executable, SCRIPT, "--agent", agent, "--json"]
                for position in ("head", "tail", "middle"):
                    with self.subTest(agent=agent, position=position):
                        if position == "head":
                            raw = deep + "".join(lines)
                        elif position == "tail":
                            raw = "".join(lines) + deep
                        else:
                            # Move the problematic row outside the bounded tail;
                            # Codex still visits it in its full usage count.
                            raw = "".join(lines[:2]) + deep + "\n" * 120001 + "".join(lines[2:])
                            if agent == "claude":
                                raw += lines[-1]
                        logfile.write_text(raw, encoding="utf-8")
                        proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
                        self.assertEqual(proc.returncode, 0, proc.stderr)
                        result, = json.loads(proc.stdout)
                        self.assertEqual(result["prompt"], "authored")
                        self.assertEqual(result["status"], "finished")
                        if agent == "codex":
                            self.assertEqual(result["calls"], expected_calls)
