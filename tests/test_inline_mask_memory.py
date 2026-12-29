"""Offset-preserving masking needs only one joined output."""
import sys
import tracemalloc
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"))
from check import mask_inline_code


class MaskMemory(unittest.TestCase):
    def test_large_code_with_tail_uses_one_join(self):
        for prefix in ("a", "汉"):
            with self.subTest(prefix=prefix):
                text = prefix + "`" + "x" * 2_000_000 + "`" + " final 123"
                tracemalloc.start()
                try:
                    masked = mask_inline_code(text)
                    _, peak = tracemalloc.get_traced_memory()
                finally:
                    tracemalloc.stop()
                expected = prefix + " " * 2_000_002 + " final 123"
                self.assertEqual(masked, expected)
                print(f"mask scratch {ascii(prefix)}: {peak} bytes")
                # CJK output uses two bytes per character. The space
                # segment plus final output fit under 7 MB without a
                # second materialized copy of the long joined prefix.
                limit = 4_500_000 if prefix == "a" else 7_000_000
                self.assertLess(peak, limit)

    def test_code_span_offsets_and_literal_tail(self):
        for text, expected in (
            ("plain 123", "plain 123"),
            ("`a`", "   "),
            ("a``x`y``b", "a       b"),
            ("a`x`b`y`c", "a   b   c"),
            ("unfinished ``x", "unfinished ``x"),
            ("汉`12`字", "汉    字"),
        ):
            with self.subTest(text=text):
                self.assertEqual(mask_inline_code(text), expected)
