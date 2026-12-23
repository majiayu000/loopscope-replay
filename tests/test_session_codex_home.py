"""Discover sessions in the active Codex home rather than a different profile."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"


class CodexHome(unittest.TestCase):
    def test_custom_home_is_authoritative(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)

            def write_session(root, label):
                path = root / "sessions/2026/01/01" / f"rollout-{label}.jsonl"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({
                    "type": "event_msg",
                    "payload": {"type": "user_message", "message": label},
                }) + "\n", encoding="utf-8")
                return path

            default_path = write_session(home / ".codex", "default")
            active_path = write_session(home / "isolated profile", "active")

            def query(configured):
                env = {**os.environ, "HOME": tmp}
                env.pop("CODEX_HOME", None)
                if configured is not None:
                    env["CODEX_HOME"] = configured
                proc = subprocess.run(
                    [sys.executable, SCRIPTS / "sessions.py", "--agent", "codex", "--json"],
                    env=env, cwd=home, capture_output=True, text=True,
                )
                return proc

            def rows(configured):
                proc = query(configured)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                return [(row["prompt"], row["path"]) for row in json.loads(proc.stdout)]

            self.assertEqual(rows(str(home / "isolated profile")), [("active", str(active_path.resolve()))])
            self.assertEqual(rows("isolated profile"), [("active", str(active_path.resolve()))])
            for invalid in (home / "missing profile", default_path):
                proc = query(str(invalid))
                self.assertEqual(proc.returncode, 2)
                self.assertIn("CODEX_HOME", proc.stderr)
                self.assertEqual(proc.stdout, "")
            self.assertEqual(rows(None), [("default", str(default_path))])
            self.assertEqual(rows(""), [("default", str(default_path))])


if __name__ == "__main__":
    unittest.main()
