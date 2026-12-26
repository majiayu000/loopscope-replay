"""A partial installer checkout must not register a missing skill."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


INSTALLER = Path(__file__).resolve().parents[1] / "install.py"


class InstallSource(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.home = root / "home"
        self.home.mkdir()
        self.script = root / "checkout" / "install.py"
        self.script.parent.mkdir()
        shutil.copyfile(INSTALLER, self.script)
        self.source = self.script.parent / "plugins/loopscope/skills/loopscope"
        self.manifest = self.source / "SKILL.md"
        self.links = [self.home / host / "skills/loopscope" for host in (".claude", ".codex", ".agents")]

    def invoke(self, *args):
        return subprocess.run([sys.executable, str(self.script), *args],
                              env={**os.environ, "HOME": str(self.home)}, capture_output=True, text=True)

    def test_invalid_source_fails_before_creating_any_destinations(self):
        for shape in ("missing directory", "missing manifest", "directory instead of manifest"):
            if shape == "missing manifest":
                self.source.mkdir(parents=True)
            elif shape == "directory instead of manifest":
                self.manifest.mkdir()
            for args in (("--dry-run",), ()):
                with self.subTest(shape=shape, args=args):
                    result = self.invoke(*args)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("SKILL.md", result.stderr)
                    self.assertFalse(result.stdout)
                    self.assertEqual(list(self.home.iterdir()), [])

    def test_valid_install_and_cleanup_after_the_source_is_gone(self):
        self.source.mkdir(parents=True)
        self.manifest.write_text("# Synthetic skill\n", encoding="utf-8")
        dry = self.invoke("--dry-run")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertEqual(list(self.home.iterdir()), [])
        installed = self.invoke()
        self.assertEqual(installed.returncode, 0, installed.stderr)
        for link in self.links:
            self.assertTrue(link.is_symlink())
            self.assertTrue((link / "SKILL.md").samefile(self.manifest))

        shutil.rmtree(self.source)
        for link in self.links:
            self.assertTrue(link.is_symlink())
            self.assertFalse(link.exists())
        removed = self.invoke("--uninstall")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        for link in self.links:
            self.assertFalse(link.is_symlink())
