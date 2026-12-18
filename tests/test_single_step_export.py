"""The documented offline CLI can publish an honest one-step replay."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import article, extract, run


class SingleStepExport(unittest.TestCase):
    def test_one_observed_call_needs_only_one_stage(self):
        events = [
            ("session_meta", {"originator": "codex-tui"}),
            ("event_msg", {"type": "task_started", "turn_id": "demo"}),
            ("response_item", {"type": "message", "role": "user", "content": [
                {"type": "input_text", "text": "Summarize the sample."},
            ]}),
            ("response_item", {"type": "message", "role": "assistant", "content": [
                {"type": "output_text", "text": "The sample is a short note."},
            ]}),
            ("token_usage_record", {"turn_id": "demo", "usage": {
                "input_tokens": 5, "cached_input_tokens": 0, "output_tokens": 3,
                "reasoning_output_tokens": 0,
            }}),
            ("event_msg", {"type": "task_complete", "turn_id": "demo"}),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / "synthetic.jsonl"
            session.write_text("\n".join(json.dumps({
                "type": kind, "timestamp": f"2026-01-01T00:00:{i:02}Z", "payload": payload,
            }) for i, (kind, payload) in enumerate(events)), encoding="utf-8")
            result, data, run_path = extract(session, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual([step["step"] for step in data["steps"]], [1])
            art = article(
                title="Read the sample",
                headline="The assistant summarized a note.",
                summary={"task": "Read the note.", "result": "The note was summarized."},
                phases=[{"title": "Read and summarize", "steps": [1, 1]}],
                steps={},
            )
            art_path = Path(tmp) / "article.json"
            art_path.write_text(json.dumps(art), encoding="utf-8")
            checked = run("check.py", run_path, art_path)
            self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
            out = Path(tmp) / "replay.html"
            built = run("build.py", run_path, art_path, "-o", out)
            self.assertEqual(built.returncode, 0, built.stderr)
            page = out.read_text(encoding="utf-8")
            self.assertEqual(page.count('<button class="dot '), 1)
            self.assertIn("<strong>Read and summarize</strong>", page)
            self.assertIn("The sample is a short note.", page)

    def test_multi_step_replays_still_require_two_stages(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, data, run_path = extract("codex.jsonl", tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertGreater(len(data["steps"]), 1)
            art_path = Path(tmp) / "article.json"
            art_path.write_text(json.dumps(article(phases=[
                {"title": "All steps", "steps": [1, len(data["steps"])]},
            ])), encoding="utf-8")
            checked = run("check.py", run_path, art_path)
            self.assertEqual(checked.returncode, 1, checked.stdout + checked.stderr)
            self.assertIn("group the steps into 2 to 6 stages", checked.stdout)
