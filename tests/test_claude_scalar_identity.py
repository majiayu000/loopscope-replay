"""Non-text Claude response IDs must not merge unrelated responses."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_pipeline import SCRIPTS, extract


def request(second):
    return {"type": "user", "timestamp": f"2026-01-01T00:00:{second:02}Z",
            "message": {"content": f"Request {second}"}}


def answer(second, count, *, identity=None, stop=None, **fields):
    return {"type": "assistant", "timestamp": f"2026-01-01T00:00:{second:02}Z",
            "message": {"id": identity, "model": "fixture", "stop_reason": stop,
                        "usage": {"output_tokens": count}}, **fields}


class ClaudeScalarIdentity(unittest.TestCase):
    def assert_replay(self, rows, expected, finished):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "profile"
            source = root / "projects/demo/sample.jsonl"
            source.parent.mkdir(parents=True)
            source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            proc, report, _ = extract(source, tmp)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            listing = subprocess.check_output(
                [sys.executable, SCRIPTS / "sessions.py", "--agent", "claude", "--json"],
                env={**os.environ, "HOME": tmp, "CLAUDE_CONFIG_DIR": str(root)})
            self.assertEqual([(s["turn"], s["output"]) for s in report["steps"]], expected)
            self.assertEqual(report["derived"]["tokens"]["output"], sum(count for _, count in expected))
            self.assertEqual(report["status"], "finished" if finished else "unfinished")
            self.assertEqual(json.loads(listing)[0]["finished"], finished)

    def test_nontext_ids_fall_back_to_request_or_uuid(self):
        for scalar in (True, False, 1, 0, -7, 1.0, 0.0, 2.5):
            for fallback in ("requestId", "uuid"):
                with self.subTest(scalar=scalar, fallback=fallback):
                    def fragment(second, count, key, stop=None):
                        fields = {fallback: key}
                        if fallback == "uuid":
                            fields["requestId"] = scalar
                        return answer(second, count, identity=scalar, stop=stop, **fields)

                    self.assert_replay([
                        request(0), fragment(1, 3, "old"), request(2), fragment(3, 5, "new"),
                        fragment(4, 7, "old", "end_turn"),
                    ], [(1, 7), (2, 5)], False)

    def test_numeric_aliases_without_fallback_are_anonymous(self):
        for field in ("id", "requestId", "uuid"):
            with self.subTest(field=field):
                def fragment(second, count, value, stop=None):
                    if field == "id":
                        return answer(second, count, identity=value, stop=stop)
                    return answer(second, count, stop=stop, **{field: value})

                self.assert_replay([
                    request(0), fragment(1, 3, True), request(2), fragment(3, 5, 1),
                    fragment(4, 7, 1.0, "end_turn"),
                ], [(1, 3), (2, 5), (2, 7)], True)

    def test_numeric_looking_strings_are_opaque_ids(self):
        for key in ("1", "0", "True", " 1 "):
            with self.subTest(key=key):
                self.assert_replay([
                    request(0), answer(1, 3, identity=key, requestId="other"), request(2),
                    answer(3, 5, identity="new"), answer(4, 7, identity=key, stop="end_turn"),
                ], [(1, 7), (2, 5)], False)
