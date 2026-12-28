"""Optional replay annotations must also work in the static site preview."""
import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "csv-replay-en"
spec = importlib.util.spec_from_file_location("loopscope_site_build", ROOT / "site" / "build.py")
site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site)


class SiteStepNotes(unittest.TestCase):
    def test_optional_notes_preserve_preview_navigation(self):
        run = json.loads((DEMO / "run.json").read_text(encoding="utf-8"))
        article = json.loads((DEMO / "article.json").read_text(encoding="utf-8"))
        complete = site.highlights(run, article)
        self.assertEqual([complete["steps"][i]["number"] for i in complete["highlights"]],
                         [6, 9, 11, 12])
        original = article["steps"]["7"]
        cases = (
            (None, "Step 7", ""),
            ({}, "Step 7", ""),
            ({"8": article["steps"]["8"]}, "Step 7", ""),
            ({"7": {"title": original["title"]}}, original["title"], ""),
            ({"7": {"body": original["body"]}}, "Step 7", original["body"]),
            ({"7": {"title": "", "body": original["body"]}}, "Step 7", original["body"]),
        )
        for notes, title, body in cases:
            with self.subTest(notes=notes):
                candidate = copy.deepcopy(article)
                if notes is None:
                    del candidate["steps"]
                else:
                    candidate["steps"] = notes
                preview = site.highlights(run, candidate)
                self.assertEqual(preview["highlights"], complete["highlights"])
                self.assertEqual(len(preview["steps"]), len(complete["steps"]))
                self.assertEqual(preview["steps"][6], dict(complete["steps"][6], title=title, note=body))
