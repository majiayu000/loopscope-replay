"""An empty successor cannot establish recovery from a cache miss."""
import unittest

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
