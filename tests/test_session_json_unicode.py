"""A malformed Unicode escape in a log must not abort the session listing."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts/sessions.py"


class SessionJsonUnicode(unittest.TestCase):
    def test_json_preserves_escaped_surrogate_and_valid_unicode(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            claude = home / ".claude/projects/demo"
            codex = home / ".codex/sessions/2026/12/01"
            claude.mkdir(parents=True)
            codex.mkdir(parents=True)
            prompt = "核对 café 😀 \ud800"
            stamp = "2026-12-01T00:00:00Z"
            records = [
                (claude / "odd.jsonl", [{"type": "user", "cwd": tmp, "timestamp": stamp,
                                          "message": {"content": prompt}}]),
                (claude / "normal.jsonl", [{"type": "user", "cwd": tmp, "timestamp": stamp,
                                             "message": {"content": "正常 😀"}}]),
                (codex / "rollout-odd.jsonl", [
                    {"type": "session_meta", "payload": {"cwd": tmp, "timestamp": stamp + "\udfff"}},
                    {"type": "event_msg", "payload": {"type": "user_message", "message": prompt}},
                ]),
            ]
            for path, rows in records:
                path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            env = {**os.environ, "HOME": tmp, "USERPROFILE": tmp,
                   "CLAUDE_CONFIG_DIR": "", "CODEX_HOME": "",
                   "LC_ALL": "C", "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0"}
            cmd = [sys.executable, SCRIPT, "--json"]
            result = subprocess.run(cmd, capture_output=True, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            decoded = result.stdout.decode("utf-8")
            rows = {Path(row["path"]).stem: row for row in json.loads(decoded)}
            self.assertEqual(rows["odd"]["prompt"], prompt)
            self.assertEqual(rows["rollout-odd"]["prompt"], prompt)
            self.assertEqual(rows["rollout-odd"]["started"], stamp + "\udfff")
            self.assertEqual(rows["normal"]["prompt"], "正常 😀")
            self.assertIn("正常 😀", decoded)
            self.assertIn(r"\ud800", decoded)
            self.assertIn(r"\udfff", decoded)
