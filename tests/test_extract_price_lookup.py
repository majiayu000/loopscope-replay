"""Normalize each model name once per replay without changing the report."""
import unittest
from unittest.mock import patch

from test_turn_scaling import extract, transcript


class ExtractPriceLookup(unittest.TestCase):
    def test_cost_passes_reuse_model_prices(self):
        model = "claude-sonnet-4-5-20260101"
        rows = transcript(160)
        for row in rows:
            if row["type"] == "assistant":
                row["message"]["model"] = model
                row["message"]["usage"]["input_tokens"] = 2000
        redactor = extract.Redactor("/repo", "/fictional/home")
        expected = extract.finish(extract.parse_claude(rows, redactor))
        with patch.object(extract, "price_for", wraps=extract.price_for) as lookup:
            actual = extract.finish(extract.parse_claude(rows, redactor))
        self.assertEqual(actual, expected)
        self.assertGreater(actual["derived"]["cost_usd"]["total"], 0)
        self.assertGreater(actual["derived"]["cache_extra_cost_usd"], 0)
        self.assertEqual(set(actual["prices"]), {model})
        self.assertLessEqual(lookup.call_count, 2)

    def test_unknown_model_still_omits_prices(self):
        replay = extract.finish(extract.parse_claude(transcript(2), extract.Redactor("/repo", "/fictional/home")))
        self.assertEqual(replay["prices"], {})
        self.assertNotIn("cost_usd", replay["derived"])
        self.assertTrue(all(step["cost_usd"] is None for step in replay["steps"]))
