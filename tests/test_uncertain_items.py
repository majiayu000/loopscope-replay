"""The uncertainty panel and its evidence checks must read whole notes."""
import json
from pathlib import Path
import tempfile
import unittest

from test_pipeline import article, run


class UncertainItems(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.report, self.story, self.page = (Path(tmp.name) / name for name in
                                             ("run.json", "article.json", "page.html"))
        self.report.write_text(json.dumps({"agent": "Demo", "synthetic": True, "steps": []}),
                               encoding="utf-8")

    def write(self, **fields):
        self.story.write_text(json.dumps(article(steps={}, phases=[], **fields)), encoding="utf-8")

    def test_bad_shape_does_not_pass_or_replace_the_existing_replay(self):
        for value, location in [("731 files remain unverified.", "uncertain"),
                                ({"item": "Not tested."}, "uncertain"), (False, "uncertain"),
                                (["Valid note.", 731], "uncertain[1]")]:
            self.write(uncertain=value)
            self.page.write_bytes(b"previous replay")
            for script, extra in (("check.py", []), ("build.py", ["-o", self.page])):
                with self.subTest(script=script, value=value):
                    result = run(script, self.report, self.story, *extra)
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    self.assertIn(location + ":", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(self.page.read_bytes(), b"previous replay")

    def test_real_notes_keep_their_text_and_numeric_evidence_checks(self):
        self.write(uncertain=["Not tested.", "Review `example`."])
        checked = run("check.py", self.report, self.story)
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        built = run("build.py", self.report, self.story, "-o", self.page)
        self.assertEqual(built.returncode, 0, built.stderr)
        self.assertIn("<li>Not tested.</li><li>Review <code>example</code>.</li>",
                      self.page.read_text(encoding="utf-8"))
        self.write(uncertain=["731 files remain unverified."])
        result = run("check.py", self.report, self.story)
        self.assertEqual(result.returncode, 1)
        self.assertIn("uncertain[0]: '731' not found", result.stdout)

    def test_absent_null_and_empty_still_omit_the_panel(self):
        for fields in ({}, {"uncertain": None}, {"uncertain": []}):
            with self.subTest(fields=fields):
                self.write(**fields)
                checked = run("check.py", self.report, self.story)
                self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
                built = run("build.py", self.report, self.story, "-o", self.page)
                self.assertEqual(built.returncode, 0, built.stderr)
                self.assertNotIn('<div class="uncertain">', self.page.read_text(encoding="utf-8"))
