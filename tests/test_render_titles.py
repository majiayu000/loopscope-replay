"""Every rendered page and stage needs a visible title."""
import json
import tempfile
import unittest
from pathlib import Path

from test_pipeline import article, run


class RenderTitles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.log, self.story, self.output = root / "run.json", root / "article.json", root / "page.html"
        self.log.write_text(json.dumps({"agent": "Demo", "synthetic": True,
                                        "steps": [{"step": i, "calls": []} for i in range(1, 5)]}),
                            encoding="utf-8")

    def render(self, story):
        self.story.write_text(json.dumps(story), encoding="utf-8")
        return run("build.py", self.log, self.story, "-o", self.output)

    def test_invalid_titles_name_the_field_and_do_not_replace_output(self):
        for where in ("title", "phases[1].title"):
            for value in ("missing", "", " \t\u3000", None, 7):
                with self.subTest(where=where, value=value):
                    story = article(steps={})
                    target = story if where == "title" else story["phases"][1]
                    if value == "missing":
                        del target["title"]
                    else:
                        target["title"] = value
                    self.output.write_bytes(b"previous replay")
                    result = self.render(story)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn(where + ":", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(self.output.read_bytes(), b"previous replay")

    def test_titles_keep_their_original_text_and_optional_notes(self):
        story = article(title="  CSV & 表格  ", steps={})
        story["phases"][1]["title"] = "检查 `CSV`"
        result = self.render(story)
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.output.read_text(encoding="utf-8")
        self.assertIn("<title>  CSV &amp; 表格  </title>", page)
        self.assertIn("<strong>检查 <code>CSV</code></strong>", page)

    def test_inline_code_keeps_literal_ticks_and_escapes_text(self):
        story = article(title="Literal delimiter", steps={})
        story["phases"][1]["title"] = "Compare ``a`b & <end>`` with `plain`"
        story["headline"] = "Unmatched ``` then `plain`"
        result = self.render(story)
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.output.read_text(encoding="utf-8")
        self.assertIn("<strong>Compare <code>a`b &amp; &lt;end&gt;</code> with <code>plain</code></strong>", page)
        self.assertIn("Unmatched ``` then <code>plain</code>", page)
