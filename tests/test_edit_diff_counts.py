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

    def splitlines(self):
        self.calls += 1
        return super().splitlines()


class EditCounts(unittest.TestCase):
    def test_edit_summary_does_not_split_for_each_count(self):
        raw = CountedDiff("--- a/sample.txt\r\n+++ b/sample.txt\r\n"
                          "@@ -1,1 +1,2 @@\r\n-old\r\n+new\r\n+more\r\n context\r\n")
        actual = edit(Identity(), "sample.txt", "update", raw)
        self.assertEqual(actual, {
            "path": "sample.txt", "change": "update", "added": 2, "removed": 1,
            "diff": "--- a/sample.txt\n+++ b/sample.txt\n@@ -1,1 +1,2 @@\n-old\n+new\n+more\n context",
        })
        self.assertEqual(raw.calls, 2)  # one for counts, one for the bounded preview
