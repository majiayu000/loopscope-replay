"""Only comparable successor measurements support cache recovery."""
import json
from pathlib import Path
import tempfile
import unittest

from test_pipeline import extract as export

from test_turn_scaling import extract


class CacheRecovery(unittest.TestCase):
    def test_only_a_measured_successor_can_confirm_recovery(self):
        for label, successor, expected_rate, recovered in (
            ("no successor", None, None, False),
            ("usage absent", {}, None, False),
            ("zero input", {"input_tokens": 0, "output_tokens": 1}, None, False),
            ("zero hits", {"input_tokens": 2048, "output_tokens": 1}, 0.0, False),
            ("below threshold", {"input_tokens": 201, "cache_read_input_tokens": 799,
                                 "output_tokens": 1}, 79.9, False),
            ("at threshold", {"input_tokens": 200, "cache_read_input_tokens": 800,
                              "output_tokens": 1}, 80.0, True),
        ):
            with self.subTest(label=label):
                usage = [{"input_tokens": 4096, "output_tokens": 1}] * 2
                if successor is not None:
                    usage.append(successor)
                rows = []
                for i, counts in enumerate(usage, 1):
                    message = {"id": str(i), "model": "claude-sonnet-4-5"}
                    if counts:
                        message["usage"] = counts
                    rows.append({"type": "assistant", "timestamp": f"2026-01-01T00:00:0{i}Z",
                                 "message": message})
                redactor = extract.Redactor("/repo", "/fictional/home")
                report = extract.finish(extract.parse_claude(rows, redactor))
                self.assertEqual(len(report["steps"]), len(usage))
                event = report["steps"][1]["cache_event"]
                self.assertEqual(event["type"], "server_miss")
                self.assertEqual(event["next_hit_pct"], expected_rate)
                self.assertIs(event["recovered_next"], recovered)

    def test_recovery_belongs_to_the_model_that_missed(self):
        # The next call's measured hit rate is meaningful even when it cannot
        # establish recovery for the call that missed.
        for current, successor, recovered in (
            ("fixture-a", "fixture-b", False), ("fixture-a", None, False),
            (None, "fixture-b", False), (None, None, False),
            ("unknown", "unknown", False), ("fixture-a", "fixture-a", True),
        ):
            with self.subTest(current=current, successor=successor), tempfile.TemporaryDirectory() as tmp:
                rows = []
                for i, (model, cached) in enumerate(((current, 0), (current, 0), (successor, 4096)), 1):
                    message = {"id": str(i), "usage": {"input_tokens": 4096 - cached,
                               "cache_read_input_tokens": cached, "output_tokens": 1}}
                    if model is not None:
                        message["model"] = model
                    rows.append({"type": "assistant", "timestamp": f"2026-01-01T00:00:0{i}Z",
                                 "message": message})
                log = Path(tmp) / "synthetic.jsonl"
                log.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
                result, run, _ = export(log, tmp)
                self.assertEqual(result.returncode, 0, result.stderr)
                event = run["steps"][1]["cache_event"]
                self.assertEqual(event["next_hit_pct"], 100.0)
                self.assertIs(event["recovered_next"], recovered)

    def test_missing_model_names_never_establish_a_switch_or_match(self):
        known = "claude-sonnet-4-5"
        for previous, current, relation, kind in (
            (known, None, None, "low_reuse"), (None, known, None, "low_reuse"),
            (None, None, None, "low_reuse"), ("unknown", known, None, "low_reuse"),
            ("unknown", "unknown", None, "low_reuse"), ("   ", known, None, "low_reuse"),
            (known, known, True, "server_miss"), ("unpriced-model", known, False, "model_switch"),
        ):
            with self.subTest(previous=previous, current=current), tempfile.TemporaryDirectory() as tmp:
                rows = []
                for i, model in enumerate((previous, current), 1):
                    msg = {"id": str(i), "usage": {"input_tokens": 4096, "output_tokens": 8}}
                    if model is not None:
                        msg["model"] = model
                    rows.append({"type": "assistant", "timestamp": f"2026-01-01T00:00:0{i}Z",
                                 "message": msg})
                source = Path(tmp) / "synthetic.jsonl"

                def replay():
                    source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
                    result, run, _ = export(source, tmp)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    return run

                report = replay()
                event = report["steps"][1]["cache_event"]
                self.assertIs(event["same_model"], relation)
                self.assertEqual(event["type"], kind)
                self.assertEqual(report["derived"]["cache_events"], {"cold_start": 1, kind: 1})
                self.assertEqual(event["expected_cached"], 4096)
                if relation is not None:
                    continue
                # A recorded gap or compaction still has independent evidence.
                rows[1]["timestamp"] = "2026-01-01T02:00:01Z"
                gap = replay()["steps"][1]["cache_event"]
                self.assertEqual(gap["type"], "long_gap")
                self.assertIsNone(gap["same_model"])
                rows.insert(1, {"type": "system", "subtype": "compact_boundary",
                                "timestamp": "2026-01-01T00:30:01Z"})
                compacted = replay()["steps"][1]["cache_event"]
                self.assertEqual(compacted["type"], "after_compaction")
                self.assertIsNone(compacted["same_model"])
