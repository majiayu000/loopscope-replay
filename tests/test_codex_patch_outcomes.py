"""A completed Codex event can describe a declined or failed patch attempt."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_pipeline import FIX, article, extract, run


class CodexPatchOutcome(unittest.TestCase):
    def replay(self, status_fields):
        rows = [json.loads(line) for line in (FIX / "codex.jsonl").read_text(encoding="utf-8").splitlines()]
        item = next(row["payload"]["item"] for row in rows
                    if row["payload"].get("item", {}).get("type") == "FileChange")
        item.update(status_fields)
        with tempfile.TemporaryDirectory() as tmp:
            source, story, page = [Path(tmp) / name for name in ("session.jsonl", "article.json", "index.html")]
            source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            result, report, output = extract(source, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            story.write_text(json.dumps(article()), encoding="utf-8")
            result = run("build.py", output, story, "-o", page)
            self.assertEqual(result.returncode, 0, result.stderr)
            html = page.read_text(encoding="utf-8")
        recap = json.loads(re.search(r"const recap = (.+);", html).group(1))
        return report, html, [point["role"] for point in recap["points"]]

    def test_failed_and_declined_attempts_are_not_completed_edits(self):
        for status, label in (("failed", "failed"), ("declined", "declined"), ("unknown", "unconfirmed")):
            with self.subTest(status=status):
                report, html, roles = self.replay({"status": status})
                counts = report["derived"]
                self.assertEqual((counts["files_edited"], counts["lines_added"], counts["lines_removed"]), (0, 0, 0))
                call = report["steps"][1]["calls"][0]
                self.assertEqual(call["edits"], [])
                self.assertIn({"type": f"FileChange ({label})"}, call["other"])
                self.assertNotIn("1 file edited", html)
                self.assertNotIn("edit", roles)

    def test_completed_and_legacy_events_preserve_recorded_changes(self):
        for fields in ({"status": "completed"}, {}, {"status": None}):
            with self.subTest(fields=fields):
                report, html, roles = self.replay(fields)
                counts = report["derived"]
                self.assertEqual((counts["files_edited"], counts["lines_added"], counts["lines_removed"]), (1, 2, 1))
                self.assertEqual(report["steps"][1]["calls"][0]["edits"][0]["path"], "/repo/src/parser.rs")
                self.assertIn("1 file edited", html)
                self.assertIn("edit", roles)
