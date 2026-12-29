"""The checker and builder agree on optional description metadata."""
import json
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

from test_pipeline import run


class DescriptionMeta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and attrs.get("name") == "description":
            self.values.append(attrs.get("content"))


class ArticleDescription(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.log = root / "run.json"
        self.article = root / "article.json"
        self.output = root / "page.html"
        self.log.write_text(json.dumps({"agent": "Demo", "synthetic": True, "steps": []}),
                            encoding="utf-8")
        self.story = {"lang": "en", "title": "Shelf report", "headline": "Reviewed the shelf.",
                      "summary": {"task": "Read the shelf.", "result": "Nothing changed."},
                      "phases": []}

    def write_article(self, **fields):
        self.article.write_text(json.dumps({**self.story, **fields}), encoding="utf-8")

    def test_nontext_description_rejected_by_both_entry_points(self):
        for value in (None, False, 0, [], {}, 7, {"bad": "type"}):
            with self.subTest(value=value):
                self.write_article(description=value)
                self.output.write_text("previous report", encoding="utf-8")
                for command in (run("check.py", self.log, self.article),
                                run("build.py", self.log, self.article, "-o", self.output)):
                    self.assertEqual(command.returncode, 1, command.stdout + command.stderr)
                    self.assertIn("description: expected text", command.stderr)
                    self.assertNotIn("Traceback", command.stderr)
                self.assertEqual(self.output.read_text(encoding="utf-8"), "previous report")

    def test_description_backticks_are_literal_metadata(self):
        description = "Reviewed `713` items."
        self.write_article(description=description)
        checked = run("check.py", self.log, self.article)
        self.assertEqual(checked.returncode, 1, checked.stdout + checked.stderr)
        self.assertIn("description: '713' not found in run.json", checked.stdout)

        self.write_article(description=description, external=[{"source": "Synthetic inventory", "value": 713}])
        checked = run("check.py", self.log, self.article)
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        rendered = run("build.py", self.log, self.article, "-o", self.output)
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        meta = DescriptionMeta()
        meta.feed(self.output.read_text(encoding="utf-8"))
        self.assertEqual(meta.values, [description])

    def test_missing_empty_and_text_descriptions(self):
        for fields, expected in (({}, ""), ({"description": ""}, ""),
                                 ({"description": '  CSV & "标题" <demo>  '}, '  CSV & "标题" <demo>  ')):
            with self.subTest(fields=fields):
                self.write_article(**fields)
                checked = run("check.py", self.log, self.article)
                self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
                rendered = run("build.py", self.log, self.article, "-o", self.output)
                self.assertEqual(rendered.returncode, 0, rendered.stderr)
                meta = DescriptionMeta()
                meta.feed(self.output.read_text(encoding="utf-8"))
                self.assertEqual(meta.values, [expected])
