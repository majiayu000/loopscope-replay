"""Claude SDK picker classification is independent of cwd metadata."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts/sessions.py"


class ClaudeSdkPicker(unittest.TestCase):
    def test_sdk_entrypoint_on_separate_row_is_hidden_by_default(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home) / ".claude/projects/demo"
            root.mkdir(parents=True)
            for name, entrypoint in (("sdk", "sdk-py"), ("interactive", "cli")):
                rows = [{"cwd": home}, {"entrypoint": entrypoint}]
                if name == "interactive":
                    rows.append({"isSidechain": True})
                (root / f"{name}.jsonl").write_text(
                    "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
                )

            def sessions(*flags):
                output = subprocess.check_output(
                    [sys.executable, SCRIPT, "--agent", "claude", "--json", *flags],
                    env={**os.environ, "HOME": home, "CLAUDE_CONFIG_DIR": ""}, text=True,
                )
                return {Path(row["path"]).stem: row["automated"] for row in json.loads(output)}

            self.assertEqual(sessions(), {"interactive": False})
            self.assertEqual(sessions("--all"), {"interactive": False, "sdk": True})
