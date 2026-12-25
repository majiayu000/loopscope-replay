"""A Claude SDK entrypoint is independent of the working-directory record."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"
sys.path.insert(0, str(SCRIPTS))
import extract
import sessions


class ClaudeSdkExport(unittest.TestCase):
    def test_picker_and_export_agree(self):
        cases = [
            ([{"cwd": "/demo"}, {"entrypoint": "sdk-py"}], True, "sdk-py"),
            ([{"entrypoint": "sdk-cli"}, {"cwd": "/demo"}], True, "sdk-cli"),
            ([{"entrypoint": "sdk-ts"}], True, "sdk-ts"),
            ([{"cwd": "/demo", "entrypoint": "sdk-py"}], True, "sdk-py"),
            ([{"cwd": "/demo", "entrypoint": "cli"}], False, "cli"),
            ([{"cwd": "/demo"}, {"isSidechain": True}], False, None),
            ([{"cwd": "/demo", "entrypoint": "cli"}, {"entrypoint": "sdk-py"}], True, "cli"),
            ([{"cwd": "/demo", "isSidechain": True}], True, None),
        ]
        for metadata, expected, originator in cases:
            with self.subTest(metadata=metadata):
                rows = metadata + [
                    {"type": "user", "timestamp": "2026-01-01T00:00:00Z",
                     "message": {"content": "Sort the fixture."}},
                    {"type": "assistant", "timestamp": "2026-01-01T00:00:01Z",
                     "message": {"id": "sample-1", "model": "fixture-model",
                                 "content": [{"type": "text", "text": "Done."}],
                                 "stop_reason": "end_turn"}},
                ]
                text = "".join(json.dumps(row) + "\n" for row in rows)
                data = text.encode("utf-8")
                # Exercise the picker parser and extractor CLI on identical JSONL bytes.
                # Both streams are isolated so a regression cannot discover real sessions.
                with patch("builtins.open", side_effect=lambda *a, **kw: io.BytesIO(data)), \
                     patch("os.path.getsize", return_value=len(data)):
                    picker = sessions.claude(Path("fixture.jsonl"))
                with tempfile.TemporaryDirectory() as tmp:
                    output = Path(tmp) / "out.json"
                    with patch.object(sys, "argv", ["extract.py", "fixture.jsonl", "-o", str(output),
                                                   "--home", "/demo-home", "--no-git-identity"]), \
                         patch("builtins.open", return_value=io.StringIO(text)), \
                         contextlib.redirect_stderr(io.StringIO()):
                        extract.main()
                    run = json.loads(output.read_text(encoding="utf-8"))
                self.assertIs(picker["automated"], expected)
                self.assertIs(run["automated"], expected)
                self.assertEqual(run["originator"], originator)
