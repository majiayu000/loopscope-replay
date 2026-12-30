#!/usr/bin/env python3
"""Install the loopscope skill from a checkout, without a plugin marketplace.

  python3 install.py              link the skill for Claude Code, Codex and Grok
  python3 install.py --uninstall  remove the links this script made
  add --dry-run to print the plan without touching anything

Where the links go (each points at plugins/loopscope/skills/loopscope in this checkout):
  ~/.claude/skills/loopscope   Claude Code
  ~/.codex/skills/loopscope    Codex
  ~/.agents/skills/loopscope   Grok and other agents that read ~/.agents/skills
Only symlinks to this checkout are created or removed; anything else at those paths is left alone.
"""
import argparse
import os
from pathlib import Path

ROOT = os.path.dirname(os.path.realpath(__file__))
SRC = os.path.join(ROOT, "plugins", "loopscope", "skills", "loopscope")
HOME = os.path.expanduser("~")
LINKS = [os.path.join(HOME, d, "skills", "loopscope") for d in (".claude", ".codex", ".agents")]


def say(dry, verb, path, note=""):
    print(f"{'[dry-run] ' if dry else ''}{verb:7} {path}{'  ' + note if note else ''}")


def points_to_checkout(dest):
    # Compare the immediate target entry. Following its final symlink would
    # also claim a user's link to a different agent's registration.
    target = os.path.join(os.path.dirname(dest), os.readlink(dest))
    return (target == SRC or
            (os.path.basename(target) == os.path.basename(SRC) and
             os.path.realpath(os.path.dirname(target)) == os.path.realpath(os.path.dirname(SRC))))


def link(dest, dry):
    if os.path.islink(dest):
        if points_to_checkout(dest):
            return say(dry, "ok", dest)
        return say(dry, "skip", dest, f"symlink points elsewhere ({os.readlink(dest)})")
    if os.path.exists(dest):
        return say(dry, "skip", dest, "exists and is not our symlink")
    say(dry, "link", dest, f"-> {SRC}")
    if not dry:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        os.symlink(SRC, dest)


def unlink(dest, dry):
    if os.path.islink(dest) and points_to_checkout(dest):
        say(dry, "remove", dest)
        if not dry:
            os.remove(dest)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    # A link can be created even when its target does not exist. Detect an
    # incomplete checkout before changing any agent's skill directory.
    manifest = os.path.join(SRC, "SKILL.md")
    if not a.uninstall:
        if not os.path.isfile(manifest):
            ap.error(f"missing skill entry file: {manifest}. Extract or clone the complete LoopScope folder.")
        # Check every destination before registering the skill with the first
        # agent. Missing directories can be created; a file or dangling
        # symlink anywhere in their path cannot be used as a directory.
        for dest in LINKS:
            for parent in Path(dest).parents:
                if os.path.lexists(parent):
                    if not parent.is_dir():
                        ap.error(f"cannot install {dest}: {parent} is not a directory")
                    if not os.path.lexists(dest) and not os.access(parent, os.W_OK | os.X_OK):
                        ap.error(f"cannot install {dest}: cannot create entries in {parent}")
                    break
    else:
        # Match uninstall's ownership check: foreign or missing registrations
        # need no write access. Check the removable links before unlinking any.
        for dest in LINKS:
            if os.path.islink(dest) and points_to_checkout(dest):
                parent = os.path.dirname(dest)
                if not os.access(parent, os.W_OK | os.X_OK):
                    ap.error(f"cannot uninstall {dest}: cannot remove entries from {parent}")
    for dest in LINKS:
        (unlink if a.uninstall else link)(dest, a.dry_run)


if __name__ == "__main__":
    main()
