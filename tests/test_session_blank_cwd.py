"""Unset Codex cwd metadata must not match the caller's directory."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts/sessions.py"


class BlankCodexCwd(unittest.TestCase):
    def test_unknown_cwd_does_not_match_current_directory(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home) / ".codex/sessions/2026/12/21"
            root.mkdir(parents=True)
            valid = str(Path(home) / " project ")
            for name, cwd in (("empty", ""), ("blank", " \t "), ("valid", valid)):
                (root / f"rollout-{name}.jsonl").write_text(
                    json.dumps({"type": "session_meta", "payload": {"cwd": cwd}}) + "\n",
                    encoding="utf-8",
                )

            def listed(*args):
                result = subprocess.run(
                    [sys.executable, SCRIPT, "--agent", "codex", "--json", *args],
                    cwd=home, env={**os.environ, "HOME": home, "CODEX_HOME": ""}, capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                return {Path(r["path"]).stem: r["cwd"] for r in json.loads(result.stdout)}

            self.assertEqual(listed("--cwd", "."), {"rollout-valid": valid})
            self.assertEqual(listed(), {
                "rollout-valid": valid, "rollout-empty": None, "rollout-blank": None,
            })
