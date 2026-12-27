"""A usage measurement may inherit an identified, still-open Codex turn."""
import json
from pathlib import Path
import tempfile
import unittest

from test_pipeline import FIX, extract


class CodexUsageTurn(unittest.TestCase):
    def export(self, rows):
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "authored.jsonl"
            session.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result, report, _ = extract(session, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            return report

    def rows(self):
        rows = [json.loads(line) for line in (FIX / "codex.jsonl").read_text(encoding="utf-8").splitlines()]
        for row in rows:
            p = row["payload"]
            if p.get("turn_id") == "t2":
                if row["type"] == "turn_context":
                    p["model"] = "gpt-6-luna"
                elif p.get("type") == "task_started":
                    p["model_context_window"] = 50000
        return rows

    def test_current_lifecycle_supplies_an_omitted_or_null_usage_id(self):
        baseline = self.export(self.rows())
        self.assertEqual([s["turn"] for s in baseline["steps"]], [1, 1, 1, 2])
        self.assertEqual(baseline["steps"][-1]["model"], "gpt-6-luna")
        self.assertEqual(baseline["steps"][-1]["window_pct"], 46.0)
        for null in (False, True):
            rows = self.rows()
            for row in rows:
                if row["type"] == "token_usage_record":
                    if null:
                        row["payload"]["turn_id"] = None
                    else:
                        del row["payload"]["turn_id"]
            with self.subTest(null=null):
                actual = self.export(rows)
                self.assertEqual([s["turn"] for s in actual["steps"]], [1, 1, 1, 2])
                self.assertEqual(actual, baseline)

    def test_explicit_id_wins_and_a_closed_turn_is_not_reused(self):
        rows = self.rows()
        last = next(r for r in rows if r["type"] == "token_usage_record" and r["payload"]["turn_id"] == "t2")
        last["payload"]["turn_id"] = "t1"  # Explicit late measurement during t2.
        rows.append({**last, "payload": {"usage": last["payload"]["usage"]}})
        report = self.export(rows)
        self.assertEqual([s["turn"] for s in report["steps"]], [1, 1, 1, 1, 2])
        self.assertEqual(report["steps"][-2]["model"], "gpt-5.6-sol")
        self.assertIsNone(report["derived"]["turns"][-1]["prompt"])
