"""Codex add/delete patch records carry literal file content, not a unified diff."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import FIX, extract


class CodexContentEdits(unittest.TestCase):
    def replay(self, changes, status="completed"):
        rows = [json.loads(line) for line in (FIX / "codex.jsonl").read_text(encoding="utf-8").splitlines()]
        item = next(row["payload"]["item"] for row in rows if row["payload"].get("item", {}).get("type") == "FileChange")
        item.update(status=status, changes=changes)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "changes.jsonl"
            source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result, report, _ = extract(source, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
        return report["steps"][1]["calls"][0]["edits"], report["derived"]

    def test_raw_content_and_legacy_diff_in_one_patch(self):
        edits, totals = self.replay({
            "new": {"type": "add", "content": "+++ header\r\n\u2028literal\n\n"},
            "old": {"type": "delete", "content": "discarded body\n--- trailer"},
            "empty": {"type": "delete", "content": ""},
            "updated": {"type": "update", "unified_diff": "@@\n-before\n+after"},
            "legacy": {"type": "add", "unified_diff": "@@\n+legacy"},
        })
        self.assertEqual([(e["change"], e["added"], e["removed"]) for e in edits],
                         [("add", 3, 0), ("delete", 0, 2), ("delete", 0, 0),
                          ("update", 1, 1), ("add", 1, 0)])
        self.assertEqual((totals["files_edited"], totals["lines_added"], totals["lines_removed"]), (5, 5, 3))
        self.assertEqual([e["diff"] for e in edits[:3]], ["", "", ""])
        self.assertIn("+legacy", edits[4]["diff"])

    def test_unsuccessful_raw_changes_do_not_contribute(self):
        for status in ("failed", "declined"):
            with self.subTest(status=status):
                edits, totals = self.replay({"new": {"type": "add", "content": "one\ntwo\n"}}, status)
                self.assertEqual(edits, [])
                self.assertEqual((totals["files_edited"], totals["lines_added"], totals["lines_removed"]), (0, 0, 0))
