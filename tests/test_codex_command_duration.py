"""Codex command runtimes distinguish missing measurements from recorded zero."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import FIX, extract


class CodexCommandDuration(unittest.TestCase):
    def check_durations(self, cases):
        # Reuse one command envelope from the public synthetic fixture.
        rows = [json.loads(line) for line in (FIX / "codex.jsonl").read_text(encoding="utf-8").splitlines()]
        index = next(i for i, row in enumerate(rows)
                     if row["payload"].get("item", {}).get("type") == "CommandExecution")
        source = rows[index]
        replacements = []
        for label, fields, _ in cases:
            item = {**source["payload"]["item"], "parsed_cmd": [{"type": "unknown", "cmd": label}]}
            item.pop("duration")
            item.update(fields)
            replacements.append({**source, "payload": {**source["payload"], "item": item}})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.jsonl"
            path.write_text("\n".join(map(json.dumps, rows[:index] + replacements + rows[index + 1:])),
                            encoding="utf-8")
            result, report, _ = extract(path, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
        commands = report["steps"][0]["calls"][0]["commands"]
        self.assertEqual([(c["cmd"], c["seconds"]) for c in commands],
                         [(label, expected) for label, _, expected in cases])

    def test_missing_and_recorded_times_are_distinct(self):
        self.check_durations([
            ("absent", {}, None),
            ("null", {"duration": None}, None),
            ("empty", {"duration": {}}, None),
            ("unrelated", {"duration": {"other": 1}}, None),
            ("zero", {"duration": {"secs": 0, "nanos": 0}}, 0.0),
            ("seconds-only", {"duration": {"secs": 2}}, 2.0),
            ("nanos-only", {"duration": {"nanos": 750000000}}, 0.75),
            ("both", {"duration": {"secs": 2, "nanos": 375000000}}, 2.38),
        ])

    def test_invalid_optional_duration_does_not_discard_commands(self):
        self.check_durations([
            ("text", {"duration": "unknown"}, None),
            ("null-component", {"duration": {"secs": None, "nanos": 0}}, None),
            ("boolean-component", {"duration": {"secs": True}}, None),
            ("negative", {"duration": {"secs": -1}}, None),
            ("not-normalized", {"duration": {"nanos": 1000000000}}, None),
            ("huge", {"duration": {"secs": 10 ** 400}}, None),
            ("intact", {"duration": {"secs": 1}}, 1.0),
        ])
