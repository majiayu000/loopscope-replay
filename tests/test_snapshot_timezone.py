"""Identical timestamps should not depend on the exporter's timezone."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"


class PortableClock(unittest.TestCase):
    def test_portable_timeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "sample.jsonl"
            out = Path(tmp) / "run.json"
            records = [
                {"type": "user", "timestamp": "2026-01-01T23:59:58Z",
                 "message": {"content": "Read the guide."}},
                {"type": "assistant", "timestamp": "2026-01-02T00:00:01.500",
                 "message": {"id": "a", "model": "example", "content": [],
                             "usage": {"input_tokens": 12, "output_tokens": 3}}},
                {"type": "assistant", "timestamp": "2026-01-02T08:00:04+08:00",
                 "message": {"id": "b", "model": "example", "content": [],
                             "usage": {"input_tokens": 8, "output_tokens": 2},
                             "stop_reason": "end_turn"}},
            ]
            log.write_text("\n".join(map(json.dumps, records)), encoding="utf-8")

            def export(zone):
                subprocess.run([sys.executable, SCRIPTS / "extract.py", log, "-o", out,
                                "--no-git-identity"], check=True, capture_output=True,
                               env={**os.environ, "HOME": tmp, "TZ": zone})
                return out.read_bytes()

            data = export("UTC0")
            for zone in ("UTC-8", "EST5"):
                self.assertEqual(export(zone), data)
            run = json.loads(data)
            self.assertEqual(run["snapshot_at"], "2026-01-02T00:00+00:00")
            self.assertEqual([step["t"] for step in run["steps"]], [3.5, 6.0])
            self.assertEqual(run["derived"]["duration_s"], 6.0)


if __name__ == "__main__":
    unittest.main()
