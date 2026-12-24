"""Malformed pathname metadata should not abort the session picker."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts/sessions.py"


class InvalidCwd(unittest.TestCase):
    def test_invalid_pathname_metadata_fallback_and_filter(self):
        with tempfile.TemporaryDirectory() as home:
            wanted = str(Path(home) / "项目")
            codex = Path(home) / ".codex/sessions/2026/12/24"
            claude = Path(home) / ".claude/projects/project"
            codex.mkdir(parents=True)
            claude.mkdir(parents=True)
            cases = {"nul": "/tmp/bad\0path", "surrogate": "/tmp/bad\ud800",
                     "keep": wanted}
            for agent, root in (("codex", codex), ("claude", claude)):
                for name, cwd in cases.items():
                    for fallback in (False, True):
                        prefix = "rollout-" if agent == "codex" else ""
                        path = root / f"{prefix}{agent}-{name}-{int(fallback)}.jsonl"
                        if agent == "codex":
                            rows = [{"type": "session_meta", "payload": {"cwd": cwd}}]
                            if fallback:
                                rows.append({"type": "turn_context", "payload": {"cwd": wanted}})
                            rows.append({"type": "event_msg", "payload": {"type": "user_message", "message": "demo"}})
                        else:
                            rows = [{"type": "user", "cwd": cwd, "message": {"content": "demo"}}]
                            if fallback:
                                rows.append({"type": "assistant", "cwd": wanted})
                        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

            def sessions(*args):
                result = subprocess.run([sys.executable, SCRIPT, "--limit", "20", "--json", *args],
                                        env={**os.environ, "HOME": home, "CODEX_HOME": "", "CLAUDE_CONFIG_DIR": ""},
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                return {Path(row["path"]).stem: row["cwd"] for row in json.loads(result.stdout)}

            expected = {
                f"{prefix}{agent}-{name}-{int(fallback)}": wanted if name == "keep" or fallback else None
                for prefix, agent in (("rollout-", "codex"), ("", "claude"))
                for name in cases for fallback in (False, True)
            }
            with self.subTest(mode="unfiltered"):
                self.assertEqual(sessions(), expected)
            with self.subTest(mode="filtered"):
                self.assertEqual(sessions("--cwd", wanted),
                                 {key: val for key, val in expected.items() if val is not None})
