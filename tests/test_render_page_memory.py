"""Render large offline replays without a second full HTML/UTF-8 buffer."""
import contextlib
import io
import json
import re
import shutil
import subprocess
import stat
import sys
import tempfile
import tracemalloc
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins/loopscope/skills/loopscope/scripts"))
import build
import render_page


class RenderPageMemory(unittest.TestCase):
    def test_large_ascii_replay_entrypoint(self):
        report = {
            "agent": "Demo", "synthetic": True,
            "steps": [{"step": 1, "messages": ["x " * 1_000_000 + " literal __RUN_JSON__"], "calls": []}],
        }
        article = {"lang": "en", "title": "Shelf report", "headline": "__TITLE__", "phases": []}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source, story, output = root / "run.json", root / "article.json", root / "page.html"
            source.write_text(json.dumps(report), encoding="utf-8")
            story.write_text(json.dumps(article), encoding="utf-8")
            output.write_text("old", encoding="utf-8")
            output.chmod(0o600)
            argv = ["build.py", str(source), str(story), "-o", str(output)]
            with patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
                tracemalloc.start()
                try:
                    build.main()
                    _, peak = tracemalloc.get_traced_memory()
                finally:
                    tracemalloc.stop()
            rendered = output.read_text(encoding="utf-8")
            embedded = re.search(r'<script id="run-data" type="application/json">(.*?)</script>', rendered, re.S)
            self.assertIsNotNone(embedded)
            self.assertEqual(json.loads(embedded[1]), report)
            self.assertIn("__TITLE__", rendered)
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
            print(f"Full replay peak: {peak} bytes")
            # The old render + encode path exceeded 14 MB for this 2 MB
            # report; parsing and JSON serialization still need ~7 MB.
            self.assertLess(peak, 10_500_000)

    def test_streaming_matches_single_substitution(self):
        pattern = re.compile(r"__[A-Z_]+__")
        template = "__HEAD__\n__BODY__\n__HEAD__\n__EMPTY__ tail"
        slots = {"__HEAD__": "literal __BODY__", "__BODY__": "汉😀\n" * 70_000, "__EMPTY__": ""}
        expected = pattern.sub(lambda m: slots[m[0]], template).encode("utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "page.html"
            render_page.write_rendered_page(template, pattern, slots, output)
            self.assertEqual(output.read_bytes(), expected)

    def test_encoding_error_preserves_empty_regular_output(self):
        pattern = re.compile(r"__[A-Z_]+__")
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "page.html"
            output.write_text("old replay", encoding="utf-8")
            output.chmod(0o600)
            with self.assertRaises(UnicodeEncodeError):
                render_page.write_rendered_page("prefix __VALUE__ suffix", pattern,
                                          {"__VALUE__": "large " * 20_000 + "\ud800"}, output)
            self.assertEqual(output.read_bytes(), b"")
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)

    def test_nonregular_output_retains_single_write(self):
        pattern = re.compile(r"__[A-Z_]+__")
        mocked_output = MagicMock()
        mocked_output.__enter__.return_value = mocked_output
        mocked_output.fileno.return_value = 1
        with patch.object(render_page.Path, "open", return_value=mocked_output), \
                patch.object(render_page.os, "fstat", return_value=SimpleNamespace(st_mode=stat.S_IFCHR)):
            render_page.write_rendered_page("__A__ __A__ __B__", pattern,
                                      {"__A__": "x", "__B__": "__A__"}, Path("unused"))
        mocked_output.write.assert_called_once_with("x x __A__")

    def test_site_zip_includes_working_render_helper(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "checkout"
            work.mkdir()
            for name in ("site", "plugins", "examples"):
                shutil.copytree(root / name, work / name,
                                ignore=shutil.ignore_patterns("__pycache__"))
            for name in ("LICENSE", "install.py"):
                shutil.copyfile(root / name, work / name)
            subprocess.run([sys.executable, work / "site/build.py"], check=True,
                           capture_output=True)
            with zipfile.ZipFile(work / "dist/site/LoopScope.zip") as archive:
                archive.extractall(Path(tmp) / "package")
            package = Path(tmp) / "package/LoopScope"
            scripts = package / "plugins/loopscope/skills/loopscope/scripts"
            demo = package / "examples/csv-replay-en"
            output = Path(tmp) / "packaged-preview.html"
            subprocess.run([sys.executable, scripts / "build.py", demo / "run.json",
                            demo / "article.json", "-o", output], check=True,
                           capture_output=True)
            self.assertEqual(output.read_bytes(), (demo / "index.html").read_bytes())
