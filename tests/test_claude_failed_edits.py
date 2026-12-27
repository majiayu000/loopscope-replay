"""Failed Claude file actions must not be counted as completed changes."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import extract


class FailedClaudeEdits(unittest.TestCase):
    def replay(self, name, failed, content="one\ntwo", patch=None, detail=None):
        target = {"notebook_path" if name == "NotebookEdit" else "file_path": "/Users/alice/proj/file.txt"}
        if name == "Write":
            target["content"] = content
        if patch is None and name != "Write":
            patch = [{"lines": ["-old", "+new"]}]
        rows = [
            {"type": "user", "cwd": "/Users/alice/proj", "timestamp": "2026-01-01T00:00:00Z",
             "message": {"role": "user", "content": "Update the file"}},
            {"type": "assistant", "timestamp": "2026-01-01T00:00:01Z",
             "message": {"id": "a", "model": "claude-opus-5-5", "content": [
                 {"type": "tool_use", "id": "call", "name": name, "input": target}
             ], "usage": {"input_tokens": 12, "output_tokens": 5}}},
            {"type": "user", "timestamp": "2026-01-01T00:00:02Z",
             "message": {"role": "user", "content": [
                 {"type": "tool_result", "tool_use_id": "call", "content": "denied" if failed else "ok",
                  "is_error": failed}
             ]}, "toolUseResult": {"structuredPatch": patch} if patch is not None else {}},
        ]
        if detail is not None:
            rows[-1]["toolUseResult"].update(detail)
        if failed is None:
            rows.pop()  # Interrupted replay: tool request recorded, but no result.
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "claude.jsonl"
            session.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result, data, _ = extract(session, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            return data

    def test_failed_actions_are_not_edits(self):
        for name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            with self.subTest(name=name):
                data = self.replay(name, True)
                counts = data["derived"]
                call = data["steps"][0]["calls"][0]
                self.assertEqual((counts["files_edited"], counts["lines_added"], counts["lines_removed"]), (0, 0, 0))
                self.assertEqual(call["tool"], name)
                self.assertEqual(call["edits"], [])
                self.assertEqual(call["other"], [{"type": name + " (failed)"}])

    def test_successful_actions_retain_actual_edits(self):
        for name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            with self.subTest(name=name):
                data = self.replay(name, False)
                counts = data["derived"]
                expected = (1, 2, 0) if name == "Write" else (1, 1, 1)
                self.assertEqual((counts["files_edited"], counts["lines_added"], counts["lines_removed"]), expected)
                self.assertEqual(data["steps"][0]["calls"][0]["other"], [])

    def test_unconfirmed_actions_are_not_completed_edits(self):
        for name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            with self.subTest(name=name):
                data = self.replay(name, None)
                counts = data["derived"]
                call = data["steps"][0]["calls"][0]
                self.assertEqual((counts["files_edited"], counts["lines_added"], counts["lines_removed"]), (0, 0, 0))
                self.assertEqual(call["tool"], name)
                self.assertEqual(call["edits"], [])
                self.assertEqual(call["other"], [{"type": name + " (unconfirmed)"}])

    def test_write_fallback_counts_content_lf_rows_not_diff_headers(self):
        cases = (
            ("", 0), ("\n", 1), ("a", 1), ("a\n", 1),
            ("a\n\n", 2), ("a\r\nb\r\n", 2),
            ("+++\ntitle = 'Example'\n+++\n", 3), ("++i\n", 1),
            *((f"before{sep}after\n", 1) for sep in
              ("\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029")),
        )
        for content, added in cases:
            with self.subTest(content=repr(content)):
                data = self.replay("Write", False, content)
                counts = data["derived"]
                edit = data["steps"][0]["calls"][0]["edits"][0]
                self.assertEqual((counts["files_edited"], counts["lines_added"], counts["lines_removed"]),
                                 (1, added, 0))
                self.assertEqual((edit["change"], edit["added"], edit["removed"]), ("create", added, 0))

    def test_write_structured_patch_takes_precedence_and_preview_is_redacted(self):
        data = self.replay("Write", False, "++i\n" * 55,
                           [{"lines": ["@@ -1 +1 @@", "-old", "+new"]}],
                           detail={"type": "create", "filePath": "/Users/alice/proj/file.txt",
                                   "content": "full body, not the recorded patch"})
        edit = data["steps"][0]["calls"][0]["edits"][0]
        self.assertEqual((edit["added"], edit["removed"]), (1, 1))
        content = "\n".join(["Alice Example"] + ["a" * 200] * 40 + ["last"])
        data = self.replay("Write", False, content)
        edit = data["steps"][0]["calls"][0]["edits"][0]
        self.assertEqual(edit["added"], 42)
        self.assertNotIn("Alice Example", edit["diff"])
        self.assertIn("lines omitted", edit["diff"])
        self.assertIn("+last", edit["diff"])
        self.assertLessEqual(max(map(len, edit["diff"].splitlines())), 160)

    def test_write_creation_uses_recorded_content_including_empty(self):
        proposed = "proposed one\nproposed two\nproposed three\n"
        detail = {"type": "create", "filePath": "/Users/alice/proj/file.txt", "userModified": True}
        for actual, added, preview in (("approved\n", 1, "+approved"), ("", 0, ""),
                                       ("Alice Example\n", 1, "+<redacted>")):
            with self.subTest(actual=actual):
                data = self.replay("Write", False, proposed, patch=[], detail={**detail, "content": actual})
                edit = data["steps"][0]["calls"][0]["edits"][0]
                self.assertEqual((edit["added"], edit["removed"], edit["diff"]), (added, 0, preview))
                self.assertEqual(data["derived"]["lines_added"], added)
                self.assertNotIn("proposed one", json.dumps(data))

    def test_write_overwrite_uses_result_kind_and_only_counts_recorded_changes(self):
        detail = {"type": "update", "filePath": "/Users/alice/proj/file.txt",
                  "originalFile": "old", "content": "new"}
        data = self.replay("Write", False, "proposed", patch=[{"lines": ["-old", "+new"]}], detail=detail)
        edit, = data["steps"][0]["calls"][0]["edits"]
        self.assertEqual((edit["change"], edit["added"], edit["removed"], edit["diff"]),
                         ("update", 1, 1, "-old\n+new"))

        # The producer may omit a diff for a large original or a diff timeout.
        for original in (None, "original"):
            with self.subTest(original=original):
                data = self.replay("Write", False, "proposed", patch=[], detail={**detail, "originalFile": original})
                edit, = data["steps"][0]["calls"][0]["edits"]
                self.assertEqual((edit["change"], edit["added"], edit["removed"], edit["diff"]),
                                 ("update", None, None, ""))
                derived = data["derived"]
                self.assertEqual((derived["files_edited"], derived["lines_added"], derived["lines_removed"]),
                                 (1, None, None))

    def test_write_identical_recorded_contents_are_not_an_edit(self):
        for content in ("", "kept line\n"):
            with self.subTest(content=content):
                detail = {"type": "update", "filePath": "/Users/alice/proj/file.txt",
                          "originalFile": content, "content": content}
                data = self.replay("Write", False, "different proposed content", patch=[], detail=detail)
                call = data["steps"][0]["calls"][0]
                self.assertEqual(call["edits"], [])
                self.assertEqual(call["other"], [{"type": "Write (unchanged)"}])
                derived = data["derived"]
                self.assertEqual((derived["files_edited"], derived["lines_added"], derived["lines_removed"]),
                                 (0, 0, 0))

    def test_write_creation_fallback_requires_matching_result_content(self):
        path = "/Users/alice/proj/file.txt"
        for detail in ({"type": "create", "filePath": path},
                       {"type": "create", "filePath": path, "content": None},
                       {"type": "create", "filePath": "/other.txt", "content": "unrelated"}):
            with self.subTest(detail=detail):
                data = self.replay("Write", False, "request", patch=[], detail=detail)
                self.assertEqual(data["steps"][0]["calls"][0]["edits"][0]["diff"], "+request")

    def test_structured_hunk_rows_that_look_like_file_headers_are_changes(self):
        patch = [{"lines": ["--- old", "+++ new", " context"]},
                 {"lines": ["---", "+++", "\\ No newline at end of file"]}]
        for name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            with self.subTest(name=name):
                data = self.replay(name, False, patch=patch)
                edit = data["steps"][0]["calls"][0]["edits"][0]
                self.assertEqual((edit["added"], edit["removed"]), (2, 2))
                self.assertEqual(edit["diff"], "\n".join(row for hunk in patch for row in hunk["lines"]))
                self.assertEqual((data["derived"]["lines_added"], data["derived"]["lines_removed"]), (2, 2))
