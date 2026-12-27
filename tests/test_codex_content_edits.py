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

    def test_updates_preserve_move_destinations_without_counting_an_extra_edit(self):
        edits, totals = self.replay({
            "first": {"type": "update", "unified_diff": "", "move_path": "sub/../renamed.txt"},
            "second": {"type": "update", "unified_diff": "@@\n-old\n+new", "move_path": "/Users/alice/proj/新.txt"},
            "third": {"type": "update", "unified_diff": "", "move_path": None},
            "fourth": {"type": "update", "unified_diff": ""},
        })
        self.assertEqual([(e["path"], e.get("move_path")) for e in edits[:2]],
                         [("first", "renamed.txt"), ("second", "/repo/新.txt")])
        self.assertTrue(all("move_path" not in e for e in edits[2:]))
        self.assertEqual((totals["files_edited"], totals["lines_added"], totals["lines_removed"]), (4, 1, 1))

    def test_outside_destinations_are_hidden_and_rejected_moves_stay_absent(self):
        for target in ("../private.txt", "/Users/alice/proj-sibling/private.txt", "~/private.txt",
                       "file://remote/private.txt", "C:/private.txt"):
            change = {"old": {"type": "update", "unified_diff": "", "move_path": target}}
            with self.subTest(target=target):
                edits, _ = self.replay(change)
                self.assertIn("move_path", edits[0])
                self.assertIsNone(edits[0]["move_path"])
                self.assertNotIn("private.txt", json.dumps(edits))
                for status in ("failed", "declined"):
                    self.assertEqual(self.replay(change, status)[0], [])

    def counts(self, changes):
        edits, totals = self.replay(changes)
        return ({e["path"]: (e["added"], e["removed"]) for e in edits},
                (totals["files_edited"], totals["lines_added"], totals["lines_removed"]))

    def test_missing_content_keeps_only_the_side_known_from_the_action(self):
        measured = {"visible": {"type": "update", "unified_diff": "@@\n-old\n+new\n+another"}}
        for kind, pair, total in (("add", (None, 0), (2, None, 1)),
                                  ("delete", (0, None), (2, 2, None)),
                                  ("update", (None, None), (2, None, None))):
            for absent in ({}, {"content": None, "unified_diff": None}):
                partial = {"partial": {"type": kind, **absent}}
                for changes in (partial | measured, measured | partial):
                    with self.subTest(changes=changes):
                        self.assertEqual(self.counts(changes), ({"partial": pair, "visible": (2, 1)}, total))

    def test_explicit_empty_evidence_is_a_measured_zero(self):
        counts, total = self.counts({
            "new": {"type": "add", "content": ""},
            "old": {"type": "delete", "content": ""},
            "renamed": {"type": "update", "unified_diff": "", "move_path": "destination"},
            "empty": {"type": "add", "unified_diff": ""},
        })
        self.assertEqual(set(counts.values()), {(0, 0)})
        self.assertEqual(total, (4, 0, 0))

    def test_missing_move_diff_keeps_destination_without_asserting_zero_lines(self):
        edits, totals = self.replay({"before": {"type": "update", "move_path": "after"}})
        edit, = edits
        self.assertEqual((edit["path"], edit["move_path"], edit["diff"]), ("before", "after", ""))
        self.assertEqual((edit["added"], edit["removed"]), (None, None))
        self.assertEqual((totals["files_edited"], totals["lines_added"], totals["lines_removed"]),
                         (1, None, None))
