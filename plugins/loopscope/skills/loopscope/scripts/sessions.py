#!/usr/bin/env python3
"""List recent Codex and Claude Code sessions so the user (or the agent) can pick one.

Usage: python3 sessions.py [--cwd DIR] [--agent codex|claude] [--limit 10] [--all] [--json]

Reads only the start and the end of each log. Status:
  finished     the agent completed its last turn
  aborted      Codex explicitly interrupted its last turn
  running      no completion yet and the file changed in the last 10 minutes
  unfinished   no completion and the file has been idle longer than that
Automated runs (codex exec, claude -p / SDK, subagents) are hidden unless --all.
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

from extract import claude_finished, claude_sdk_entrypoint, codex_automated
from privacy import SECRET, usable_cwd
from prompts import as_object, claude_prompt, codex_prompt, codex_response_prompt
from session_events import codex_usage_snapshot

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
            except (ValueError, RecursionError):
                continue
            if not isinstance(record, dict):
                continue
            out.append(record)
            if stop and stop(record):
                break
    return out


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
        except (ValueError, RecursionError):
            continue
        if isinstance(record, dict):
            out.append(record)
    return out


def count_usage_records(path):
    n, snapshot = 0, False
    with open(path, "rb") as f:
        for line in f:
            # Decode possible exact records and, until accounted for, usage
            # snapshots. Escapes can spell either tag without its literal bytes.
            if (b'"token_usage_record"' not in line and b"\\u" not in line
                    and (n or snapshot or b'"token_count"' not in line)):
                continue
            try:
                record = json.loads(line)
            except (ValueError, RecursionError):
                continue
            if isinstance(record, dict):
                if record.get("type") == "token_usage_record":
                    n += 1
                elif not n and not snapshot:
                    snapshot = codex_usage_snapshot(record)
    return None if snapshot and not n else n


def codex_tail_terminal(rows):
    """Match terminal IDs to the most recent start visible in the bounded tail."""
    terminals = []
    for row in reversed(rows):
        if row.get("type") != "event_msg":
            continue
        payload = as_object(row.get("payload"))
        kind, turn_id = payload.get("type"), payload.get("turn_id")
        if kind in ("task_complete", "turn_aborted"):
            if not terminals and turn_id is None:
                return kind  # The newest terminal is valid for any start.
            terminals.append((turn_id, kind))
        elif kind == "task_started":
            return next((outcome for owner, outcome in terminals
                         if owner is None or turn_id is None or turn_id == owner), None)
    # When the start is outside the retained tail, the terminal is the only
    # available lifecycle evidence, matching the previous bounded behavior.
    return terminals[0][1] if terminals else None


def codex(path):
    prompt = ""

    cwd = turn_id = None
    turn_cwds = {}
    closed_turns = set()
    active_start = False

    def opening_metadata(record, read_prompt=codex_prompt):
        nonlocal prompt, cwd, turn_id, active_start
        kind = record.get("type")
        payload = as_object(record.get("payload"))
        event = payload.get("type") if kind == "event_msg" else None
        identity = payload.get("turn_id")
        if prompt:
            # Only continue for a directory explicitly tied to the request's
            # still-open turn. Unrelated context cannot locate this session.
            if kind == "turn_context" and identity == turn_id and usable_cwd(payload.get("cwd")):
                cwd = payload["cwd"]
                return True
            return event == "task_started" or (
                event in ("task_complete", "turn_aborted") and identity in (None, turn_id))

        if not cwd and kind in ("session_meta", "turn_context") and usable_cwd(payload.get("cwd")):
            cwd = payload["cwd"]
        if event == "task_started":
            turn_id, active_start = identity, isinstance(identity, str) and bool(identity.strip())
            if active_start:
                closed_turns.discard(turn_id)
            turn_cwds.pop(None, None)
        elif kind == "turn_context":
            # Context for an already completed turn is still explicit evidence,
            # but it cannot become the owner of a later unidentified request.
            if identity is not None and not active_start and (
                    not isinstance(identity, str) or identity not in closed_turns):
                turn_id = identity
            owner = identity if identity is not None else turn_id
            if (owner is None or isinstance(owner, str)) and usable_cwd(payload.get("cwd")):
                turn_cwds.setdefault(owner, payload["cwd"])
        elif event in ("task_complete", "turn_aborted"):
            owner = identity if identity is not None else turn_id
            if isinstance(owner, str) and owner.strip():
                closed_turns.add(owner)
            if identity in (None, turn_id):
                turn_id, active_start = None, False
                turn_cwds.pop(None, None)
        prompt = read_prompt(record)
        if prompt:
            if identity is not None:
                turn_id = identity
            # A session directory applies throughout; a context directory only
            # belongs to its own turn, even if it appeared before this prompt.
            session_cwd = (meta or {}).get("cwd")
            cwd = session_cwd if usable_cwd(session_cwd) else (
                turn_cwds.get(turn_id) if turn_id is None or isinstance(turn_id, str) else None)
        return bool(prompt) and (cwd is not None or not isinstance(turn_id, str) or not turn_id.strip())

    meta, opening_done = None, False

    def enough_metadata(record):
        nonlocal meta, opening_done
        if meta is None and record.get("type") == "session_meta" and isinstance(record.get("payload"), dict):
            meta = record["payload"]
        # The request and its directory can precede the run origin. Freeze
        # them at their normal boundary while the bounded head finds it.
        if not opening_done:
            opening_done = opening_metadata(record)
        return opening_done and meta is not None

    head = head_lines(path, stop=enough_metadata)
    if not prompt:
        # Some exports retain the response message but omit its event mirror.
        # Resolve the fallback request and its directory at the same turn
        # boundary. The first pass may already have seen a later turn's cwd.
        cwd = turn_id = None
        active_start = False
        turn_cwds.clear()
        closed_turns.clear()
        for record in head:
            if opening_metadata(record, codex_response_prompt):
                break
    meta = meta or {}
    automated = codex_automated(meta)
    tail = tail_lines(path)
    terminal = codex_tail_terminal(tail)
    started = meta.get("timestamp")
    if not isinstance(started, str) or not started.strip():
        started = first_timestamp(head)
    if usable_cwd(meta.get("cwd")):
        cwd = meta["cwd"]
    return {"agent": "codex", "cwd": cwd, "started": started,
            "prompt": prompt, "calls": None, "finished": terminal == "task_complete", "aborted": terminal == "turn_aborted",
            "automated": automated}


def first_timestamp(head):
    return next((stamp for x in head if isinstance(stamp := x.get("timestamp"), str) and stamp.strip()), None)


def claude(path, *, subagent=False):
    head = head_lines(path, 80)
    first = next((x for x in head if x.get("cwd")), {})
    cwd = first.get("cwd")
    if not usable_cwd(cwd):
        cwd = next((x["cwd"] for x in head
                    if usable_cwd(x.get("cwd"))), None)
    automated = (first.get("isSidechain") or subagent
                 or claude_sdk_entrypoint(head))
    prompt = next(filter(None, map(claude_prompt, head)), "")
    finished = claude_finished(tail_lines(path))
    started = first_timestamp(head)
    return {"agent": "claude", "cwd": cwd, "started": started, "prompt": prompt,
            "calls": None, "finished": finished, "automated": bool(automated)}


def compact_prompt(text, width=80):
    """Match split/join whitespace normalization without storing omitted words."""
    remaining, pieces = width, []
    for word in re.finditer(r"\S+", text):
        if pieces:
            pieces.append(" ")
            remaining -= 1
        pieces.append(text[word.start():min(word.end(), word.start() + remaining)])
        remaining -= len(pieces[-1])
        if remaining <= 0:
            break
    return "".join(pieces)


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
            info = codex(path) if kind == "codex" else claude(
                path, subagent=len(path.relative_to(root).parts) == 4)
        except OSError:
            continue
        if info["automated"] and not a.all:
            continue
        # Only text metadata can name a working directory. Keep the session
        # visible without a directory, but do not match it to a path filter.
        cwd = info["cwd"]
        if not usable_cwd(cwd):
            cwd = info["cwd"] = None
        # A recorded relative directory has no replay-time base. Resolving it
        # under the reader's current directory would match unrelated projects.
        if want and not (cwd and os.path.isabs(cwd) and Path(os.path.realpath(cwd)).is_relative_to(want)):
            continue
        if kind == "codex":
            try:
                info["calls"] = count_usage_records(path)
            except OSError:
                continue
        idle = now - stamp.st_mtime
        info["status"] = ("aborted" if info.pop("aborted", False) else "finished" if info["finished"]
                          else "running" if idle < RUNNING_S else "unfinished")
        info["last_write"] = time.strftime("%m-%d %H:%M", time.localtime(stamp.st_mtime))
        info["path"] = str(path)
        info["prompt"] = "[hidden]" if SECRET.search(info["prompt"]) else compact_prompt(info["prompt"])
        rows.append(info)
        if len(rows) >= a.limit:
            break
    if a.json:
        # The JSON interface is UTF-8 even when stdout inherits an ASCII locale.
        # Retain lone surrogate escapes from damaged log text as JSON escapes.
        sys.stdout.buffer.write((json.dumps(rows, ensure_ascii=False, indent=1) + "\n").encode("utf-8", errors="backslashreplace"))
        return
    # Match the JSON interface under inherited ASCII locales as well.
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    for i, r in enumerate(rows, 1):
        calls = f"{r['calls']} calls" if r["calls"] is not None else ("calls unknown" if r["agent"] == "codex" else "")
        directory = Path(r["cwd"] or "?")
        label = directory.name or directory.anchor or str(directory)
        print(f"{i:2}. [{r['status']:10}] {r['agent']:6} last {r['last_write']}  {label:20} {calls:>9}  {r['prompt']}")
        print(f"    {r['path']}")


if __name__ == "__main__":
    main()
