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


    def test_relative_recorded_directories_do_not_follow_the_reader(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            projects = [home / "first", home / "second"]
            for project in projects:
                (project / "src").mkdir(parents=True)
            cases = {"dot": ".", "relative": "src", "absolute": str(projects[0] / "src")}
            for agent in ("codex", "claude"):
                root = (home / ".codex/sessions/2000/01/01" if agent == "codex"
                        else home / ".claude/projects/example")
                root.mkdir(parents=True)
                for name, cwd in cases.items():
                    row = ({"type": "session_meta", "payload": {"cwd": cwd}} if agent == "codex"
                           else {"type": "user", "cwd": cwd, "message": {"content": "Example"}})
                    (root / f"rollout-{name}.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")

                def query(reader, *args):
                    p = subprocess.run([sys.executable, SCRIPTS / "sessions.py", "--agent", agent,
                                        "--json", *args], cwd=reader, capture_output=True, text=True,
                                       env={**os.environ, "HOME": tmp, "CODEX_HOME": "", "CLAUDE_CONFIG_DIR": ""},
                                       check=True)
                    return sorted(row["cwd"] for row in json.loads(p.stdout))

                with self.subTest(agent=agent):
                    self.assertEqual(query(projects[0], "--cwd", "."), [cases["absolute"]])
                    self.assertEqual(query(projects[1], "--cwd", "."), [])
                    self.assertEqual(query(projects[1]), sorted(cases.values()))


if __name__ == "__main__":
    unittest.main()
