"""The picker and exported run must agree on whether Codex ran unattended."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"


class ExecOrigin(unittest.TestCase):
    def test_picker_and_export_use_the_same_automation_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            logs = home / ".codex/sessions/2026/01/01"
            logs.mkdir(parents=True)
            env = {**os.environ, "HOME": tmp, "CODEX_HOME": ""}
            expected = {}
            for name, metadata, automated in [
                ("exec", {"source": "exec"}, True),
                ("legacy", {"originator": "codex_exec"}, True),
                ("child", {"source": {"subagent": "review"}}, True),
                ("atlas", {"source": {"custom": "atlas"}}, False),
                ("chatgpt", {"source": {"custom": "chatgpt"}, "thread_source": "user"}, False),
                ("host-child", {"source": {"custom": "atlas"}, "thread_source": "subagent"}, True),
                ("host-exec", {"source": {"custom": "chatgpt"}, "originator": "codex_exec"}, True),
                ("other-host", {"source": {"custom": "codex-cloud-agent"}}, True),
                ("interactive", {"source": "cli"}, False),
                ("unknown", {}, False),
            ]:
                log = logs / f"rollout-{name}.jsonl"
                row = {"type": "session_meta", "timestamp": "2026-01-01T00:00:00Z", "payload": metadata}
                log.write_text(json.dumps(row) + "\n", encoding="utf-8")
                expected[log.name] = automated

            def pick(*args):
                output = subprocess.check_output(
                    [sys.executable, SCRIPTS / "sessions.py", "--agent", "codex", "--json", *args], env=env)
                return {Path(item["path"]).name: item["automated"] for item in json.loads(output)}

            self.assertEqual(pick("--all"), expected)
            self.assertEqual(pick(), {k: v for k, v in expected.items() if not v})
            out = home / "run.json"
            for name, flag in expected.items():
                with self.subTest(name=name):
                    subprocess.run([sys.executable, SCRIPTS / "extract.py", logs / name,
                                    "--no-git-identity", "-o", out], env=env, check=True, capture_output=True)
                    self.assertIs(json.loads(out.read_bytes())["automated"], flag)
