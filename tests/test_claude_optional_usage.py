"""Optional null Claude usage counters are handled like missing measurements."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_pipeline import SCRIPTS


class ClaudeOptionalUsage(unittest.TestCase):
    def test_optional_null_counters_keep_known_fragment_maxima(self):
        def row(second, identity, usage):
            return {"type": "assistant", "timestamp": f"2026-01-01T00:00:{second:02}Z",
                    "message": {"id": identity, "model": "claude-sonnet-4-5",
                                "usage": {"input_tokens": 3, "output_tokens": 4, **usage}}}

        # The first response's later fragment has null optional counters;
        # the next response supplies the total and hour portion but not the 5m split;
        # the third supplies the split but not the total.
        rows = [
            row(1, "fragmented", {
                "cache_read_input_tokens": 11, "cache_creation_input_tokens": 12,
                "cache_creation": {"ephemeral_1h_input_tokens": 7, "ephemeral_5m_input_tokens": 5},
                "output_tokens_details": {"thinking_tokens": 2},
            }),
            row(2, "fragmented", {
                "cache_read_input_tokens": None, "cache_creation_input_tokens": None,
                "cache_creation": {"ephemeral_1h_input_tokens": None, "ephemeral_5m_input_tokens": None},
                "output_tokens_details": {"thinking_tokens": None},
            }),
            row(3, "total-only", {
                "cache_read_input_tokens": None, "cache_creation_input_tokens": 13,
                "cache_creation": {"ephemeral_1h_input_tokens": 8, "ephemeral_5m_input_tokens": None},
                "output_tokens_details": {"thinking_tokens": None},
            }),
            row(4, "split-only", {
                "cache_creation_input_tokens": None,
                "cache_creation": {"ephemeral_1h_input_tokens": None, "ephemeral_5m_input_tokens": 6},
            }),
            # Explicit zero still wins over fallback to a nonzero total.
            row(5, "zero-split", {
                "cache_creation_input_tokens": 17,
                "cache_creation": {"ephemeral_1h_input_tokens": 0, "ephemeral_5m_input_tokens": 0},
            }),
        ]
        with tempfile.TemporaryDirectory() as temp:
            source, output, control = (Path(temp) / name for name in ("claude.jsonl", "run.json", "control.json"))
            source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            cmd = [sys.executable, SCRIPTS / "extract.py", source, "--home", temp, "--no-git-identity", "-o"]
            result = subprocess.run([*cmd, output], capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr.decode())

            def omit_nulls(value):
                if isinstance(value, dict):
                    return {k: omit_nulls(v) for k, v in value.items() if v is not None}
                return value

            source.write_text("\n".join(map(json.dumps, map(omit_nulls, rows))), encoding="utf-8")
            subprocess.run([*cmd, control], check=True, capture_output=True)
            self.assertEqual(output.read_bytes(), control.read_bytes())
            run = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual([(s["input"], s["cached"], s["write_5m"], s["write_1h"], s["reasoning"])
                          for s in run["steps"]], [(26, 11, 5, 7, 2), (16, 0, 5, 8, 0),
                                                  (9, 0, 6, 0, 0), (3, 0, 0, 0, 0)])
        self.assertEqual(run["derived"]["tokens"]["cache_write"], 31)
        self.assertTrue(all(s["cost_usd"] is not None for s in run["steps"]))
