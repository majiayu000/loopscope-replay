"""An explicit Codex interruption is not a completed session in either CLI."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_pipeline import SCRIPTS, extract


class AbortedTurnStatus(unittest.TestCase):
    def test_latest_turn_owns_its_terminal_status(self):
        start, complete, abort = "task_started", "task_complete", "turn_aborted"
        # No usage or prompts are needed to record a turn's outcome.
        cases = [
            ("explicit interruption", [(start, "current"), (abort, "current")], "aborted"),
            ("legacy terminal", [(start, "current"), (abort, None)], "aborted"),
            ("terminal alone", [(abort, "current")], "aborted"),
            ("new turn remains open", [(start, "old"), (abort, "old"), (start, "new")], "unfinished"),
            ("later completion", [(start, "old"), (abort, "old"), (start, "new"), (complete, "new")], "finished"),
            ("stale completion", [(start, "new"), (abort, "new"), (complete, "old")], "aborted"),
            ("stale interruption", [(start, "new"), (complete, "new"), (abort, "old")], "finished"),
            ("later matching terminal", [(start, "new"), (abort, None), (complete, "new")], "finished"),
            ("later foreign terminal", [(start, "new"), (abort, None), (complete, "old")], "aborted"),
            ("unrelated interruption", [(start, "new"), (abort, "old")], "unfinished"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "profile"
            src = profile / "sessions/2000/01/01/rollout-fixture.jsonl"
            src.parent.mkdir(parents=True)
            for name, events, status in cases:
                with self.subTest(name=name):
                    rows = [{"timestamp": "2000-01-01T00:00:00Z", "type": "session_meta", "payload": {}}]
                    for i, (kind, turn) in enumerate(events, 1):
                        payload = {"type": kind}
                        if turn is not None:
                            payload["turn_id"] = turn
                        rows.append({"timestamp": f"2000-01-01T00:00:{i:02}Z",
                                     "type": "event_msg", "payload": payload})
                    src.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
                    os.utime(src, (946684800, 946684800))
                    result, report, _ = extract(src, tmp)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    listing = subprocess.run([sys.executable, SCRIPTS / "sessions.py", "--agent", "codex", "--json"],
                                             capture_output=True, check=True,
                                             env={**os.environ, "HOME": tmp, "CODEX_HOME": str(profile)})
                    picked, = json.loads(listing.stdout)
                    self.assertEqual((report["status"], picked["status"], picked["finished"]),
                                     (status, status, status == "finished"))
