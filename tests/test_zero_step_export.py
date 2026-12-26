"""An interrupted request can be exported without inventing model calls."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import article, extract, run


class ZeroStepExport(unittest.TestCase):
    def test_request_aborted_before_a_call_uses_no_stages(self):
        events = [
            ("session_meta", {"originator": "codex-tui"}),
            ("event_msg", {"type": "task_started", "turn_id": "sample"}),
            ("event_msg", {"type": "user_message", "message": "Check the sample."}),
            ("event_msg", {"type": "turn_aborted", "turn_id": "sample"}),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = root / "authored.jsonl"
            session.write_text("\n".join(json.dumps({
                "type": kind, "timestamp": f"2026-01-01T00:00:0{i}Z", "payload": payload,
            }) for i, (kind, payload) in enumerate(events)), encoding="utf-8")
            result, data, report = extract(session, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(data["task"], "Check the sample.")
            self.assertEqual(data["steps"], [])
            story = article(title="Interrupted request", headline="The request was interrupted.",
                            summary={"task": data["task"], "result": "No calls were recorded."},
                            steps={}, phases=[])
            annotation = root / "article.json"
            annotation.write_text(json.dumps(story), encoding="utf-8")
            checked = run("check.py", report, annotation)
            self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
            page = root / "replay.html"
            built = run("build.py", report, annotation, "-o", page)
            self.assertEqual(built.returncode, 0, built.stderr)
            html = page.read_text(encoding="utf-8")
            self.assertIn("No calls were recorded.", html)
            self.assertNotIn('<button class="dot ', html)

            story["phases"] = [{"title": "Invented stage", "steps": [1, 1]}]
            annotation.write_text(json.dumps(story), encoding="utf-8")
            checked = run("check.py", report, annotation)
            self.assertNotEqual(checked.returncode, 0)
            self.assertIn("use no stages", checked.stdout)
