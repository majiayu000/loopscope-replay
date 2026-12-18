"""Check normal appendix widget placement through the offline CLI."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import article, extract, run


class ArticleWidgets(unittest.TestCase):
    def cli(self, **sections):
        with tempfile.TemporaryDirectory() as tmp:
            result, _, run_path = extract("codex.jsonl", tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            art_path = Path(tmp) / "article.json"
            art_path.write_text(json.dumps(article(**sections)), encoding="utf-8")
            out = Path(tmp) / "replay.html"
            checked = run("check.py", run_path, art_path)
            built = run("build.py", run_path, art_path, "-o", out)
            return checked, built, out.read_text(encoding="utf-8") if out.exists() else None

    def test_each_widget_can_be_rendered_once(self):
        checked, built, page = self.cli(
            before=[{"heading": "Context overview", "widget": "context"}],
            after=[{"heading": "Cost overview", "widget": "costs"}],
        )
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertEqual(built.returncode, 0, built.stderr)
        self.assertEqual(page.count('id="context-bars"'), 1)
        self.assertEqual(page.count('id="cost-table"'), 1)

    def test_duplicate_across_sections_is_diagnosed_before_export(self):
        checked, built, page = self.cli(
            before=[{"heading": "Earlier costs", "widget": "costs"}],
            after=[{"heading": "More costs", "widget": "costs"}],
        )
        self.assertEqual(checked.returncode, 1, checked.stdout + checked.stderr)
        self.assertIn("after[0].widget: 'costs' already used at before[0].widget", checked.stdout)
        self.assertEqual(built.returncode, 1, built.stdout + built.stderr)
        self.assertIn("after[0].widget: 'costs' already used at before[0].widget", built.stderr)
        self.assertIsNone(page)

    def test_duplicate_within_the_appendix_is_also_diagnosed(self):
        checked, built, page = self.cli(after=[
            {"heading": "Context overview", "widget": "context"},
            {"heading": "Context details", "widget": "context"},
        ])
        self.assertEqual(checked.returncode, 1, checked.stdout + checked.stderr)
        self.assertIn("after[1].widget: 'context' already used at after[0].widget", checked.stdout)
        self.assertEqual(built.returncode, 1, built.stdout + built.stderr)
        self.assertIsNone(page)
