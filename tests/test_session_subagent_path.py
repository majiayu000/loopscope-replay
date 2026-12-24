"""Only the nested Claude history layout marks a path as a subagent log."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts/sessions.py"


class ClaudeSubagentPath(unittest.TestCase):
    def test_ancestor_name_does_not_mark_interactive_sessions_as_subagents(self):
        with tempfile.TemporaryDirectory() as tmp:
            for profile in ("ordinary", "subagents/profile"):
                root = Path(tmp).resolve() / profile
                files = {
                    "demo/interactive.jsonl": False,
                    "subagents/project.jsonl": False,
                    "demo/thread/subagents/worker.jsonl": True,
                    "demo/side.jsonl": True,
                    "demo/sdk.jsonl": True,
                }
                for relative, automated in files.items():
                    log = root / "projects" / relative
                    log.parent.mkdir(parents=True, exist_ok=True)
                    row = {"type": "user", "cwd": tmp, "message": {"content": relative}}
                    if relative.endswith("/side.jsonl"):
                        row["isSidechain"] = True
                    if relative.endswith("/sdk.jsonl"):
                        row["entrypoint"] = "sdk-py"
                    log.write_text(json.dumps(row) + "\n", encoding="utf-8")

                def query(*flags):
                    output = subprocess.check_output(
                        [sys.executable, SCRIPT, "--agent", "claude", "--json", *flags],
                        env={**os.environ, "HOME": tmp, "CLAUDE_CONFIG_DIR": str(root)}, text=True,
                    )
                    return {Path(row["path"]).relative_to(root / "projects").as_posix(): row["automated"]
                            for row in json.loads(output)}

                with self.subTest(profile=profile, mode="default"):
                    self.assertEqual(query(), {name: False for name, auto in files.items() if not auto})
                with self.subTest(profile=profile, mode="all"):
                    self.assertEqual(query("--all"), files)
