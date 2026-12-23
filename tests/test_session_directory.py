"""Session scope follows directory components, not similarly named projects."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"


class DirectorySelection(unittest.TestCase):
    def test_directory_components(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            logs = home / ".claude/projects/demo"
            logs.mkdir(parents=True)
            workspace = home / "work"
            main = workspace / "app"
            for label, folder in [("parent", main), ("child", main / "src"),
                                  ("peer", workspace / "app-mobile"), ("other", workspace / "apple")]:
                folder.mkdir(parents=True, exist_ok=True)
                row = {"type": "user", "cwd": str(folder), "message": {"content": label}}
                (logs / (label + ".jsonl")).write_text(json.dumps(row) + "\n", encoding="utf-8")

            def query(directory):
                proc = subprocess.run(
                    [sys.executable, SCRIPTS / "sessions.py", "--agent", "claude",
                     "--cwd", directory, "--json"],
                    capture_output=True, text=True, env={**os.environ, "HOME": tmp, "CLAUDE_CONFIG_DIR": ""}, check=True,
                )
                return sorted(item["prompt"] for item in json.loads(proc.stdout))

            self.assertEqual(query(main), ["child", "parent"])
            self.assertEqual(query("~/work/app/"), ["child", "parent"])
            self.assertEqual(query(main / "src"), ["child"])
            self.assertEqual(query(workspace), ["child", "other", "parent", "peer"])


if __name__ == "__main__":
    unittest.main()
