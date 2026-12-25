"""Every rendered page and stage needs a visible title."""
import json
import re
import shutil
import subprocess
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
                    checked = run("check.py", self.log, self.story)
                    for command in (result, checked):
                        self.assertEqual(command.returncode, 1, command.stdout + command.stderr)
                        self.assertIn(where + ": expected a non-empty title", command.stderr)
                        self.assertNotIn("Traceback", command.stderr)
                    self.assertEqual(self.output.read_bytes(), b"previous replay")

    def test_titles_keep_their_original_text_and_optional_notes(self):
        story = article(title="  CSV & 表格  ", steps={})
        story["phases"][1]["title"] = "检查 `CSV`"
        result = self.render(story)
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.output.read_text(encoding="utf-8")
        self.assertIn("<title>  CSV &amp; 表格  </title>", page)
        self.assertIn("<strong>检查 <code>CSV</code></strong>", page)
        checked = run("check.py", self.log, self.story)
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)

    def test_invalid_language_metadata_has_a_field_diagnostic(self):
        for value in (None, 7, "", " \t"):
            with self.subTest(value=value):
                story = article(steps={})
                story["lang"] = value
                self.output.write_bytes(b"previous replay")
                rendered = self.render(story)
                checked = run("check.py", self.log, self.story)
                for result in (rendered, checked):
                    self.assertEqual(result.returncode, 1)
                    diagnostic = result.stdout + result.stderr
                    self.assertIn("lang: expected a non-empty language tag", diagnostic)
                    self.assertNotIn("Traceback", diagnostic)
                self.assertEqual(self.output.read_bytes(), b"previous replay")
        story = article(steps={})
        del story["lang"]
        self.assertEqual(self.render(story).returncode, 0)
        self.assertIn('<html lang="zh-CN">', self.output.read_text(encoding="utf-8"))

    def test_chinese_language_tag_case_is_shared_by_renderer_and_checker(self):
        for lang, chinese in (("ZH-hant", True), ("zh-CN", True), ("en-US", False)):
            with self.subTest(lang=lang):
                story = article(steps={})
                story["lang"] = lang
                story["headline"] = "A" * 61
                rendered = self.render(story)
                self.assertEqual(rendered.returncode, 0, rendered.stderr)
                page = self.output.read_text(encoding="utf-8")
                self.assertIn(f'<html lang="{lang}">', page)
                self.assertIn("模拟演示" if chinese else "Synthetic demo", page)
                checked = run("check.py", self.log, self.story)
                self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
                self.assertEqual("warning: headline:" in checked.stdout, chinese)

    def test_surrounding_space_does_not_change_language(self):
        story = article(steps={})
        story["lang"] = "  ZH-hant  "
        story["headline"] = "A" * 61
        rendered = self.render(story)
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        page = self.output.read_text(encoding="utf-8")
        self.assertIn('<html lang="ZH-hant">', page)
        self.assertIn("模拟演示", page)
        checked = run("check.py", self.log, self.story)
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertIn("warning: headline:", checked.stdout)

    @unittest.skipUnless(shutil.which("node"), "Node is needed to evaluate player JavaScript")
    def test_player_matches_the_rendered_language_tag(self):
        for lang, chinese in (("ZH-hant", True), ("zh-CN", True), ("en-US", False)):
            with self.subTest(lang=lang):
                story = article(steps={})
                story["lang"] = lang
                rendered = self.render(story)
                self.assertEqual(rendered.returncode, 0, rendered.stderr)
                page = self.output.read_text(encoding="utf-8")
                tag = re.search(r'<html lang="([^"]+)">', page)[1]
                expression = re.search(r"^  const zh = (.+);$", page, re.MULTILINE)[1]
                script = ("const document = {documentElement: {lang: process.argv[1]}}; "
                          f"console.log(JSON.stringify({expression}));")
                got = subprocess.check_output(["node", "-e", script, tag], text=True)
                self.assertEqual(json.loads(got), chinese)

    def test_inline_code_keeps_literal_ticks_and_escapes_text(self):
        story = article(title="Literal delimiter", steps={})
        story["phases"][1]["title"] = "Compare ``a`b & <end>`` with `plain`"
        story["headline"] = "Unmatched ``` then `plain`"
        result = self.render(story)
        self.assertEqual(result.returncode, 0, result.stderr)
        page = self.output.read_text(encoding="utf-8")
        self.assertIn("<strong>Compare <code>a`b &amp; &lt;end&gt;</code> with <code>plain</code></strong>", page)
        self.assertIn("Unmatched ``` then <code>plain</code>", page)
