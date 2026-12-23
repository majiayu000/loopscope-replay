"""Discover Claude transcripts in its configured session-history directory."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts/sessions.py"


class ClaudeConfigDir(unittest.TestCase):
    def test_custom_profile_controls_session_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)

            def write_session(root, name, subagent=False):
                project = root / "projects/demo"
                if subagent:
                    project = project / "thread/subagents"
                project.mkdir(parents=True, exist_ok=True)
                path = project / f"{name}.jsonl"
                row = {"type": "user", "cwd": tmp, "message": {"content": name}}
                path.write_text(json.dumps(row) + "\n", encoding="utf-8")
                return path.resolve()

            default = write_session(home / ".claude", "default")
            active = write_session(home / "isolated profile", "active")
            side = write_session(home / "isolated profile", "worker", subagent=True)

            def query(configured, *flags, agent="claude"):
                env = {**os.environ, "HOME": tmp, "USERPROFILE": tmp, "CODEX_HOME": ""}
                env.pop("CLAUDE_CONFIG_DIR", None)
                if configured is not None:
                    env["CLAUDE_CONFIG_DIR"] = configured
                return subprocess.run(
                    [sys.executable, SCRIPT, "--agent", agent, "--json", *flags],
                    env=env, cwd=home, capture_output=True, text=True,
                )

            def rows(configured, *flags):
                proc = query(configured, *flags)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                return {Path(row["path"]).resolve(): row["automated"] for row in json.loads(proc.stdout)}

            for config in (str(home / "isolated profile"), "isolated profile"):
                self.assertEqual(rows(config), {active: False})
                self.assertEqual(rows(config, "--all"), {active: False, side: True})
            self.assertEqual(rows(None), {default: False})
            self.assertEqual(rows(""), {default: False})
            for invalid in (home / "missing", default):
                proc = query(str(invalid))
                self.assertEqual(proc.returncode, 2)
                self.assertIn("CLAUDE_CONFIG_DIR", proc.stderr)
                self.assertEqual(proc.stdout, "")
                # A Claude-only environment setting must not break a Codex-only query.
                codex = query(str(invalid), agent="codex")
                self.assertEqual(codex.returncode, 0, codex.stderr)
                self.assertEqual(json.loads(codex.stdout), [])


if __name__ == "__main__":
    unittest.main()
