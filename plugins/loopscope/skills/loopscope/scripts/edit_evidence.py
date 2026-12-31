"""Bounded replay previews and edit evidence from diffs or raw Writes."""
import re

from privacy import move_destination

_CHUNK = 65536


def preview(text, head=14, tail=6, width=160):
    if len(text) > _CHUNK and min(head, tail, width) >= 0:
        return chunked_preview(text, head, tail, width)
    return preview_lines(text.splitlines(), head, tail, width)


def preview_lines(lines, head, tail, width, prefix=""):
    def clipped(line):
        return prefix + line[:width - len(prefix)]

    if len(lines) <= head + tail:
        return "\n".join(clipped(line) for line in lines)
    visible_head = [clipped(line) for line in lines[:head]]
    visible_tail = [clipped(line) for line in lines[-tail:]] if tail else []
    return "\n".join(visible_head + [f"… {len(lines) - head - tail} lines omitted …"] + visible_tail)


def edit(r, path, change, diff, *, hunk_lines=False):
    # A confirmed Claude file edit may come without any recorded hunk rows.
    # Keep the file action, but don't report a measured zero-line change.
    if hunk_lines and not diff:
        return edit_summary(r, path, change, "", None, None)
    added = removed = 0
    old_left = new_left = 0
    # Unified diffs use LF delimiters; other Unicode line separators
    # (including bare CR) can be literal content within a changed line.
    # Claude structuredPatch already supplies hunk bodies without file headers.
    rows = diff.split("\n")
    for i, line in enumerate(rows):
        if i < len(rows) - 1 and line.endswith("\r"):
            rows[i] = line = line[:-1]  # normalize CRLF, not literal row content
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
            if hunk_lines or new_left or not line.startswith("+++"):
                added += 1
            new_left = max(0, new_left - 1)
        elif line.startswith("-"):
            if hunk_lines or old_left or not line.startswith("---"):
                removed += 1
            old_left = max(0, old_left - 1)
    if rows[-1] == "":
        rows.pop()  # a trailing LF terminates the last row
    return edit_summary(r, path, change, preview_lines(rows, 30, 4, 160), added, removed)


def edit_summary(r, path, change, bounded_preview, added, removed):
    return {
        "path": r.path(path), "change": change, "added": added, "removed": removed,
        "diff": r.clean(bounded_preview, "diff"),
    }


def content_rows(content):
    return content.count("\n") + int(bool(content) and not content.endswith("\n"))


def codex_edit(r, path, change):
    kind, diff, content = change.get("type"), change.get("unified_diff"), change.get("content")
    if kind in ("add", "delete") and isinstance(content, str) and not (isinstance(diff, str) and diff):
        # Count literal rows without placing a newly created or deleted file's body in the replay.
        count = content_rows(content)
        return edit_summary(r, path, kind, "", count if kind == "add" else 0, count if kind == "delete" else 0)
    if isinstance(diff, str):
        summary = edit(r, path, kind, diff)
    else:
        # A path and action alone cannot measure the omitted patch. An add
        # removes no lines and a deletion adds none; retain those known sides.
        summary = edit_summary(r, path, kind, "", 0 if kind == "delete" else None,
                               0 if kind == "add" else None)
    move = change.get("move_path")
    if kind == "update" and isinstance(move, str) and move.strip():
        # A move is one edit; missing/private destinations must not become
        # a second file or contribute fictitious added or removed lines.
        dest = move_destination(move, r.repo, r.home)
        summary["move_path"] = r.clean(dest, "move destination") if dest is not None else None
    return summary


def chunked_preview(content, head_size, tail_size, width, prefix=""):
    visible = width - len(prefix)
    # Match splitlines() without retaining a row per line of the whole file.
    head, tail, count, start, partial = [], [], 0, 0, ""
    while start < len(content):
        end = min(start + _CHUNK, len(content))
        if content[end - 1:end + 1] == "\r\n":
            end += 1
        chunk = content[start:end]
        rows = chunk.splitlines()
        if partial:
            rows[0] = partial + rows[0][:visible - len(partial)]
        partial = ""
        if end < len(content) and chunk[-1] not in "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029":
            partial = rows.pop()[:visible]  # only the visible prefix can survive
        take = min(len(rows), head_size - len(head))
        head.extend(prefix + row[:visible] for row in rows[:take])
        if tail_size:
            rows_at_end = rows[max(take, len(rows) - tail_size):]
            tail = (tail + [prefix + row[:visible] for row in rows_at_end])[-tail_size:]
        count += len(rows)
        start = end
    omitted = count - len(head) - len(tail)
    return "\n".join(head + ([f"… {omitted} lines omitted …"] if omitted else []) + tail)


def write_edit(r, path, content):
    # A fallback Write supplies raw file contents, not a unified diff.
    # Count LF rows directly: Unicode separators and literal plus signs
    # in content must not affect the change count. Keep the existing
    # bounded, redacted diff-style preview independent of those counts.
    added = content_rows(content)
    bounded_preview = chunked_preview(content, 30, 4, 160, "+")
    return edit_summary(r, path, "create", bounded_preview, added, 0)
