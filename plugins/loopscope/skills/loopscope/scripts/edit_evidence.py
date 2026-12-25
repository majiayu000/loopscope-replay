"""Bounded replay previews and edit evidence from diffs or raw Writes."""
import re


def preview(text, head=14, tail=6, width=160):
    lines = text.splitlines()
    if len(lines) <= head + tail:
        return "\n".join(line[:width] for line in lines)
    visible_head = [line[:width] for line in lines[:head]]
    visible_tail = [line[:width] for line in lines[-tail:]] if tail else []
    return "\n".join(visible_head + [f"… {len(lines) - head - tail} lines omitted …"] + visible_tail)


def edit(r, path, change, diff):
    added = removed = 0
    old_left = new_left = 0
    # Unified diffs use LF delimiters; other Unicode line separators
    # (including bare CR) can be literal content within a changed line.
    for line in diff.split("\n"):
        line = line.removesuffix("\r")
        # Within a valid hunk, repeated +/- characters belong to the changed
        # text, not to file headers. Exhaust each side independently so the
        # next file's headers are excluded even in a concatenated bare diff.
        if line.startswith("@@ "):
            hunk = re.match(r"^@@ -[0-9]+(?:,([0-9]+))? \+[0-9]+(?:,([0-9]+))? @@(?: |$)", line)
            old_left = new_left = 0
            if hunk:
                try:
                    old_left, new_left = (int(count or "1") for count in hunk.groups())
                except ValueError:
                    old_left = new_left = 0
        elif line.startswith("diff --git "):
            old_left = new_left = 0
        elif line.startswith(" "):
            old_left = max(0, old_left - 1)
            new_left = max(0, new_left - 1)
        elif line.startswith("+"):
            if new_left or not line.startswith("+++"):
                added += 1
            new_left = max(0, new_left - 1)
        elif line.startswith("-"):
            if old_left or not line.startswith("---"):
                removed += 1
            old_left = max(0, old_left - 1)
    return edit_summary(r, path, change, diff, added, removed)


def edit_summary(r, path, change, diff, added, removed):
    return {
        "path": r.path(path), "change": change, "added": added, "removed": removed,
        "diff": r.clean(preview(diff, 30, 4), "diff"),
    }


def write_edit(r, path, content):
    # A fallback Write supplies raw file contents, not a unified diff.
    # Count LF rows directly: Unicode separators and literal plus signs
    # in content must not affect the change count. Keep the existing
    # bounded, redacted diff-style preview independent of those counts.
    added = content.count("\n") + int(bool(content) and not content.endswith("\n"))
    diff = "\n".join("+" + line for line in content.splitlines())
    return edit_summary(r, path, "create", diff, added, 0)
