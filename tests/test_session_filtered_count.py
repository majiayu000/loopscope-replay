"""Filtered sessions do not need a full token-record scan."""
import builtins
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"


class SessionFilteredCount(unittest.TestCase):
    def test_scan_only_displayed_codex_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp) / ".codex/sessions/2026/01/01"
            logs.mkdir(parents=True)
            wanted = str(Path(tmp) / "wanted")
            counts = {}
            for name, cwd, stamp in [("excluded", tmp, 1_700_000_060),
                                     ("included", wanted, 1_700_000_000)]:
                path = logs / f"rollout-{name}.jsonl"
                records = [{"type": "session_meta", "payload": {"cwd": cwd}},
                           {"type": "event_msg", "payload": {"type": "user_message", "message": name}},
                           {"type": "token_usage_record"},
                           {"type": "annotation", "label": "token_usage_record"},
                           {"type": "event_msg", "payload": {"type": "token_usage_record"}}]
                path.write_text("".join(json.dumps(row) + "\n" for row in records) +
                                r'{"type":"token_usage_rec\u006frd"}' + "\n" +
                                '{"type":"token_usage_record"\n', encoding="utf-8")
                os.utime(path, (stamp, stamp))
                counts[path] = 0

            real_open = builtins.open

            def counted(path, *args, **kwargs):
                if path in counts:
                    counts[path] += 1
                return real_open(path, *args, **kwargs)

            output = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
            with patch.dict(os.environ, {"HOME": tmp, "CODEX_HOME": ""}), patch.object(builtins, "open", counted), \
                    patch.object(sys, "path", [str(SCRIPTS), *sys.path]), \
                    patch.object(sys, "argv", ["sessions.py", "--agent", "codex", "--cwd", wanted, "--json"]), \
                    contextlib.redirect_stdout(output):
                runpy.run_path(str(SCRIPTS / "sessions.py"), run_name="__main__")
            output.flush()
            rows = json.loads(output.buffer.getvalue())
            self.assertEqual([(row["prompt"], row["calls"]) for row in rows], [("included", 2)])
            self.assertEqual(counts, {logs / "rollout-excluded.jsonl": 2,
                                      logs / "rollout-included.jsonl": 3})
