"""Session ranking and display use one filesystem timestamp per log."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"


class SessionMtimeSnapshot(unittest.TestCase):
    def test_list_stat_once_per_discovered_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp) / ".claude/projects/demo"
            logs.mkdir(parents=True)
            samples = {}
            for name, stamp in [("older", 1_700_000_000), ("newer", 1_700_000_060)]:
                path = logs / (name + ".jsonl")
                path.write_text(json.dumps({"type": "user", "cwd": str(logs),
                                            "message": {"content": name}}) + "\n", encoding="utf-8")
                os.utime(path, (stamp, stamp))
                samples[str(path)] = stamp
            counts = dict.fromkeys(samples, 0)
            stat = Path.stat

            def counted(path, *args, **kwargs):
                if str(path) in counts:
                    counts[str(path)] += 1
                return stat(path, *args, **kwargs)

            output = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
            with patch.dict(os.environ, {"HOME": tmp, "CLAUDE_CONFIG_DIR": ""}), patch.object(Path, "stat", counted), \
                    patch.object(sys, "path", [str(SCRIPTS), *sys.path]), \
                    patch.object(sys, "argv", ["sessions.py", "--agent", "claude", "--json"]), \
                    contextlib.redirect_stdout(output):
                runpy.run_path(str(SCRIPTS / "sessions.py"), run_name="__main__")
            output.flush()
            rows = json.loads(output.buffer.getvalue())
            self.assertEqual([row["prompt"] for row in rows], ["newer", "older"])
            self.assertEqual([row["status"] for row in rows], ["unfinished", "unfinished"])
            self.assertEqual([row["last_write"] for row in rows],
                             [time.strftime("%m-%d %H:%M", time.localtime(samples[row["path"]])) for row in rows])
            self.assertEqual(list(counts.values()), [1, 1])
