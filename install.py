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

ROOT = os.path.dirname(os.path.realpath(__file__))
SRC = os.path.join(ROOT, "plugins", "loopscope", "skills", "loopscope")
HOME = os.path.expanduser("~")
LINKS = [os.path.join(HOME, d, "skills", "loopscope") for d in (".claude", ".codex", ".agents")]


def say(dry, verb, path, note=""):
    print(f"{'[dry-run] ' if dry else ''}{verb:7} {path}{'  ' + note if note else ''}")


def link(dest, dry):
    if os.path.islink(dest):
        if os.path.realpath(dest) == SRC:
            return say(dry, "ok", dest)
        return say(dry, "skip", dest, f"symlink points elsewhere ({os.readlink(dest)})")
    if os.path.exists(dest):
        return say(dry, "skip", dest, "exists and is not our symlink")
    say(dry, "link", dest, f"-> {SRC}")
    if not dry:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        os.symlink(SRC, dest)


def unlink(dest, dry):
    if os.path.islink(dest) and os.path.realpath(dest) == SRC:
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
    if not a.uninstall and not os.path.isfile(manifest):
        ap.error(f"missing skill entry file: {manifest}. Extract or clone the complete LoopScope folder.")
    for dest in LINKS:
        (unlink if a.uninstall else link)(dest, a.dry_run)


if __name__ == "__main__":
    main()
