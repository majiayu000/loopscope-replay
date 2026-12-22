"""Bound clipping work to the lines shown in a replay preview."""
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"
sys.path.insert(0, str(SCRIPTS))
from extract import preview


class PreviewLineWork(unittest.TestCase):
    def test_only_visible_lines_are_clipped(self):
        clipped = []

        class Line(str):
            def __getitem__(self, key):
                clipped.append(self)
                return super().__getitem__(key)

        class Output(str):
            def splitlines(self):
                return [Line(line) for line in super().splitlines()]

        original = [f"{n:04d} payload" for n in range(1024)]
        text = Output("\r\n".join(original) + "\r\n")
        self.assertEqual(preview(text, head=2, tail=2, width=4),
                         "0000\n0001\n… 1020 lines omitted …\n1022\n1023")
        self.assertEqual(len(clipped), 4, "preview clipped omitted lines")
        self.assertEqual(preview("abc\r\ndef\u2028ghi", head=2, tail=1, width=2),
                         "ab\nde\ngh")
