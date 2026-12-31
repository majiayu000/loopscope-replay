"""Bound report serialization memory while preserving the JSON file bytes."""
import contextlib
import io
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import tracemalloc
import unittest
from unittest.mock import patch

from test_pipeline import SCRIPTS

sys.path.insert(0, str(SCRIPTS))
try:
    import extract
finally:
    sys.path.pop(0)


class ExtractSerializationMemory(unittest.TestCase):
    def test_cli_serializes_large_native_report_without_full_text_buffer(self):
        stamp = "2026-01-01T00:00:00Z"
        rows = [{"type": "session_meta", "timestamp": stamp, "payload": {}}]
        rows += [{"type": "token_usage_record", "timestamp": stamp,
                  "payload": {"turn_id": str(i // 3), "usage": {
                      "input_tokens": 3, "cached_input_tokens": 0,
                      "output_tokens": 1, "reasoning_output_tokens": 0,
                  }}} for i in range(6000)]
        report = extract.finish(extract.parse_codex(rows, extract.Redactor("/repo", "/fictional/home")))
        # Keep parsing outside the measurement to isolate the CLI's actual
        # report-writing path, and use the native report as its input.
        expected = json.dumps(report, ensure_ascii=False, indent=1).encode("utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "fixture.jsonl"
            output = Path(tmp) / "report.json"
            source.write_text(json.dumps(rows[0]), encoding="utf-8")
            argv = ["extract.py", str(source), "-o", str(output), "--repo", "/repo",
                    "--home", "/fictional/home", "--no-git-identity"]
            with patch.object(extract, "finish", return_value=report), \
                    patch.object(extract, "require_clean"), \
                    patch.object(sys, "argv", argv), contextlib.redirect_stderr(io.StringIO()):
                tracemalloc.start()
                try:
                    extract.main()
                    _, peak = tracemalloc.get_traced_memory()
                finally:
                    tracemalloc.stop()
            self.assertEqual(output.read_bytes(), expected)
            self.assertLess(peak, len(expected) // 2)


    def test_encoding_failure_preserves_prior_report_or_absent_destination(self):
        stamp = "2026-01-01T00:00:00Z"
        rows = [
            {"type": "user", "timestamp": stamp, "message": {"content": "Fixture"}},
            {"type": "assistant", "timestamp": stamp,
             "message": {"id": "m1", "model": "example", "stop_reason": "end_turn",
                         "usage": {"input_tokens": 3, "output_tokens": 1},
                         "content": [{"type": "text", "text": "fixture \ud800 remainder"}]}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "fixture.jsonl"
            source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            for existing in (False, True):
                with self.subTest(existing=existing):
                    output = Path(tmp) / f"report-{existing}.json"
                    if existing:
                        output.write_bytes(b"old fixture")
                        output.chmod(0o600)
                    proc = subprocess.run(
                        [sys.executable, str(SCRIPTS / "extract.py"), str(source),
                         "-o", str(output), "--repo", "/repo", "--home", "/fictional/home",
                         "--no-git-identity"], capture_output=True)
                    self.assertNotEqual(proc.returncode, 0)
                    self.assertIn(b"run.json: expected valid Unicode text", proc.stderr)
                    self.assertNotIn(b"Traceback", proc.stderr)
                    if existing:
                        self.assertEqual(output.read_bytes(), b"old fixture")
                        self.assertEqual(output.stat().st_mode & 0o777, 0o600)
                    else:
                        self.assertFalse(output.exists())

    def test_unicode_report_values_and_keys(self):
        from report_output import write_report
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "run.json"
            valid = {"nested": [{"名字": "café 😀"}, r"\ud800"]}
            write_report(valid, path)
            expected = path.read_bytes()
            self.assertEqual(json.loads(expected), valid)
            for invalid in ({"\ud800": "key"}, ["value \udfff"]):
                with self.subTest(invalid=invalid):
                    with self.assertRaisesRegex(SystemExit, "expected valid Unicode text"):
                        write_report({"nested": [invalid]}, path)
                    self.assertEqual(path.read_bytes(), expected)
