"""File URIs and literal POSIX paths must stay distinguishable in rename evidence."""
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"
sys.path.insert(0, str(SCRIPTS))
try:
    import extract
finally:
    sys.path.pop(0)


class FileUriMoves(unittest.TestCase):
    def destination(self, repo, target):
        item = {"id": "m", "type": "FileChange", "status": "completed",
                "changes": {"old.txt": {"type": "update", "unified_diff": "", "move_path": target}}}
        rows = [
            ("session_meta", {"cwd": repo}),
            ("response_item", {"type": "custom_tool_call", "name": "apply_patch", "call_id": "m"}),
            ("event_msg", {"type": "item_completed", "item": item}),
            ("token_usage_record", {"usage": {"input_tokens": 3, "cached_input_tokens": 0,
                                              "output_tokens": 1, "reasoning_output_tokens": 0}}),
        ]
        rows = [{"type": kind, "timestamp": "2026-01-01T00:00:00Z", "payload": payload}
                for kind, payload in rows]
        report = extract.finish(extract.parse_codex(rows, extract.Redactor(repo, "/fictional/home")))
        edit, = report["steps"][0]["calls"][0]["edits"]
        self.assertEqual((edit["path"], report["derived"]["files_edited"]), ("old.txt", 1))
        return edit["move_path"]

    def test_uri_and_literal_move_paths(self):
        for target, expected in (
            ("file:///studio/Report%20Draft.md", "/repo/Report Draft.md"),
            ("file:///studio/%E7%BA%AA%E8%A6%81.md", "/repo/纪要.md"),
            ("file:///studio/100%2520.txt", "/repo/100%20.txt"),
            ("file:///studio/Report+Draft.md", "/repo/Report+Draft.md"),
            ("file:///studio/draft%23two%3F.md", "/repo/draft#two?.md"),
            ("Report%20Draft.md", "Report%20Draft.md"),
            ("/studio/Report%20Draft.md", "/repo/Report%20Draft.md"),
            ("file:///other/Note.md", None),
            ("file://remote/Note.md", None),
            ("file:///studio/report.pdf#section", None),
            ("file:///studio/report.pdf?other", None),
            ("file:///studio/%ff.md", None),
            ("file:///studio/%00.md", None),
        ):
            with self.subTest(target=target):
                self.assertEqual(self.destination("/studio", target), expected)

    def test_directory_with_a_space(self):
        self.assertEqual(self.destination("/studio files", "file:///studio%20files/Report%20Draft.md"),
                         "/repo/Report Draft.md")

    def test_file_uri_percent_triplets_must_be_complete_hexadecimal(self):
        for suffix in ("%", "%2", "%2G", "%ZZ", "%４１", "%20%"):
            with self.subTest(suffix=suffix):
                self.assertIsNone(self.destination("/studio",
                                                   "file:///studio/Report" + suffix))

    def test_encoded_and_plain_literal_percent_names_remain_distinct(self):
        for target, expected in (
            ("file:///studio/Report%25", "/repo/Report%"),
            ("file:///studio/Report%252", "/repo/Report%2"),
            ("file:///studio/Report%252G", "/repo/Report%2G"),
            ("file:///studio/Report%25ZZ", "/repo/Report%ZZ"),
            ("file:///studio/Report%25%32%47", "/repo/Report%2G"),
            ("file:///studio/Report%2emd", "/repo/Report.md"),
            ("Report%", "Report%"),
            ("Report%2", "Report%2"),
            ("/studio/Report%2G", "/repo/Report%2G"),
            ("/studio/Report%ZZ", "/repo/Report%ZZ"),
        ):
            with self.subTest(target=target):
                self.assertEqual(self.destination("/studio", target), expected)
