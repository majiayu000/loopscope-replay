"""Empty rollout placeholders should not outrank actual sessions."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts/sessions.py"


class EmptySessionPlaceholder(unittest.TestCase):
    def test_newer_empty_files_do_not_consume_the_limit(self):
        with tempfile.TemporaryDirectory() as home:
            root = Path(home)
            codex = root / ".codex/sessions/2026/12/21"
            claude = root / ".claude/projects/demo"
            codex.mkdir(parents=True)
            claude.mkdir(parents=True)
            real = codex / "rollout-real.jsonl"
            real.write_text(json.dumps({"type": "session_meta", "payload": {"cwd": home}}) + "\n",
                            encoding="utf-8")
            os.utime(real, (100, 100))
            (codex / "rollout-empty.jsonl").touch()
            (claude / "empty.jsonl").touch()
            output = subprocess.check_output([sys.executable, SCRIPT, "--json", "--limit", "1"],
                                             env={**os.environ, "HOME": home, "CLAUDE_CONFIG_DIR": "", "CODEX_HOME": ""}, text=True)
            self.assertEqual([Path(row["path"]).name for row in json.loads(output)],
                             ["rollout-real.jsonl"])
