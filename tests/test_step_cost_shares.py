"""Step shares should use the estimate before rounding the displayed total."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import FIX, extract


class StepCostShares(unittest.TestCase):
    def test_equal_calls_keep_equal_shares_even_for_small_totals(self):
        # Four equal calls at the snapshot rates cost $0.000176 or $0.000040.
        for inputs, outputs, displayed in ((340, 20, 0.0002), (70, 6, 0.0), (0, 0, 0.0)):
            with self.subTest(inputs=inputs), tempfile.TemporaryDirectory() as tmp:
                rows = [json.loads(line) for line in (FIX / "codex.jsonl").read_text(encoding="utf-8").splitlines()]
                for row in rows:
                    if row["type"] == "turn_context":
                        row["payload"]["model"] = "gpt-6-luna"
                    elif row["type"] == "token_usage_record":
                        row["payload"]["usage"].update(input_tokens=inputs, output_tokens=outputs,
                                                       cached_input_tokens=0, reasoning_output_tokens=0)
                session = Path(tmp) / "sample.jsonl"
                session.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
                result, replay, _ = extract(session, tmp)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(replay["derived"]["cost_usd"]["total"], displayed)
                if inputs or outputs:
                    self.assertEqual([step.get("cost_pct") for step in replay["steps"]], [25.0] * 4)
                else:
                    self.assertTrue(all("cost_pct" not in step for step in replay["steps"]))
