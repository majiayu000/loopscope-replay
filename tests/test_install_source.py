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

    def test_blocked_parent_is_reported_before_any_agent_link_is_created(self):
        self.source.mkdir(parents=True)
        self.manifest.write_text("# Synthetic skill\n", encoding="utf-8")
        for host, shape in ((".codex", "file"), (".agents", "dangling")):
            blocker = self.home / host
            if shape == "file":
                blocker.write_text("keep this file", encoding="utf-8")
            else:
                blocker.symlink_to(self.home / "missing")
            try:
                for flags in (("--dry-run",), ()):
                    with self.subTest(host=host, shape=shape, flags=flags):
                        result = self.invoke(*flags)
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn(str(blocker), result.stderr)
                        self.assertNotIn("Traceback", result.stderr)
                        self.assertFalse(result.stdout)
                        self.assertEqual(list(self.home.iterdir()), [blocker])
            finally:
                blocker.unlink()

    def test_install_accepts_existing_symlink_to_a_directory(self):
        self.source.mkdir(parents=True)
        self.manifest.write_text("# Synthetic skill\n", encoding="utf-8")
        profile = self.home / "profile"
        profile.mkdir()
        (self.home / ".claude").symlink_to(profile, target_is_directory=True)
        installed = self.invoke()
        self.assertEqual(installed.returncode, 0, installed.stderr)
        self.assertTrue((profile / "skills/loopscope").samefile(self.source))
        removed = self.invoke("--uninstall")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertFalse((profile / "skills/loopscope").is_symlink())
        self.assertTrue((self.home / ".claude").is_symlink())

    def test_symlinked_source_can_be_reinstalled_and_uninstalled(self):
        shared = self.script.parent.parent / "shared-skill"
        shared.mkdir()
        (shared / "SKILL.md").write_text("# Shared synthetic skill\n", encoding="utf-8")
        self.source.parent.mkdir(parents=True)
        self.source.symlink_to(shared, target_is_directory=True)
        first = self.invoke()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertTrue(all(link.is_symlink() for link in self.links))
        # This separate registration resolves to the same files but did not
        # reference this checkout. Preserve it on reinstall and uninstall.
        foreign = self.links[-1]
        foreign.unlink()
        foreign.symlink_to(shared, target_is_directory=True)
        again = self.invoke()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual([line.split()[0] for line in again.stdout.splitlines()],
                         ["ok", "ok", "skip"])
        preview = self.invoke("--uninstall", "--dry-run")
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(preview.stdout.count("[dry-run] remove"), 2)
        self.assertTrue(all(link.is_symlink() for link in self.links))
        removed = self.invoke("--uninstall")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertFalse(any(link.is_symlink() for link in self.links[:-1]))
        self.assertTrue(foreign.samefile(shared))
        self.assertTrue(self.source.is_symlink())

    def test_uninstall_leaves_cross_agent_registration_links_alone(self):
        self.source.mkdir(parents=True)
        self.manifest.write_text("# Synthetic skill\n", encoding="utf-8")
        for alias, owner in ((self.links[0], self.links[2]), (self.links[2], self.links[0])):
            with self.subTest(alias=alias):
                self.assertEqual(self.invoke().returncode, 0)
                alias.unlink()
                target = os.path.relpath(owner, alias.parent)
                alias.symlink_to(target, target_is_directory=True)
                preview = self.invoke("--uninstall", "--dry-run")
                self.assertEqual(preview.returncode, 0, preview.stderr)
                self.assertNotIn(str(alias), preview.stdout)
                self.assertIn(str(owner), preview.stdout)
                self.assertTrue(alias.samefile(self.source))
                removed = self.invoke("--uninstall")
                self.assertEqual(removed.returncode, 0, removed.stderr)
                self.assertFalse(owner.is_symlink())
                self.assertTrue(alias.is_symlink())
                self.assertEqual(os.readlink(alias), target)
                alias.unlink()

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

    def test_unwritable_destination_is_reported_before_creating_other_links(self):
        self.source.mkdir(parents=True)
        self.manifest.write_text("# Synthetic skill\n", encoding="utf-8")
        parent = self.links[-1].parent
        parent.mkdir(parents=True)
        parent.chmod(0o555)
        self.addCleanup(parent.chmod, 0o755)
        if os.access(parent, os.W_OK):
            self.skipTest("account bypasses directory write permissions")
        for flags in (("--dry-run",), ()):
            with self.subTest(flags=flags):
                result = self.invoke(*flags)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(str(parent), result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse(result.stdout)
                self.assertFalse(any(link.is_symlink() for link in self.links))

    def test_existing_link_in_readonly_directory_needs_no_write_access(self):
        self.source.mkdir(parents=True)
        self.manifest.write_text("# Synthetic skill\n", encoding="utf-8")
        link = self.links[-1]
        link.parent.mkdir(parents=True)
        link.symlink_to(self.source, target_is_directory=True)
        link.parent.chmod(0o555)
        self.addCleanup(link.parent.chmod, 0o755)
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([line.split()[0] for line in result.stdout.splitlines()],
                         ["link", "link", "ok"])
        self.assertTrue(all(dest.samefile(self.source) for dest in self.links))

    def test_uninstall_checks_readonly_last_registration_before_removing_any(self):
        self.source.mkdir(parents=True)
        self.manifest.write_text("# Synthetic skill\n", encoding="utf-8")
        self.assertEqual(self.invoke().returncode, 0)
        parent = self.links[-1].parent
        parent.chmod(0o555)
        self.addCleanup(parent.chmod, 0o755)
        if os.access(parent, os.W_OK):
            self.skipTest("account bypasses directory write permissions")
        for flags in (("--uninstall", "--dry-run"), ("--uninstall",)):
            with self.subTest(flags=flags):
                result = self.invoke(*flags)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(str(parent), result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse(result.stdout)
                self.assertTrue(all(link.is_symlink() for link in self.links))

    def test_uninstall_skips_foreign_links_in_readonly_directory(self):
        self.source.mkdir(parents=True)
        self.manifest.write_text("# Synthetic skill\n", encoding="utf-8")
        self.assertEqual(self.invoke().returncode, 0)
        foreign = self.links[-1]
        foreign.unlink()
        foreign.symlink_to(self.home / "other-skill")
        foreign.parent.chmod(0o555)
        self.addCleanup(foreign.parent.chmod, 0o755)
        removed = self.invoke("--uninstall")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertFalse(any(link.is_symlink() for link in self.links[:-1]))
        self.assertTrue(foreign.is_symlink())
