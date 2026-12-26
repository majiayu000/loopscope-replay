"""An older Claude response cannot change the completion status of a newer request."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_claude_fragment_duration import answer, request
from test_pipeline import SCRIPTS, extract


class ClaudeTurnStatus(unittest.TestCase):
    def test_picker_and_replay_agree_on_the_latest_request(self):
        old = answer(1, "old", "Earlier response", 2)
        new = answer(3, "new", "Current response", 4)
        old_final = answer(4, "old", "Earlier response completed", 6, stop_reason="end_turn")
        new_final = answer(5, "new", "Current response completed", 7, stop_reason="end_turn")
        prefix = [request(0, "First request"), old, request(2, "Second request")]
        meta = {**request(6, "Client metadata"), "isMeta": True}
        recap = {**request(7, "Conversation recap"), "isCompactSummary": True}
        cases = [
            ("metadata after completion", [new_final, meta], True),
            ("compaction summary after completion", [new_final, recap], True),
            ("internal rows after an open response", [new, meta, recap], False),
            ("real request before a summary", [new_final, request(6, "Third request"), recap], False),
            ("unflagged user row after completion", [new_final, {**meta, "isMeta": False}], False),
            ("unanswered", [old_final], False),
            ("new response still open", [new, old_final], False),
            ("new response ends", [new, old_final, new_final], True),
            ("old nonterminal does not reopen the new response", [new_final, answer(6, "old", "Late note", 6)], True),
            ("tool result does not start a new request", [
                new, request(4, [{"type": "tool_result", "tool_use_id": "call", "content": "ok"}]),
                new_final], True),
            ("anonymous completion without contrary evidence", [
                {**new_final, "message": {**new_final["message"], "id": None}}], True),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "profile"
            path = config / "projects" / "sample" / "session.jsonl"
            path.parent.mkdir(parents=True)
            for label, suffix, finished in cases:
                with self.subTest(label=label):
                    path.write_text("\n".join(map(json.dumps, prefix + suffix)), encoding="utf-8")
                    proc, report, _ = extract(path, tmp)
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    listing = subprocess.run(
                        [sys.executable, SCRIPTS / "sessions.py", "--agent", "claude", "--json"],
                        capture_output=True, text=True,
                        env={**os.environ, "HOME": tmp, "CLAUDE_CONFIG_DIR": str(config)},
                    )
                    self.assertEqual(listing.returncode, 0, listing.stderr)
                    picked, = json.loads(listing.stdout)
                    self.assertEqual(
                        (report["status"], picked["finished"], picked["status"]),
                        ("finished", True, "finished") if finished else ("unfinished", False, "running"),
                    )

    def test_request_and_uuid_fallbacks_identify_the_original_response(self):
        for key in ("requestId", "uuid"):
            with self.subTest(key=key), tempfile.TemporaryDirectory() as tmp:
                def fragment(second, **fields):
                    row = answer(second, None, "First response", 2, **fields)
                    return {**row, key: "original"}

                rows = [request(0, "First request"), fragment(1), request(2, "Second request"),
                        fragment(3, stop_reason="end_turn")]
                path = Path(tmp) / "sample.jsonl"
                path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
                proc, report, _ = extract(path, tmp)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(report["derived"]["steps"], 1)
                self.assertEqual(report["status"], "unfinished")
