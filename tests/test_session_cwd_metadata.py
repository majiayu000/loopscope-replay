"""A missing working directory should not hide other sessions."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts/sessions.py"


class SessionCwdMetadata(unittest.TestCase):
    def test_picker_handles_non_text_working_directories(self):
        with tempfile.TemporaryDirectory() as home:
            wanted = str(Path(home) / "project")
            codex = Path(home) / ".codex/sessions/2026/12/19"
            claude = Path(home) / ".claude/projects/project"
            codex.mkdir(parents=True)
            claude.mkdir(parents=True)
            for name, cwd in (("unknown", {"display": "project"}), ("known", wanted)):
                for path, row in (
                    (codex / f"rollout-{name}.jsonl", {"type": "session_meta", "payload": {"cwd": cwd}}),
                    (claude / f"{name}.jsonl", {"type": "user", "cwd": cwd, "message": {"content": name}}),
                ):
                    path.write_text(json.dumps(row) + "\n", encoding="utf-8")

            def run(*args):
                result = subprocess.run([sys.executable, SCRIPT, *args],
                                        env={**os.environ, "HOME": home}, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stdout

            self.assertIn("rollout-unknown.jsonl", run())
            rows = json.loads(run("--json"))
            self.assertEqual({Path(r["path"]).stem: r["cwd"] for r in rows},
                             {"rollout-unknown": None, "unknown": None,
                              "rollout-known": wanted, "known": wanted})
            filtered = json.loads(run("--json", "--cwd", wanted))
            self.assertEqual({Path(r["path"]).stem for r in filtered}, {"rollout-known", "known"})

    def test_claude_uses_later_text_cwd_when_early_metadata_is_not_text(self):
        with tempfile.TemporaryDirectory() as home:
            wanted = str(Path(home) / "project")
            log = Path(home) / ".claude/projects/project/session.jsonl"
            log.parent.mkdir(parents=True)
            rows = [
                {"type": "user", "cwd": {"display": "project"}, "message": {"content": "start"}},
                {"type": "assistant", "cwd": wanted},
            ]
            log.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            result = subprocess.run([sys.executable, SCRIPT, "--agent", "claude", "--json", "--cwd", wanted],
                                    env={**os.environ, "HOME": home}, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual([(row["cwd"], row["prompt"]) for row in json.loads(result.stdout)],
                             [(wanted, "start")])
