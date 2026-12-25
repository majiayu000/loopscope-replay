"""A cache-miss cost total needs a price for each comparable miss."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import extract


class CacheMissCost(unittest.TestCase):
    def replay(self, calls):
        rows = []
        for second, (model, cached) in enumerate(calls, 1):
            rows.append({"type": "assistant", "timestamp": f"2026-01-01T00:00:{second:02}Z",
                         "message": {"id": str(second), "model": model,
                                     "usage": {"input_tokens": 4096 - cached,
                                               "cache_read_input_tokens": cached,
                                               "output_tokens": 8}}})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.jsonl"
            path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result, report, _ = extract(path, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            return report

    def test_unpriced_misses_never_become_zero_or_a_priced_subtotal(self):
        known, unknown = "claude-sonnet-4-5", "unlisted-model"
        for models, costs in (((unknown, unknown), [None]),
                              ((known, known, unknown), [0.0111, None]),
                              ((unknown, unknown, known), [None, 0.0111])):
            with self.subTest(models=models):
                report = self.replay([(model, 0) for model in models])
                events = [s["cache_event"] for s in report["steps"]]
                self.assertEqual(events[0]["type"], "cold_start")
                self.assertEqual([e["extra_cost_usd"] for e in events[1:]], costs)
                self.assertIsNone(report["derived"]["cache_extra_cost_usd"])

    def test_sum_unrounded_estimates_before_display_rounding(self):
        report = self.replay([("claude-sonnet-4-5", 0)] * 21)
        # Each of 20 comparable misses costs 4096 * (3.0 - 0.3) / 1M.
        displayed = [s["cache_event"]["extra_cost_usd"] for s in report["steps"]]
        self.assertEqual(displayed, [None] + [0.0111] * 20)
        self.assertEqual(report["derived"]["cache_extra_cost_usd"], 0.2212)

    def test_only_comparable_misses_need_prices(self):
        known, unknown = "claude-sonnet-4-5", "unlisted-model"
        for calls, total in (([(known, 0), (known, 0), (known, 0)], 0.0221),
                             ([(unknown, 0), (known, 0)], 0.0111),
                             ([(known, 0), (known, 0), (unknown, 4096)], 0.0111),
                             ([(unknown, 0), (unknown, 4096)], 0.0)):
            with self.subTest(calls=calls):
                report = self.replay(calls)
                self.assertEqual(report["derived"]["cache_extra_cost_usd"], total)
