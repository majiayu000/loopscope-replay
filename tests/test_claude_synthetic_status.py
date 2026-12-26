"""Synthetic assistant diagnostics are not model completion evidence."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_claude_fragment_duration import answer, request
from test_pipeline import SCRIPTS, extract


class ClaudeSyntheticStatus(unittest.TestCase):
    def test_status_uses_actual_response_not_synthetic_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "profile"
            path = config / "projects" / "sample" / "session.jsonl"
            path.parent.mkdir(parents=True)
            for marker in ("model", "isApiErrorMessage"):
                for stop in (None, "end_turn"):
                    synthetic = answer(3, "diagnostic", "Synthetic diagnostic", 5,
                                       stop_reason=stop)
                    if marker == "model":
                        synthetic["message"]["model"] = "<synthetic>"
                    else:
                        synthetic["isApiErrorMessage"] = True
                    for kind, prefix, finished, steps in (
                        ("no actual response", [request(0, "Review")], False, 0),
                        ("actual open", [request(0, "Review"), answer(1, "actual", "In progress", 5)], False, 1),
                        ("actual finished", [request(0, "Review"),
                            answer(1, "actual", "Finished", 5, stop_reason="end_turn")], True, 1),
                    ):
                        with self.subTest(marker=marker, stop=stop, kind=kind):
                            path.write_text("\n".join(map(json.dumps, prefix + [synthetic])),
                                            encoding="utf-8")
                            proc, report, _ = extract(path, tmp)
                            self.assertEqual(proc.returncode, 0, proc.stderr)
                            listing = subprocess.run(
                                [sys.executable, SCRIPTS / "sessions.py", "--agent", "claude", "--json"],
                                capture_output=True, text=True,
                                env={**os.environ, "HOME": tmp, "CLAUDE_CONFIG_DIR": str(config)},
                            )
                            self.assertEqual(listing.returncode, 0, listing.stderr)
                            picked, = json.loads(listing.stdout)
                            self.assertEqual(report["derived"]["steps"], steps)
                            self.assertEqual((report["status"], picked["finished"], picked["status"]),
                                             ("finished", True, "finished") if finished
                                             else ("unfinished", False, "running"))

    def test_diagnostic_cannot_claim_response_id_before_real_response(self):
        for marker in ("model", "isApiErrorMessage"):
            with self.subTest(marker=marker), tempfile.TemporaryDirectory() as tmp:
                config = Path(tmp) / "profile"
                path = config / "projects" / "sample" / "session.jsonl"
                path.parent.mkdir(parents=True)
                diagnostic = answer(1, "shared", "Diagnostic", 0)
                if marker == "model":
                    diagnostic["message"]["model"] = "<synthetic>"
                else:
                    diagnostic["isApiErrorMessage"] = True
                records = [request(0, "Initial request"), diagnostic,
                           request(2, "New request"),
                           answer(3, "shared", "Completed", 1, stop_reason="end_turn")]
                path.write_text("\n".join(map(json.dumps, records)), encoding="utf-8")
                proc, report, _ = extract(path, tmp)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                listing = subprocess.run(
                    [sys.executable, SCRIPTS / "sessions.py", "--agent", "claude", "--json"],
                    capture_output=True, text=True,
                    env={**os.environ, "HOME": tmp, "CLAUDE_CONFIG_DIR": str(config)},
                )
                self.assertEqual(listing.returncode, 0, listing.stderr)
                picked, = json.loads(listing.stdout)
                self.assertEqual(report["derived"]["steps"], 1)
                self.assertEqual((report["status"], picked["finished"], picked["status"]),
                                 ("finished", True, "finished"))
