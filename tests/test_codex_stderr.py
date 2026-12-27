"""Recorded split command streams remain visible when no merged output exists."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import FIX, extract


class CodexStderr(unittest.TestCase):
    def export(self, **streams):
        rows = [json.loads(line) for line in (FIX / "codex.jsonl").read_text(encoding="utf-8").splitlines()]
        for row in rows:
            item = row["payload"].get("item", {})
            if item.get("type") == "CommandExecution":
                item.pop("aggregated_output")
                item.update(streams)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "session.jsonl"
            path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result, report, _ = extract(path, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
        return [cmd for step in report["steps"] for call in step["calls"] for cmd in call["commands"]]

    def test_failed_command_retains_stderr_and_hidden_command_only_its_size(self):
        error = "expected a row, got an empty record"
        for fields in ({"stderr": error}, {"aggregated_output": "", "stdout": "", "stderr": error}):
            with self.subTest(fields=fields):
                shown, hidden = self.export(**fields)
                self.assertEqual((shown["exit_code"], shown["output"], shown["output_chars"]),
                                 (101, error, len(error)))
                self.assertEqual((hidden["output"], hidden["output_chars"]), (None, len(error)))

    def test_distinct_streams_are_labelled_without_counting_labels_as_output(self):
        stdout, stderr = "Starting check", "Expected another row"
        shown, hidden = self.export(stdout=stdout, stderr=stderr)
        self.assertEqual((shown["output"], shown["output_chars"]),
                         (f"stdout:\n{stdout}\nstderr:\n{stderr}", len(stdout) + len(stderr)))
        self.assertEqual((hidden["output"], hidden["output_chars"]), (None, len(stdout) + len(stderr)))

    def test_aggregate_takes_priority_and_stdout_only_keeps_original_display(self):
        for fields, expected in (({"aggregated_output": "merged", "stdout": "out", "stderr": "err"}, "merged"),
                                 ({"stdout": "standard"}, "standard"), ({}, "")):
            with self.subTest(fields=fields):
                shown, hidden = self.export(**fields)
                self.assertEqual((shown["output"], shown["output_chars"]), (expected, len(expected)))
                self.assertEqual((hidden["output"], hidden["output_chars"]), (None, len(expected)))

    def test_each_split_stream_is_bounded_and_redacted(self):
        stdout = "\n".join(f"normal {i}" for i in range(100))
        stderr = "Alice Example failed\n" + "\n".join(f"error {i}" for i in range(99))
        shown, hidden = self.export(stdout=stdout, stderr=stderr)
        self.assertIn("stdout:\nnormal 0", shown["output"])
        self.assertIn("stderr:\n<redacted> failed", shown["output"])
        self.assertIn("normal 99", shown["output"])
        self.assertTrue(shown["output"].endswith("error 98"))
        self.assertNotIn("error 50", shown["output"])
        self.assertNotIn("Alice Example", shown["output"])
        self.assertLessEqual(len(shown["output"].splitlines()), 21)
        self.assertEqual((hidden["output"], hidden["output_chars"]), (None, len(stdout) + len(stderr)))
