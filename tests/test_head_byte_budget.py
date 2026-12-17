"""Byte budgets apply to the prefix, not just successfully decoded rows."""
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"
sys.path.insert(0, str(SCRIPTS))
from sessions import head_lines


class PositionStream(io.BytesIO):
    def close(self):
        self.final_position = self.tell()
        super().close()


class HeadBudget(unittest.TestCase):
    def read(self, raw, limit, **kwargs):
        stream = PositionStream(raw)
        with patch("sessions.open", return_value=stream):
            rows = head_lines("authored.jsonl", limit=limit, **kwargs)
        return rows, stream.final_position

    def test_invalid_lines_cannot_extend_the_byte_budget(self):
        rows, position = self.read(b"\n" * 512 + b'{"too_late":true}\n', 64)
        self.assertEqual(rows, [])
        self.assertLessEqual(position, 65)

    def test_large_crossing_record_does_not_get_parsed_or_read_whole(self):
        rows, position = self.read(b'{"text":"' + b'x' * 1024 + b'"}\n', 32)
        self.assertEqual(rows, [])
        self.assertLessEqual(position, 33)

    def test_complete_eof_and_stop_callbacks(self):
        self.assertEqual(self.read(b'{}', 2), ([{}], 2))
        self.assertEqual(self.read(b'{}\n{"x":1}', 3), ([{}], 3))
        self.assertEqual(self.read(b'{}\n{"x":1}', 30, stop=lambda _: True), ([{}], 3))
