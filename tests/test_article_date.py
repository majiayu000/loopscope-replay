"""The checker and renderer share the documented calendar-date contract."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import article, run


class ArticleDate(unittest.TestCase):
    def test_missing_invalid_and_valid_dates_in_both_clis(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report, story, page = (root / name for name in ("run.json", "article.json", "page.html"))
            report.write_text(json.dumps({"agent": "Demo", "synthetic": True,
                                          "steps": [{"step": i, "calls": []} for i in range(1, 5)]}),
                              encoding="utf-8")
            for date_fields in ({"date": None}, {"date": 20240229}, {"date": ""},
                                {"date": "2026-02-29"}, {"date": "20240229"},
                                {"date": "2024-W09-4"}, {"date": "4242 changes"}):
                with self.subTest(date_fields=date_fields):
                    data = article(steps={})
                    data.update(date_fields)
                    if data["date"] == "4242 changes":
                        data["footer"] = "4242 changes."
                    story.write_text(json.dumps(data), encoding="utf-8")
                    page.write_bytes(b"previous replay")
                    for result in (run("check.py", report, story), run("build.py", report, story, "-o", page)):
                        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                        self.assertIn("date: expected a calendar date in YYYY-MM-DD format", result.stderr)
                        self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(page.read_bytes(), b"previous replay")

            undated = article(steps={})
            del undated["date"]
            story.write_text(json.dumps(undated), encoding="utf-8")
            for result in (run("check.py", report, story), run("build.py", report, story, "-o", page)):
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            html = page.read_text(encoding="utf-8")
            self.assertNotIn('<meta name="date"', html)
            self.assertIn('<span>Demo</span><span class="demo">', html)

            story.write_text(json.dumps(article(date="2024-02-29", steps={})), encoding="utf-8")
            for result in (run("check.py", report, story), run("build.py", report, story, "-o", page)):
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            html = page.read_text(encoding="utf-8")
            self.assertIn('<meta name="date" content="2024-02-29">', html)
            self.assertIn("<span>2024-02-29</span>", html)
