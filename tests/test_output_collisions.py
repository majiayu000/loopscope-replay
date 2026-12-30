"""Report and page destinations must not overwrite the source material."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from test_pipeline import FIX, article, run


class OutputCollisions(unittest.TestCase):
    def cli(self, name, inputs, destination):
        options = ["--no-git-identity", "--home", "/Users/alice", "--repo", "/Users/alice/proj",
                   "--redact", "Alice Example"] if name == "extract.py" else []
        return run(name, *inputs, *options, "-o", destination)

    def test_inputs_are_preserved_for_direct_names_and_filesystem_aliases(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, report, story = [root / name for name in ("session.jsonl", "run.json", "article.json")]
            source.write_bytes((FIX / "codex.jsonl").read_bytes())
            built = self.cli("extract.py", [source], report)
            self.assertEqual(built.returncode, 0, built.stderr)
            story.write_text(json.dumps(article()), encoding="utf-8")
            for tool, inputs, target in (("extract.py", [source], source),
                                         ("build.py", [report, story], report),
                                         ("build.py", [report, story], story)):
                snapshot = target.read_bytes()
                for kind in ("direct", "hardlink", "symlink", "missing-parent"):
                    with self.subTest(tool=tool, target=target.name, alias=kind):
                        target.write_bytes(snapshot)
                        dest = target if kind == "direct" else root / (target.name + "-" + kind)
                        if kind == "hardlink":
                            os.link(target, dest)
                        elif kind == "symlink":
                            dest.symlink_to(target)
                        elif kind == "missing-parent":
                            dest = dest / ".." / target.name
                        result = self.cli(tool, inputs, dest)
                        self.assertEqual(target.read_bytes(), snapshot, "input file was overwritten")
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn("output must differ from input", result.stderr)
                target.write_bytes(snapshot)

    def test_distinct_existing_outputs_can_still_be_regenerated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report, story, page = [root / name for name in ("run.json", "article.json", "page.html")]
            report.write_text("older report", encoding="utf-8")
            page.write_text("older page", encoding="utf-8")
            story.write_text(json.dumps(article()), encoding="utf-8")
            result = self.cli("extract.py", [FIX / "codex.jsonl"], report)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(report.read_bytes())["agent"], "Codex CLI")
            result = self.cli("build.py", [report, story], page)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('id="run-data"', page.read_text(encoding="utf-8"))
