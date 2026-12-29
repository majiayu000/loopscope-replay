"""Edit summaries need one line walk for both change counts."""
from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"
sys.path.insert(0, str(SCRIPTS))
from extract import edit


class Identity:
    def path(self, path):
        return path

    def clean(self, text, _kind):
        return text


class CountedDiff(str):
    calls = 0

    def split(self, sep=None, maxsplit=-1):
        self.calls += 1
        return super().split(sep, maxsplit)


class EditCounts(unittest.TestCase):
    def test_edit_summary_does_not_split_for_each_count(self):
        raw = CountedDiff("--- a/sample.txt\r\n+++ b/sample.txt\r\n"
                          "@@ -1,1 +1,2 @@\r\n-old\r\n+new\r\n+more\r\n context\r\n")
        actual = edit(Identity(), "sample.txt", "update", raw)
        self.assertEqual(actual, {
            "path": "sample.txt", "change": "update", "added": 2, "removed": 1,
            "diff": "--- a/sample.txt\n+++ b/sample.txt\n@@ -1,1 +1,2 @@\n-old\n+new\n+more\n context",
        })
        self.assertEqual(raw.calls, 1)  # counts and preview share one split

    def test_hunk_content_is_not_confused_with_file_headers(self):
        raw = ("--- a/sample.txt\n+++ b/sample.txt\n"
               "@@ -1,2 +1,2 @@\n--- old content\n+++ new content\n same\n")
        result = edit(Identity(), "sample.txt", "update", raw)
        self.assertEqual((result["added"], result["removed"]), (1, 1),
                         "hunk lines mistaken for file headers")

    def test_completed_hunk_does_not_count_the_next_file_headers(self):
        first = ("--- a/first\n+++ b/first\n@@ -1 +1 @@\n"
                 "--- old\n\\ No newline at end of file\n"
                 "+++ new\n\\ No newline at end of file\n")
        second = ("--- a/second\n+++ b/second\n@@ -2,0 +3,1 @@\n"
                  "+++ added\n@@ -4,1 +4,0 @@\n--- removed\n")
        for separator in ("", "diff --git a/second b/second\n"):
            with self.subTest(separator=separator):
                result = edit(Identity(), "sample.txt", "update", first + separator + second)
                self.assertEqual((result["added"], result["removed"]), (2, 2),
                                 "hunk transitions mistaken for file headers")

    def test_headerless_and_malformed_diffs_keep_approximate_counts(self):
        for raw in ("--- header\n+++ header\n+new\n-old\n",
                    "@@ invalid header\n--- header\n+++ header\n+new\n-old\n"):
            with self.subTest(raw=raw):
                result = edit(Identity(), "sample.txt", "update", raw)
                self.assertEqual((result["added"], result["removed"]), (1, 1))

    def test_hunk_embedded_line_separators_are_not_extra_changes(self):
        # Git's unified patch grammar uses LF, not Python's broader
        # splitlines() separators. These characters are legitimate payload.
        for sep in ("\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"):
            with self.subTest(sep=repr(sep)):
                raw = ("--- a/sample.txt\n+++ b/sample.txt\n@@ -1 +1 @@\n"
                       f"-old{sep}+still old\n+new{sep}-still new\n")
                actual = edit(Identity(), "sample.txt", "update", raw)
                self.assertEqual((actual["added"], actual["removed"]), (1, 1))
                self.assertEqual(actual["diff"], raw[:-1])
