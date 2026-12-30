"""Raw Write previews should not materialize a second full file."""
import itertools
import sys
import tracemalloc
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"))
from edit_evidence import preview, write_edit


class Identity:
    def path(self, path):
        return path

    def clean(self, text, kind):
        return text


class WritePreviewMemory(unittest.TestCase):
    def test_exact_preview_and_lf_counts(self):
        separators = ("\n", "\r\n", "\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029")
        for sep, n, suffix in itertools.product(separators, (0, 1, 30, 34, 35, 60), ("", "end")):
            content = (("+" * 170 + "界" + sep) * n) + suffix
            expected = preview("\n".join("+" + line for line in content.splitlines()), 30, 4)
            result = write_edit(Identity(), "sample", content)
            self.assertEqual(result["diff"], expected)
            self.assertEqual(result["added"], content.count("\n") + int(bool(content) and not content.endswith("\n")))
            self.assertEqual(result["removed"], 0)

    def test_large_actual_write_preview_peak(self):
        content = ("a" * 1023 + "\n") * 4096
        tracemalloc.start()
        try:
            result = write_edit(Identity(), "sample", content)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(result["added"], 4096)
        self.assertIn("4062 lines omitted", result["diff"])
        print("write preview peak bytes:", peak)
        self.assertLess(peak, 6_000_000)

    def test_many_short_rows_have_bounded_peak(self):
        content = "ordinary row\n" * 400000
        tracemalloc.start()
        try:
            result = write_edit(Identity(), "sample", content)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(result["added"], 400000)
        self.assertIn("399966 lines omitted", result["diff"])
        self.assertLess(peak, 2_000_000)

    def test_crossing_rows_match_splitlines(self):
        for sep in ("\n", "\r", "\r\n", "\v", "\f", "\x1c", "\x1d", "\x1e",
                    "\x85", "\u2028", "\u2029"):
            for delta in (-2, -1, 0, 1, 2):
                prefix = ("row\n" * 40 + "x" * 65536)[:65536 + delta]
                for row in ("", "y" * 200000):
                    content = prefix + sep + row + sep + "end"
                    expected = preview("\n".join("+" + line for line in content.splitlines()), 30, 4)
                    self.assertEqual(write_edit(Identity(), "file", content)["diff"], expected)
