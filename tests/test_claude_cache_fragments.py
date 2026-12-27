"""Resolve the cache-write breakdown across one Claude response's fragments."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import FIX, extract


class ClaudeCacheFragments(unittest.TestCase):
    def test_aggregate_and_hourly_detail_are_not_separate_writes(self):
        for detail_first in (False, True):
            for hourly, complete in ((4000, True), (4000, False), (3000, False), (0, False)):
                case = self.subTest(detail_first=detail_first, hourly=hourly, complete=complete)
                with case, tempfile.TemporaryDirectory() as tmp:
                    lines = (FIX / "claude.jsonl").read_text(encoding="utf-8").splitlines()
                    rows = [json.loads(line) for line in lines]
                    writes = [r["message"]["usage"] for r in rows if r.get("message", {}).get("id") == "m1"]
                    detail, aggregate = writes if detail_first else reversed(writes)
                    aggregate.pop("cache_creation")
                    if not complete:
                        detail.pop("cache_creation_input_tokens")
                        detail["cache_creation"] = {"ephemeral_1h_input_tokens": hourly}
                    session = Path(tmp) / "sample.jsonl"
                    session.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
                    result, replay, _ = extract(session, tmp)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    first = replay["steps"][0]
                    self.assertEqual((first["write_5m"], first["write_1h"]), (4000 - hourly, hourly))
                    self.assertEqual(first["input"], 14002)
                    self.assertEqual(replay["derived"]["tokens"]["cache_write"], 4800)
                    cost = (2 * 4 + 10000 * 0.2 + (4000 - hourly) * 5 + hourly * 8 + 300 * 20) / 1e6
                    self.assertAlmostEqual(first["cost_usd"], cost)

    def test_short_lived_detail_preserves_the_rest_of_the_aggregate(self):
        def export(folder, pieces):
            rows = [{"type": "assistant", "timestamp": "2026-01-01T00:00:01Z",
                     "message": {"id": "one-response", "model": "claude-sonnet-4-5",
                                 "usage": dict(input_tokens=100, output_tokens=10, **piece)}}
                    for piece in pieces]
            session = Path(folder) / "synthetic.jsonl"
            session.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result, replay, _ = extract(session, folder)
            self.assertEqual(result.returncode, 0, result.stderr)
            return replay

        aggregate = {"cache_creation_input_tokens": 4000}
        with tempfile.TemporaryDirectory() as tmp:
            for short in (0, 1000, 4000):
                with self.subTest(short=short):
                    hourly = 4000 - short
                    complete = {"ephemeral_5m_input_tokens": short, "ephemeral_1h_input_tokens": hourly}
                    expected = export(tmp, [dict(aggregate, cache_creation=complete)])
                    self.assertEqual(expected["derived"]["tokens"]["input"], 4100)
                    self.assertEqual(expected["derived"]["tokens"]["cache_write"], 4000)
                    self.assertAlmostEqual(expected["steps"][0]["cost_usd"],
                                           (100 * 3 + short * 3.75 + hourly * 6 + 10 * 15) / 1e6)
                    for detail in ({"ephemeral_5m_input_tokens": short},
                                   {"ephemeral_5m_input_tokens": short, "ephemeral_1h_input_tokens": None}):
                        split = {"cache_creation": detail}
                        for pieces in ([dict(aggregate, **split)], [aggregate, split], [split, aggregate]):
                            self.assertEqual(export(tmp, pieces), expected)
