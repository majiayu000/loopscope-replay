"""Selecting the newest N sessions is deterministic even when timestamps tie."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"


class RecentSessions(unittest.TestCase):
    def test_exact_newest_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp) / ".claude/projects/demo"
            logs.mkdir(parents=True)
            epoch = 1_700_000_000_000_000_000
            for name, seconds in [("d", 0), ("c", 2), ("b", 2), ("a", 1)]:
                path = logs / (name + ".jsonl")
                event = {"type": "user", "cwd": str(logs), "message": {"content": name}}
                path.write_text(json.dumps(event) + "\n", encoding="utf-8")
                stamp = epoch + seconds * 1_000_000_000
                os.utime(path, ns=(stamp, stamp))

            def run(limit, as_json=True):
                return subprocess.run(
                    [sys.executable, SCRIPTS / "sessions.py", "--agent", "claude",
                     "--limit", str(limit), *(["--json"] if as_json else [])],
                    env={**os.environ, "HOME": tmp, "CLAUDE_CONFIG_DIR": ""}, capture_output=True, text=True,
                )

            for size in [0, 1, 2, 3, 8]:
                result = run(size)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual([r["prompt"] for r in json.loads(result.stdout)], list("bcad")[:size])
            self.assertEqual(run(0, False).stdout, "")
            invalid = run(-1)
            self.assertEqual(invalid.returncode, 2)
            self.assertIn("--limit", invalid.stderr)


if __name__ == "__main__":
    unittest.main()
