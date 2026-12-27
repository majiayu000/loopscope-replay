"""A successful Claude edit without hunk evidence has unknown line counts."""
import json
from pathlib import Path
import tempfile
import unittest

from test_pipeline import extract


class ClaudeEditLineEvidence(unittest.TestCase):
    def replay(self, actions):
        blocks, receipts = [], []
        for i, (name, detail) in enumerate(actions):
            path = "cell.ipynb" if name == "NotebookEdit" else f"file-{i}.txt"
            key = "notebook_path" if name == "NotebookEdit" else "file_path"
            blocks.append({"type": "tool_use", "id": str(i), "name": name, "input": {key: path}})
            receipt = {"type": "user", "timestamp": "2026-01-01T00:00:02Z",
                       "message": {"content": [{"type": "tool_result", "tool_use_id": str(i),
                                                "content": "Applied", "is_error": False}]}}
            if detail is not None:
                receipt["toolUseResult"] = detail
            receipts.append(receipt)
        rows = [{"type": "assistant", "timestamp": "2026-01-01T00:00:01Z",
                 "message": {"id": "reply", "content": blocks}}, *receipts]
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "synthetic.jsonl"
            source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result, report, _ = extract(source, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            return report["steps"][0]["calls"], report["derived"]

    def test_absent_or_empty_hunks_do_not_measure_zero(self):
        for name in ("Edit", "MultiEdit", "NotebookEdit"):
            for detail in (None, {}, {"structuredPatch": []}, {"structuredPatch": [{"lines": []}]}):
                with self.subTest(name=name, detail=detail):
                    calls, totals = self.replay([(name, detail)])
                    edit, = calls[0]["edits"]
                    self.assertEqual((edit["change"], edit["added"], edit["removed"], edit["diff"]),
                                     ("update", None, None, ""))
                    self.assertEqual((totals["files_edited"], totals["lines_added"], totals["lines_removed"]),
                                     (1, None, None))

    def test_mixed_session_keeps_measured_edits_without_publishing_partial_totals(self):
        measured = ("Edit", {"structuredPatch": [{"lines": ["-old", "+new", "+next"]}]})
        for actions in ([measured, ("Edit", {})], [("Edit", {}), measured]):
            with self.subTest(actions=actions):
                calls, totals = self.replay(actions)
                by_path = {edit["path"]: edit for call in calls for edit in call["edits"]}
                edit = by_path[f"file-{actions.index(measured)}.txt"]
                self.assertEqual((edit["added"], edit["removed"]), (2, 1))
                self.assertEqual((totals["files_edited"], totals["lines_added"], totals["lines_removed"]),
                                 (2, None, None))
