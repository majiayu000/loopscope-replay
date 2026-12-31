"""A usage measurement may inherit an identified, still-open Codex turn."""
import json
from pathlib import Path
import tempfile
import unittest

from test_codex_turn_prompts import row, start, usage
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

    def test_model_context_inherits_turn_without_changing_price_or_cache_evidence(self):
        def switched_rows(model):
            rows = self.rows()
            for row in rows:
                payload = row["payload"]
                if payload.get("turn_id") == "t2":
                    if row["type"] == "turn_context":
                        payload["model"] = model
                    elif row["type"] == "token_usage_record":
                        payload["usage"]["cached_input_tokens"] = 0
            return rows

        for model in ("gpt-6-luna", "unpriced-fixture-model"):
            expected = self.export(switched_rows(model))
            step = expected["steps"][-1]
            self.assertEqual(step["model"], model)
            self.assertEqual(step["cache_event"]["type"], "model_switch")
            self.assertEqual(step["cost_usd"] is None, model == "unpriced-fixture-model")
            for null in (False, True):
                rows = switched_rows(model)
                ctx = next(r for r in rows if r["type"] == "turn_context" and r["payload"]["turn_id"] == "t2")
                if null:
                    ctx["payload"]["turn_id"] = None
                else:
                    del ctx["payload"]["turn_id"]
                with self.subTest(model=model, null=null):
                    self.assertEqual(self.export(rows), expected)

    def test_metadata_without_model_preserves_recorded_model(self):
        rows = self.rows()
        expected = self.export(rows)
        context = next(i for i, r in enumerate(rows)
                       if r["type"] == "turn_context" and r["payload"]["turn_id"] == "t2")
        for payload in ({}, {"turn_id": "t2", "model": None}):
            with self.subTest(payload=payload):
                followup = {**rows[context], "payload": payload}
                self.assertEqual(self.export(rows[:context + 1] + [followup] + rows[context + 1:]), expected)

    def test_context_after_terminal_does_not_overwrite_closed_turn_model(self):
        rows = self.rows()
        usage = next(r for r in rows if r["type"] == "token_usage_record" and r["payload"]["turn_id"] == "t2")
        rows.extend([{"type": "turn_context", "timestamp": usage["timestamp"],
                      "payload": {"model": "unpriced-fixture-model"}}, usage,
                     {**usage, "payload": {"usage": usage["payload"]["usage"]}}])
        report = self.export(rows)
        self.assertEqual([s["model"] for s in report["steps"][-2:]], ["gpt-6-luna", "unpriced-fixture-model"])

    def test_other_turn_model_does_not_price_a_missing_model(self):
        model = "gpt-6-astra"
        context = row("turn_context", turn_id="known", model=model)
        for events, models in (
            ([start("missing"), usage("missing"), start("known"), context, usage("known")],
             ["unknown", model]),
            ([start("missing"), start("known"), context, usage("known"), usage("missing")],
             [model, "unknown"]),
            ([start("known"), context, usage("known"), start("missing"), usage(None)],
             [model, "unknown"]),
        ):
            with self.subTest(models=models, events=events):
                report = self.export([row("session_meta"), *events])
                self.assertEqual([s["model"] for s in report["steps"]], models)
                self.assertEqual([s["cost_usd"] is not None for s in report["steps"]],
                                 [m == model for m in models])
                self.assertNotIn("cost_usd", report["derived"])

    def test_legacy_model_fallback_requires_an_observed_anonymous_context(self):
        model = "gpt-6-astra"
        report = self.export([row("session_meta"), usage("early"),
                              row("turn_context", model=model), usage("late")])
        self.assertEqual([s["model"] for s in report["steps"]], ["unknown", model])
        self.assertIsNone(report["steps"][0]["cost_usd"])
        self.assertIsNotNone(report["steps"][1]["cost_usd"])
        self.assertNotIn("cost_usd", report["derived"])

    def test_identified_boundaries_retire_the_previous_anonymous_model(self):
        legacy = "gpt-6-luna"
        known = "gpt-6-astra"
        boundaries = (
            ([start("known"), usage("known")], "unknown"),
            ([row("turn_context", turn_id="known", model=known), usage("known")], known),
            ([row("event_msg", type="user_message", turn_id="known", message="New request"),
              usage("known")], "unknown"),
        )
        for events, attributed in boundaries:
            with self.subTest(events=events):
                closing = row("event_msg", type="task_complete", turn_id="known")
                report = self.export([row("session_meta"), row("turn_context", model=legacy),
                                      usage(None), *events, closing, usage(None)])
                self.assertEqual([s["model"] for s in report["steps"]],
                                 [legacy, attributed, "unknown"])
                self.assertIsNone(report["steps"][-1]["cost_usd"])
                self.assertNotIn("cost_usd", report["derived"])

    def test_a_fresh_anonymous_context_after_an_identified_turn_prices_its_own_usage(self):
        legacy, known, fresh = "gpt-6-luna", "gpt-6-astra", "gpt-6.1-sol"
        report = self.export([row("session_meta"), row("turn_context", model=legacy),
                              usage(None), start("known"),
                              row("turn_context", turn_id="known", model=known),
                              usage("known"), row("event_msg", type="task_complete", turn_id="known"),
                              usage(None), row("turn_context", model=fresh),
                              usage(None), usage("known")])
        self.assertEqual([s["model"] for s in report["steps"]],
                         [legacy, known, "unknown", fresh, known])
        self.assertIsNone(report["steps"][2]["cost_usd"])
        self.assertIsNotNone(report["steps"][3]["cost_usd"])
        self.assertIsNotNone(report["steps"][4]["cost_usd"])
        self.assertNotIn("cost_usd", report["derived"])
