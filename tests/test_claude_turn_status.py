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
        def calls(*ids):
            return [{"type": "tool_use", "id": i, "name": "Read", "input": {"file_path": "demo"}} for i in ids]

        def results(*ids):
            return [{"type": "tool_result", "tool_use_id": i, "content": "ok"} for i in ids]

        old["message"]["content"] += calls("old-a", "old-b", "reused")
        new["message"]["content"] += calls("current", "reused")
        prefix = [request(0, "First request"), old, request(2, "Second request")]
        meta = {**request(6, "Client metadata"), "isMeta": True}
        recap = {**request(7, "Conversation recap"), "isCompactSummary": True}
        cases = [
            ("delayed earlier tool result", [new_final, request(6, results("old-a"))], True),
            ("several earlier tool results", [new_final, request(6, results("old-a", "old-b")),
                                             request(7, results("old-a"))], True),
            ("delayed result cannot finish an open request", [new, request(6, results("old-b"))], False),
            ("unattributed result stays pending", [new_final, request(6, results("unknown"))], False),
            ("missing result id stays pending", [new_final, request(6, results(None))], False),
            ("mixed turn results stay pending", [new, new_final, request(6, results("old-a", "current"))], False),
            ("reused tool id stays pending", [new, new_final, request(6, results("reused"))], False),
            ("result with user text stays pending", [new_final, request(6, [
                *results("old-a"), {"type": "text", "text": "One more thing"}])], False),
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

    def test_picker_keeps_result_pending_when_its_call_is_outside_the_tail(self):
        old = answer(1, "old", "Earlier response", 2)
        old["message"]["content"].append(
            {"type": "tool_use", "id": "old-tool", "name": "Read", "input": {"file_path": "demo"}})
        rows = [
            request(0, "First request"), old,
            {"type": "system", "content": "x" * 130_000},
            request(2, "Second request"), answer(3, "new", "Done", 4, stop_reason="end_turn"),
            request(4, [{"type": "tool_result", "tool_use_id": "old-tool", "content": "ok"}]),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "profile/projects/sample/session.jsonl"
            path.parent.mkdir(parents=True)
            path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            proc, report, _ = extract(path, tmp)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(report["status"], "finished")
            listing = subprocess.run(
                [sys.executable, SCRIPTS / "sessions.py", "--agent", "claude", "--json"],
                capture_output=True, text=True, check=True,
                env={**os.environ, "HOME": tmp, "CLAUDE_CONFIG_DIR": str(Path(tmp) / "profile")})
            picked, = json.loads(listing.stdout)
            self.assertFalse(picked["finished"])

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
