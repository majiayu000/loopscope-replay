"""Text session listing labels a filesystem root rather than leaving it blank."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"


class RootDirectoryLabel(unittest.TestCase):
    def test_text_preserves_root_label_and_directory_basename(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp) / ".claude/projects/demo"
            logs.mkdir(parents=True)
            root = str(Path(tmp).anchor)
            for name, cwd in [("root-session", root), ("project-session", str(logs)),
                              ("unknown-session", None)]:
                event = {"type": "user", "cwd": cwd, "message": {"content": name}}
                (logs / (name + ".jsonl")).write_text(json.dumps(event) + "\n", encoding="utf-8")
            cmd = [sys.executable, SCRIPTS / "sessions.py", "--agent", "claude"]
            env = {**os.environ, "HOME": tmp, "CLAUDE_CONFIG_DIR": "", "USERPROFILE": tmp}
            result = subprocess.run(cmd, env=env, check=True, capture_output=True, text=True)
            rows = {line.split()[-1]: line.split()[-2] for line in result.stdout.splitlines()
                    if line and not line.startswith("    ")}
            self.assertEqual(rows, {"root-session": root, "project-session": "demo",
                                    "unknown-session": "?"})
            structured = subprocess.run(cmd + ["--json"], env=env, check=True,
                                        capture_output=True, text=True)
            self.assertEqual({r["prompt"]: r["cwd"] for r in json.loads(structured.stdout)},
                             {"root-session": root, "project-session": str(logs),
                              "unknown-session": None})
