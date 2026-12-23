#!/usr/bin/env python3
"""List recent Codex and Claude Code sessions so the user (or the agent) can pick one.

Usage: python3 sessions.py [--cwd DIR] [--agent codex|claude] [--limit 10] [--all] [--json]

Reads only the start and the end of each log. Status:
  finished     the agent completed its last turn
  running      no completion yet and the file changed in the last 10 minutes
  unfinished   no completion and the file has been idle longer than that
Automated runs (codex exec, claude -p / SDK, subagents) are hidden unless --all.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

from extract import claude_finished, claude_prompt, codex_automated
from privacy import SECRET

RUNNING_S = 600


def head_lines(path, n=400, limit=3_000_000, stop=None):
    """Parse lines from the start, until `stop(record)` is true or the limits are hit.
    Codex writes its whole system prompt before the first user message."""
    out, remaining = [], limit
    with open(path, "rb") as f:
        while remaining > 0 and len(out) < n:
            # One extra byte distinguishes an exact EOF from a cut-off row.
            line = f.readline(remaining + 1)
            if not line or len(line) > remaining:
                break
            remaining -= len(line)
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if not isinstance(record, dict):
                continue
            out.append(record)
            if stop and stop(record):
                break
    return out


def as_object(value):
    return value if isinstance(value, dict) else {}


def codex_prompt(x):
    p = as_object(x.get("payload"))
    item = as_object(p.get("item"))
    if p.get("type") == "item_completed" and item.get("type") == "UserMessage":
        content = item.get("content")
        if isinstance(content, list):
            text = "".join(c["text"] for c in content
                           if isinstance(c, dict) and isinstance(c.get("text"), str))
            return text if text.strip() else ""
    if p.get("type") == "user_message" and isinstance(p.get("message"), str):
        return p["message"] if p["message"].strip() else ""
    return ""


def tail_lines(path, limit=120_000):
    start = max(0, os.path.getsize(path) - limit)
    with open(path, "rb") as f:
        partial = False
        if start:
            f.seek(start - 1)
            partial = f.read(1) != b"\n"
        chunk = f.read(limit)
    out = []
    for line in chunk.split(b"\n")[1 if partial else 0:]:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            out.append(record)
    return out


def count_usage_records(path):
    n = 0
    with open(path, "rb") as f:
        for line in f:
            # Most lines cannot contain this type. Include Unicode escapes in
            # the prefilter so equivalent JSON spellings still count.
            if b'"token_usage_record"' not in line and b"\\u" not in line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict) and record.get("type") == "token_usage_record":
                n += 1
    return n


def codex(path):
    prompt = ""

    def find_prompt(record):
        nonlocal prompt
        prompt = codex_prompt(record)
        return bool(prompt)

    head = head_lines(path, stop=find_prompt)
    meta = next((x["payload"] for x in head if x.get("type") == "session_meta"
                 and isinstance(x.get("payload"), dict)), {})
    automated = codex_automated(meta)
    tail = tail_lines(path)
    last_lifecycle = next(
        (kind for x in reversed(tail) if x.get("type") == "event_msg"
         if (kind := as_object(x.get("payload")).get("type")) in
         ("task_started", "task_complete", "turn_aborted")),
        None,
    )
    finished = last_lifecycle in ("task_complete", "turn_aborted")
    started = meta.get("timestamp")
    if not isinstance(started, str) or not started.strip():
        started = first_timestamp(head)
    cwd = meta.get("cwd")
    if not isinstance(cwd, str) or not cwd.strip():
        cwd = next((value for x in head if x.get("type") == "turn_context"
                    and isinstance(value := as_object(x.get("payload")).get("cwd"), str)
                    and value.strip()), None)
    return {"agent": "codex", "cwd": cwd, "started": started,
            "prompt": prompt, "calls": None, "finished": finished, "automated": automated}


def first_timestamp(head):
    return next((stamp for x in head if isinstance(stamp := x.get("timestamp"), str) and stamp.strip()), None)


def claude(path):
    head = head_lines(path, 80)
    first = next((x for x in head if x.get("cwd")), {})
    cwd = first.get("cwd")
    if not isinstance(cwd, str) or not cwd.strip():
        cwd = next((x["cwd"] for x in head
                    if isinstance(x.get("cwd"), str) and x["cwd"].strip()), None)
    automated = (first.get("isSidechain") or "/subagents/" in str(path)
                 or any(x.get("entrypoint") in ("sdk-cli", "sdk-py", "sdk-ts") for x in head))
    prompt = next(filter(None, map(claude_prompt, head)), "")
    finished = claude_finished(tail_lines(path))
    started = first_timestamp(head)
    return {"agent": "claude", "cwd": cwd, "started": started, "prompt": prompt,
            "calls": None, "finished": finished, "automated": bool(automated)}


def configured_home(ap, variable, default):
    configured = os.environ.get(variable)
    if not configured:
        return default
    try:
        home = Path(configured).resolve(strict=True)
        if home.is_dir():
            return home
    except (OSError, RuntimeError, ValueError):
        pass
    ap.error(f"{variable} must name an existing accessible directory")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cwd", help="only sessions whose working directory is this path (or inside it)")
    ap.add_argument("--agent", choices=["codex", "claude"])
    ap.add_argument("--limit", type=int, default=10, help="maximum sessions to show (0 for none)")
    ap.add_argument("--all", action="store_true", help="include automated runs and subagents")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.limit < 0:
        ap.error("--limit must be non-negative")
    if a.limit == 0:
        if a.json:
            print("[]")
        return
    home = Path.home()
    want = os.path.realpath(os.path.expanduser(a.cwd)) if a.cwd else None
    files = []
    if a.agent in (None, "codex"):
        codex_home = configured_home(ap, "CODEX_HOME", home / ".codex")
        files += [("codex", p) for p in (codex_home / "sessions").glob("*/*/*/rollout-*.jsonl")]
    if a.agent in (None, "claude"):
        root = configured_home(ap, "CLAUDE_CONFIG_DIR", home / ".claude") / "projects"
        files += [("claude", p) for p in root.glob("*/*.jsonl")]
        if a.all:
            files += [("claude", p) for p in root.glob("*/*/subagents/*.jsonl")]
    # A copied set of logs can share an mtime. Never let filesystem order decide the cutoff.
    stamped = []
    for kind, path in files:
        try:
            stamp = path.stat()
        except OSError:
            continue
        if not stamp.st_size:
            continue
        stamped.append((kind, path, stamp))
    stamped.sort(key=lambda t: (-t[2].st_mtime_ns, t[0], str(t[1])))
    now, rows = time.time(), []
    for kind, path, stamp in stamped:
        try:
            info = codex(path) if kind == "codex" else claude(path)
        except OSError:
            continue
        if info["automated"] and not a.all:
            continue
        # Only text metadata can name a working directory. Keep the session
        # visible without a directory, but do not match it to a path filter.
        cwd = info["cwd"]
        if not isinstance(cwd, str) or not cwd.strip():
            cwd = info["cwd"] = None
        if want and not (cwd and Path(os.path.realpath(cwd)).is_relative_to(want)):
            continue
        if kind == "codex":
            try:
                info["calls"] = count_usage_records(path)
            except OSError:
                continue
        idle = now - stamp.st_mtime
        info["status"] = "finished" if info["finished"] else "running" if idle < RUNNING_S else "unfinished"
        info["last_write"] = time.strftime("%m-%d %H:%M", time.localtime(stamp.st_mtime))
        info["path"] = str(path)
        info["prompt"] = "[hidden]" if SECRET.search(info["prompt"]) else " ".join(info["prompt"].split())[:80]
        rows.append(info)
        if len(rows) >= a.limit:
            break
    if a.json:
        # The JSON interface is UTF-8 even when stdout inherits an ASCII locale.
        sys.stdout.buffer.write((json.dumps(rows, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
        return
    # Match the JSON interface under inherited ASCII locales as well.
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    for i, r in enumerate(rows, 1):
        calls = f"{r['calls']} calls" if r["calls"] is not None else ""
        directory = Path(r["cwd"] or "?")
        label = directory.name or directory.anchor or str(directory)
        print(f"{i:2}. [{r['status']:10}] {r['agent']:6} last {r['last_write']}  {label:20} {calls:>9}  {r['prompt']}")
        print(f"    {r['path']}")


if __name__ == "__main__":
    main()
