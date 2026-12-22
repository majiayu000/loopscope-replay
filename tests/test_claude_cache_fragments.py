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
