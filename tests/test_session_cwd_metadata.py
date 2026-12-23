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
                                        env={**os.environ, "HOME": home, "CLAUDE_CONFIG_DIR": "", "CODEX_HOME": ""}, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                return result.stdout

            self.assertIn("rollout-unknown.jsonl", run())
            rows = json.loads(run("--json"))
            self.assertEqual({Path(r["path"]).stem: r["cwd"] for r in rows},
                             {"rollout-unknown": None, "unknown": None,
                              "rollout-known": wanted, "known": wanted})
            filtered = json.loads(run("--json", "--cwd", wanted))
            self.assertEqual({Path(r["path"]).stem for r in filtered}, {"rollout-known", "known"})

    def test_codex_picker_uses_turn_context_when_session_has_no_cwd(self):
        with tempfile.TemporaryDirectory() as home:
            wanted = str(Path(home) / "project")
            logs = Path(home) / ".codex/sessions/2026/12/21"
            logs.mkdir(parents=True)
            for name, cwd in (("fallback", " "), ("keep", wanted), ("unknown", None)):
                rows = [{"type": "session_meta", "payload": {"cwd": cwd}}]
                if name != "unknown":
                    rows.append({"type": "turn_context", "payload": {
                        "cwd": str(Path(home) / "other") if name == "keep" else wanted}})
                rows.append({"type": "event_msg", "payload": {"type": "user_message", "message": "demo"}})
                (logs / f"rollout-{name}.jsonl").write_text(
                    "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            result = subprocess.run([sys.executable, SCRIPT, "--agent", "codex", "--json", "--cwd", wanted],
                                    env={**os.environ, "HOME": home, "CLAUDE_CONFIG_DIR": "", "CODEX_HOME": ""}, capture_output=True, text=True, check=True)
            self.assertEqual({Path(r["path"]).stem: r["cwd"] for r in json.loads(result.stdout)},
                             {"rollout-fallback": wanted, "rollout-keep": wanted})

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
                                    env={**os.environ, "HOME": home, "CLAUDE_CONFIG_DIR": "", "CODEX_HOME": ""}, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual([(row["cwd"], row["prompt"]) for row in json.loads(result.stdout)],
                             [(wanted, "start")])

    def test_claude_uses_later_text_cwd_when_early_metadata_is_blank(self):
        with tempfile.TemporaryDirectory() as home:
            wanted = str(Path(home) / "project")
            log = Path(home) / ".claude/projects/project/session.jsonl"
            log.parent.mkdir(parents=True)
            rows = [
                {"type": "user", "cwd": " \t ", "message": {"content": "start"}},
                {"type": "assistant", "cwd": wanted},
            ]
            log.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            result = subprocess.run([sys.executable, SCRIPT, "--agent", "claude", "--json", "--cwd", wanted],
                                    env={**os.environ, "HOME": home, "CLAUDE_CONFIG_DIR": "", "CODEX_HOME": ""}, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual([(row["cwd"], row["prompt"]) for row in json.loads(result.stdout)],
                             [(wanted, "start")])

    def test_claude_start_timestamp_does_not_depend_on_cwd(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home) / ".claude/projects/project"
            root.mkdir(parents=True)
            started = "2026-12-20T08:00:00Z"
            later = "2026-12-20T08:03:00Z"
            first = {"type": "user", "timestamp": started, "message": {"content": "start"}}
            for name, rows in (
                ("no-cwd", [first]),
                ("late-cwd", [first, {"type": "assistant", "timestamp": later, "cwd": str(root)}]),
            ):
                (root / (name + ".jsonl")).write_text(
                    "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            result = subprocess.run([sys.executable, SCRIPT, "--agent", "claude", "--json"],
                                    env={**os.environ, "HOME": home, "CLAUDE_CONFIG_DIR": "", "CODEX_HOME": ""}, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual({Path(row["path"]).stem: row["started"] for row in json.loads(result.stdout)},
                             {"no-cwd": started, "late-cwd": started})
