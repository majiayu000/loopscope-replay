"""Bound clipping work to the lines shown in a replay preview."""
import sys
import tracemalloc
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"
sys.path.insert(0, str(SCRIPTS))
from extract import Redactor, codex_command_output, preview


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

    def test_large_command_output_keeps_only_bounded_scratch(self):
        body = "   example terminal line 0123456\n" * 100000
        item = {"aggregated_output": body}
        redactor = Redactor("/project", "/fictional/home")
        tracemalloc.start()
        try:
            size, excerpt = codex_command_output(item, redactor, "echo result")
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(size, len(body))
        row = "   example terminal line 0123456"
        self.assertEqual(excerpt, "\n".join([row] * 14 + ["… 99980 lines omitted …"] + [row] * 6))
        self.assertLess(peak, 2_000_000)

    def test_chunk_edges_and_zero_tail_match_splitlines(self):
        for sep in ("\r\n", "\u2028"):
            for n in (65535, 65536, 65537):
                text = "x" * n + sep + ("next" + sep) * 8
                for head, tail in ((0, 0), (0, 2), (2, 0), (2, 2)):
                    lines = text.splitlines()
                    expected = ([s[:3] for s in lines[:head]]
                                + [f"… {len(lines) - head - tail} lines omitted …"]
                                + ([s[:3] for s in lines[-tail:]] if tail else []))
                    self.assertEqual(preview(text, head, tail, 3), "\n".join(expected))
