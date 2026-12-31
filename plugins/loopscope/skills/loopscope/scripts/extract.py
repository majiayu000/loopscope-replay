#!/usr/bin/env python3
"""Turn one agent session log into a redacted run.json: the facts an explainer may cite.

Usage: python3 extract.py SESSION.jsonl -o run.json [--repo DIR]

Supports Codex rollouts (~/.codex/sessions/**/rollout-*.jsonl) and Claude Code
transcripts (~/.claude/projects/<project>/<session>.jsonl); the format is detected.

Everything numeric the article may mention is computed here (see "derived"), so the
model writing the explanation never has to do arithmetic. Redaction is conservative:
files read from outside the repo, injected context and account fields keep only
their size.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from edit_evidence import codex_edit, edit, edit_summary, preview, write_edit
from privacy import SECRET, outside_repo, require_clean, usable_cwd
from prompts import (as_object, claude_prompt, codex_prompt, codex_response_prompt, codex_text,
                     injected_codex_context, text_of)
from report_output import require_distinct_output, write_report
from session_events import (claude_finished, claude_model_response, claude_response_id, claude_sdk_entrypoint,
                            claude_tool_id, codex_automated, codex_usage_snapshot, turn_bounds)

# USD per 1M tokens at public list prices, dated snapshot.
# fresh = uncached input, cached = cache read, write_5m / write_1h = cache writes
# (OpenAI does not bill cache writes), output includes reasoning / thinking.
PRICE_DATE = "2026-10-04"


def _openai(fresh, cached, output):
    return {"fresh": fresh, "cached": cached, "write_5m": 0.0, "write_1h": 0.0, "output": output}


def _anthropic(fresh, output, read, write_5m):
    return {"fresh": fresh, "cached": read, "write_5m": write_5m, "write_1h": fresh * 2, "output": output}


PRICES = {
    "gpt-6.1-sol": _openai(2.0, 0.1, 10.0),
    "gpt-6-astra": _openai(10.0, 1.0, 50.0),
    "gpt-6-luna": _openai(0.1, 0.01, 0.5),
    "gpt-5.6-sol": _openai(4.0, 0.4, 20.0),
    "gpt-5.3-codex": _openai(1.75, 0.175, 14.0),
    "claude-opus-5-5": _anthropic(4.0, 20.0, 0.2, 5.0),
    "claude-sonnet-5-5": _anthropic(2.0, 10.0, 0.2, 2.5),
    "claude-sonnet-5": _anthropic(2.0, 10.0, 0.2, 2.5),
    "claude-opus-5": _anthropic(5.0, 25.0, 0.5, 6.25),
    "claude-opus-4-8": _anthropic(5.0, 25.0, 0.5, 6.25),
    "claude-sonnet-4-6": _anthropic(3.0, 15.0, 0.3, 3.75),
    "claude-sonnet-4-5": _anthropic(3.0, 15.0, 0.3, 3.75),
    "claude-haiku-4-5": _anthropic(1.0, 5.0, 0.1, 1.25),
}
CONTEXT_LABELS = [
    ("## Memory", "memory instructions"),
    ("You are `/root`", "multi-agent role"),
    ("<multi_agent_mode>", "multi-agent switch"),
    ("<recommended_plugins>", "recommended plugins"),
    ("<permissions", "permission rules"),
    ("<environment_context>", "environment"),
    ("# AGENTS.md", "AGENTS.md"),
    ("<user_instructions>", "user instructions"),
]


def price_for(model):
    if not model:
        return None
    base = re.sub(r"-\d{8}$", "", model)
    return PRICES.get(base)


def ts(s):
    instant = datetime.fromisoformat(s.replace("Z", "+00:00"))
    # Offset-free timestamps in a portable export must not inherit the reader's TZ.
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.timestamp()


# Code-signing identities carry a real name and an Apple team ID.
SIGNING = re.compile(r"(Developer ID (Application|Installer)|Apple (Development|Distribution)|Mac Developer|"
                     r"3rd Party Mac Developer (Application|Installer)|iPhone (Developer|Distribution)): [^\n\"'()]+\([A-Z0-9]{10}\)")


def git_identity():
    """The local git name and email, which often appear in logs (commit output, signing)."""
    words = []
    for key in ("user.name", "user.email"):
        try:
            out = subprocess.run(["git", "config", "--global", key], capture_output=True, text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            out = ""
        if len(out) >= 3:
            words.append(out)
    return words


class Redactor:
    def __init__(self, repo, home, words=()):
        self.repo = repo.rstrip("/") if repo else None
        self.home = home.rstrip("/")
        # Temp and project directories often embed the username (e.g. "-Users-alice-code").
        self.user = Path(self.home).name
        self.words = sorted({w for w in words if w and len(w) >= 3}, key=len, reverse=True)

    def path(self, text):
        text = text.replace("file://", "")
        if self.repo:
            # macOS reports /tmp and /var under /private; match either spelling.
            plain = re.sub(r"^/private(?=/(tmp|var)/)", "", self.repo)
            for variant in sorted({self.repo, plain, "/private" + plain}, key=len, reverse=True):
                text = text.replace(variant, "/repo")
        text = text.replace("/private/tmp/", "/tmp/").replace("/private/var/", "/var/").replace(self.home, "~")
        text = SIGNING.sub("<signing identity>", text)
        for w in self.words:
            text = text.replace(w, "<redacted>")
        if len(self.user) >= 3:
            text = re.sub(rf"(?<![A-Za-z0-9]){re.escape(self.user)}(?![A-Za-z0-9])", "<user>", text)
        return text

    def clean(self, text, where):
        text = self.path(text)
        hit = SECRET.search(text)
        if hit:
            sys.exit(f"{where}: possible secret or email. Redact the session by hand first.")
        return text

    def command_fields(self, cmd):
        """Preserve display text, without inventing equality for hidden arguments."""
        shown = self.clean(cmd, "command")
        fields = {"cmd": shown}
        if shown.strip() != cmd.strip():
            fields["cmd_redacted"] = True
        return fields

    def personal(self, cmd):
        """True when a command or path touches files under home but outside the repo."""
        return bool(re.search(r"(^|[\s'\"=])~/", self.path(cmd)))


def new_step():
    return {"reasoning_blocks": 0, "messages": [], "calls": []}


def new_call(tool):
    return {"tool": tool, "commands": [], "edits": [], "other": []}


# ---------------------------------------------------------------- Codex
def command_seconds(duration):
    """A missing Codex timing is unknown, while a recorded zero is measurable."""
    if not isinstance(duration, dict) or not ("secs" in duration or "nanos" in duration):
        return None
    seconds, nanos = duration.get("secs", 0), duration.get("nanos", 0)
    # Serialized Rust Duration uses unsigned integer seconds and subsecond nanos.
    if (type(seconds) is not int or not 0 <= seconds < 2**64
            or type(nanos) is not int or not 0 <= nanos < 1_000_000_000):
        return None
    return round(seconds + nanos / 1e9, 2)


def codex_command_output(item, r, cmd):
    """Prefer the merged stream; separate streams carry no interleaving information."""
    streams = []
    for key in ("aggregated_output", "stdout", "stderr"):
        value = item.get(key)
        if isinstance(value, str) and value:
            streams.append((key, value))
            if key == "aggregated_output":
                break
    size = sum(len(value) for _, value in streams)
    if r.personal(cmd):
        return size, None
    if len(streams) == 2:
        # Give both streams room in the bounded preview, even on noisy commands.
        excerpt = "\n".join(f"{key}:\n{preview(value, 6, 2)}" for key, value in streams)
    else:
        excerpt = preview(streams[0][1]) if streams else ""
    return size, r.clean(excerpt, "command output")


def parse_codex(rows, r):
    meta = next(x["payload"] for x in rows if x["type"] == "session_meta")
    turn = next((x["payload"] for x in rows if x["type"] == "turn_context"), {})
    start = next((x for x in rows if (x.get("payload") or {}).get("type") == "task_started"), rows[0])
    if not r.repo:
        cwd = next((value for value in (turn.get("cwd"), meta.get("cwd")) if usable_cwd(value)), "")
        # Recover from malformed opening metadata without applying a later
        # project's directory to work already recorded in the session.
        if not cwd:
            for row in rows:
                if row["type"] not in ("session_meta", "turn_context"):
                    break
                if row["type"] == "turn_context":
                    value = (row.get("payload") or {}).get("cwd")
                    if usable_cwd(value):
                        cwd = value
                        break
        r.repo = cwd.rstrip("/") or None
    model = turn.get("model") or "unknown"
    t0 = ts(start["timestamp"])
    context = [{"label": "Codex system prompt", "chars": len(meta.get("base_instructions", {}).get("text", ""))}]
    world = next((x["payload"].get("state", {}) for x in rows if x["type"] == "world_state"), {})
    for key in ("agents_md", "host_skills", "skills", "permissions", "environments"):
        if world.get(key):
            context.append({"label": f"world_state.{key}", "chars": len(json.dumps(world[key], ensure_ascii=False))})

    task, steps, events = None, [], []
    turn_model, turn_numbers, prompts, saw_items = {}, {}, [], False
    usage_snapshot = False
    # Usage records define steps. Buffer response activity by its recorded turn;
    # a delayed measurement must not collect another request's reply or tools.
    pending, last_steps, open_calls = {}, {}, {}

    def activity(turn_id):
        if turn_id not in pending:
            pending[turn_id] = new_step()
        return pending[turn_id]

    def append_tail(target, buffered):
        target["messages"].extend(buffered["messages"])
        target["calls"].extend(buffered["calls"])
        target["reasoning_blocks"] += buffered["reasoning_blocks"]

    # Preserve directory equality for test comparisons without exporting the path.
    command_directories = {}
    awaiting_output = {"function_call": {}, "custom_tool_call": {}}
    calls_by_id = {}
    current_window, turn_windows = None, {}
    current_turn_id = None
    identified_turns = False
    pending_prompt_index = None
    prompt_indices, modern_turns, response_prompts = {}, set(), {}

    def mark_identified_turn():
        nonlocal identified_turns
        identified_turns = True
        # The anonymous model belongs to the previous anonymous segment only.
        # A fresh anonymous context may establish a new model after this turn.
        turn_model.pop(None, None)

    for x in rows:
        p = x.get("payload") or {}
        t, pt = x["type"], p.get("type")
        if t == "event_msg" and pt == "task_started":
            if not identified_turns and p.get("turn_id") is not None and steps and None in pending:
                # A new identified request ends the legacy positional segment.
                append_tail(steps[-1], pending.pop(None))
            pending_prompt_index = None
            current_turn_id = p.get("turn_id")
            current_window = p.get("model_context_window", current_window)
            if current_turn_id is not None:
                mark_identified_turn()
                turn_windows[current_turn_id] = current_window
        if t == "turn_context":
            if p.get("turn_id") is not None:
                # An opening context row can identify preceding anonymous items.
                if not identified_turns and None in pending and p["turn_id"] not in pending:
                    pending[p["turn_id"]] = pending.pop(None)
                    if None in open_calls:
                        open_calls[p["turn_id"]] = open_calls.pop(None)
                current_turn_id = p["turn_id"]
                mark_identified_turn()
                if pending_prompt_index is not None:
                    prompt_indices.setdefault(current_turn_id, pending_prompt_index)
                    pending_prompt_index = None
            # A context row may omit the active turn ID or its model. Only an
            # observed model updates that turn's pricing and cache evidence.
            if p.get("model"):
                turn_model[current_turn_id] = p["model"]
        if t == "event_msg" and pt in ("task_complete", "turn_aborted"):
            if p.get("turn_id") in (None, current_turn_id):
                current_turn_id = None
                pending_prompt_index = None
        # Newer Codex logs the prompt as an item_completed UserMessage, older ones as user_message.
        msg = None
        row_turn_id = p.get("turn_id") if p.get("turn_id") is not None else current_turn_id
        modern = t == "event_msg" and pt == "item_completed" and (p.get("item") or {}).get("type") == "UserMessage"
        if modern:
            msg = codex_prompt(x)
            # Non-text, blank or injected items are not evidence of a prompt.
            # Keep the legacy fallback available when there is no turn ID.
            saw_items = saw_items or bool(msg)
        elif t == "event_msg" and pt == "user_message" and (row_turn_id is not None or not saw_items):
            msg = codex_prompt(x)
        elif (t == "response_item" and pt == "message" and p.get("role") == "user"
              and isinstance(row_turn_id, str) and row_turn_id.strip()
              and row_turn_id not in prompt_indices and row_turn_id not in response_prompts):
            # Some exports omit the prompt event. Keep the first usable response
            # copy per identified turn, without shifting legacy positional labels.
            if fallback := codex_response_prompt(x):
                response_prompts[row_turn_id] = r.clean(preview(fallback, 12, 2), "user message")
        if msg:
            prompt = r.clean(preview(msg, 12, 2), "user message")
            if row_turn_id is None:
                pending_prompt_index = len(prompts)
                prompts.append(prompt)
            else:
                # Older and newer event envelopes can coexist. Use one
                # prompt per recorded turn, preferring its modern envelope.
                mark_identified_turn()
                if row_turn_id not in prompt_indices:
                    prompt_indices[row_turn_id] = len(prompts)
                    prompts.append(prompt)
                elif modern and row_turn_id not in modern_turns:
                    prompts[prompt_indices[row_turn_id]] = prompt
                if modern:
                    modern_turns.add(row_turn_id)
        if t == "response_item" and pt == "message" and p.get("role") in ("developer", "user") and task is None:
            text = codex_text(p.get("content"))
            injected = injected_codex_context(text)
            if p["role"] == "user" and not injected:
                if text.strip():
                    task = r.clean(text, "task")
            else:
                label = next((name for prefix, name in CONTEXT_LABELS if text.lstrip().startswith(prefix)),
                             f"{p['role']} message")
                context.append({"label": label, "chars": len(text)})
        elif t == "response_item" and pt == "reasoning":
            activity(row_turn_id)["reasoning_blocks"] += 1
        elif t == "response_item" and pt == "message" and p.get("role") == "assistant":
            activity(row_turn_id)["messages"].append(r.clean(codex_text(p.get("content")), "assistant message"))
        elif t == "response_item" and pt in ("custom_tool_call_output", "function_call_output"):
            # Each output envelope names its invocation family. Even a missing
            # ID can only refer to a call in that family.
            pending_outputs = awaiting_output[pt.removesuffix("_output")]
            call_id = p.get("call_id")
            if call_id is None:
                call = pending_outputs.popitem()[1] if len(pending_outputs) == 1 else None
            else:
                call = pending_outputs.pop(call_id, None) if isinstance(call_id, str) else None
            if call is None:
                continue
            text = codex_text(p["output"]) \
                if isinstance(p.get("output"), list) else str(p.get("output", ""))
            cut = re.search(r"original token count: (\d+)", text)
            if cut:
                call["truncated_from_tokens"] = int(cut.group(1))
        elif t == "response_item" and pt in ("custom_tool_call", "function_call"):
            open_calls[row_turn_id] = open_call = new_call(p.get("name"))
            call_id = p.get("call_id")
            awaiting_output[pt][call_id if isinstance(call_id, str) else object()] = open_call
            if isinstance(call_id, str) and call_id.strip():
                calls_by_id[call_id] = open_call
            # exec scripts may call tools other than exec_command; keep their names.
            for name, call_args in re.findall(r"tools\.(\w+)\((\{.*?\})\)", p.get("input") or "", re.S):
                if name == "write_stdin":
                    polled = re.search(r'chars\s*:\s*""', call_args) is not None
                    open_call["other"].append({"type": "wait" if polled else "stdin"})
                elif name not in ("exec_command", "apply_patch"):
                    open_call["other"].append({"type": name})
            if pt == "function_call" and p.get("name") not in ("exec", "exec_command"):
                open_call["other"].append({"type": p.get("name")})
            activity(row_turn_id)["calls"].append(open_call)
        elif t == "event_msg" and pt == "item_completed" and (p.get("item") or {}).get("type") == "ContextCompaction":
            instant = ts(x["timestamp"])
            t0 = min(t0, instant)
            events.append({"type": "compaction", "t": instant, "after_step": len(steps)})
        elif t == "event_msg" and pt == "item_completed":
            item = p.get("item") or {}
            kind = item.get("type")
            # Direct command and patch completions carry the invocation ID, even
            # after its response output was consumed. Nested wrapper events and
            # older logs may lack a matching ID; keep their enclosing call.
            owner = open_calls.get(row_turn_id)
            if kind in ("CommandExecution", "FileChange"):
                item_id = item.get("id")
                if isinstance(item_id, str):
                    owner = calls_by_id.get(item_id, owner)
            if owner is None:
                continue
            if kind == "CommandExecution":
                cmd = " && ".join(c.get("cmd", "") for c in item.get("parsed_cmd", [])) or " ".join(item.get("command", []))
                size, output = codex_command_output(item, r, cmd)
                cwd = item.get("cwd")
                command = {
                    **r.command_fields(cmd),
                    "types": sorted({c.get("type", "unknown") for c in item.get("parsed_cmd", [])}),
                    "exit_code": item.get("exit_code"),
                    "seconds": command_seconds(item.get("duration")),
                    "output_chars": size, "output": output,
                }
                if usable_cwd(cwd):
                    command["cwd_id"] = command_directories.setdefault(cwd, len(command_directories) + 1)
                owner["commands"].append(command)
            elif kind == "FileChange":
                # The event is complete even when the patch itself was declined or failed.
                # Older exports omit the optional patch status.
                status = item.get("status")
                if status is not None and status != "completed":
                    outcome = status if status in ("declined", "failed") else "unconfirmed"
                    owner["other"].append({"type": f"FileChange ({outcome})"})
                    continue
                for path, change in (item.get("changes") or {}).items():
                    owner["edits"].append(codex_edit(r, path, change))
            elif kind in ("McpToolCall", "SubAgentActivity", "ImageView", "Extension"):
                # Named tool calls were already recorded from the script; keep only unnamed ones.
                if not any(o["type"] not in ("wait", "stdin") for o in owner["other"]):
                    owner["other"].append({"type": kind})
        elif t == "event_msg" and pt == "token_count" and not steps and not usage_snapshot:
            usage_snapshot = codex_usage_snapshot(x)
        elif t == "token_usage_record":
            u = p["usage"]
            # A usage record can omit the ID already established by the lifecycle.
            turn_id = row_turn_id
            turn_number = turn_numbers.setdefault(turn_id, len(turn_numbers) + 1)
            # A legacy prefix may lack lifecycle IDs. Attach its pending
            # request to the next measured turn rather than discard it
            # if later rows start supplying explicit identities.
            if pending_prompt_index is not None:
                if turn_id is not None:
                    prompt_indices.setdefault(turn_id, pending_prompt_index)
                pending_prompt_index = None
            # Older exports can identify the turn only on the usage record.
            # Keep their positional fallback when there is no identified lifecycle.
            owner = turn_id if turn_id in pending or identified_turns else None
            buffered = pending.pop(owner, None)
            instant = ts(x["timestamp"])
            # A partial or mixed-format replay can retain calls before its first task_started.
            t0 = min(t0, instant)
            # Older exports may identify a turn only on its usage rows. In that
            # format an already observed anonymous context can supply the model.
            # Never borrow another identified turn's rate, even for delayed usage.
            fallback_model = turn_model.get(None, "unknown") if not identified_turns else "unknown"
            steps.append({"step": None, "t_abs": instant, "turn": turn_number,
                          "model": turn_model.get(turn_id, fallback_model),
                          "_context_window": turn_windows.get(turn_id, current_window),
                          "input": u["input_tokens"], "cached": u["cached_input_tokens"],
                          "write_5m": 0, "write_1h": 0, "output": u["output_tokens"],
                          "reasoning": u["reasoning_output_tokens"], "cache_reason": None, **(buffered or new_step())})
            last_steps[turn_id] = steps[-1]
    # The replay ends at the latest displayed observation or matching terminal.
    # Delayed usage and compaction records do not extend active turn time.
    end = max((s["t_abs"] for s in steps), default=None)
    for event in events:
        if end is None or event["t"] > end:
            end = event["t"]
        event["t"] = round(event["t"] - t0, 1)
    if not steps and usage_snapshot:
        raise SystemExit("Codex token_count snapshots were found without per-call token_usage_record entries. "
                         "A step-by-step replay cannot be reconstructed from cumulative snapshots.")
    # A metadata-only or interrupted request can genuinely have no recorded
    # calls. Recorded response activity without any measured step is different.
    if not steps and any(buf["calls"] or buf["reasoning_blocks"] or
                         any(msg.strip() for msg in buf["messages"])
                         for buf in pending.values()):
        raise SystemExit("Codex response activity was found without per-call token_usage_record entries. "
                         "A step-by-step replay cannot be reconstructed without measured calls.")
    omitted = False
    for turn_id, buffered in pending.items():
        target = last_steps.get(turn_id)
        if turn_id is None and not identified_turns and steps:
            target = steps[-1]
        if target is None:
            omitted = True
            continue
        append_tail(target, buffered)
    if omitted:
        print("Codex activity without a measured call in its turn was omitted from the replay.", file=sys.stderr)
    # Summarize lifecycle order, elapsed intervals and timestamp extrema together.
    active, open_at, last_ts = None, None, None
    latest_turn_id = None
    terminal = None
    for x in rows:
        kind = (x.get("payload") or {}).get("type") if x["type"] == "event_msg" else None
        stamp = x.get("timestamp")
        if stamp or kind in ("task_started", "task_complete", "turn_aborted"):
            instant = ts(x["timestamp"])
            if last_ts is None or instant > last_ts:
                last_ts = instant
            if kind == "task_started":
                open_at = instant
                latest_turn_id = x["payload"].get("turn_id")
                terminal = None
            elif kind in ("task_complete", "turn_aborted"):
                terminal_turn_id = x["payload"].get("turn_id")
                # A delayed terminal for a preceding identified turn cannot
                # replace the current outcome, including after the turn closed.
                if (latest_turn_id is not None
                        and terminal_turn_id is not None and terminal_turn_id != latest_turn_id):
                    continue
                if open_at is not None:
                    active = (0.0 if active is None else active) + (instant - open_at)
                    open_at = None
                if end is None or instant > end:
                    end = instant
                terminal = kind
    return {
        "agent": "Codex CLI", "agent_version": meta.get("cli_version"), "originator": meta.get("originator"),
        "model": model, "context_window": (start.get("payload") or {}).get("model_context_window"),
        "last_ts": last_ts,
        "t0": t0, "end": end, "active_s": active,
        "finished": terminal == "task_complete", "aborted": terminal == "turn_aborted",
        "automated": codex_automated(meta),
        "task": task, "prompts": prompts, "context": context, "steps": steps,
        "turn_prompts": {number: (prompts[prompt_indices[turn_id]] if turn_id in prompt_indices
                                  else response_prompts.get(turn_id))
                         for turn_id, number in turn_numbers.items()}
                        if identified_turns or response_prompts else None,
        "events": events, "long_gap_s": 1800,  # OpenAI: GPT-5.6+ cached prefixes stay reusable 30 min after last use
    }


# ---------------------------------------------------------------- Claude Code
def claude_tool(r, block, result, structured):
    """Turn one tool_use block and its result into a call entry."""
    name, inp = block.get("name"), block.get("input") or {}
    call = new_call(name)
    out = text_of(result.get("content")) if result else ""
    failed = bool(result and result.get("is_error"))
    if name == "Bash":
        cmd = inp.get("command", "")
        background_id = (structured or {}).get("backgroundTaskId")
        # Background receipts and interrupted commands do not establish a successful exit.
        backgrounded = isinstance(background_id, str) and bool(background_id.strip())
        interrupted = (structured or {}).get("interrupted") is True
        exit_code = 1 if failed else 0 if result and not (backgrounded or interrupted) else None
        call["commands"].append({
            **r.command_fields(cmd), "types": ["unknown"],
            "exit_code": exit_code, "seconds": None,
            "output_chars": len(out), "output": None if r.personal(cmd) else r.clean(preview(out), "command output"),
        })
    elif name in ("Read", "Grep", "Glob"):
        target = inp.get("file_path") or inp.get("path") or inp.get("pattern") or ""
        shown = f"{name} {target}" + (f"  /{inp['pattern']}/" if name == "Grep" and inp.get("pattern") else "")
        personal = r.personal(target) or outside_repo(target, r.repo, r.home)
        call["commands"].append({
            "cmd": r.clean(shown, "read target") if not personal else f"{name} (file outside the repo)",
            "types": ["read" if name == "Read" else "search"],
            "exit_code": (1 if failed else 0) if result else None, "seconds": None,
            "output_chars": len(out), "output": None if personal else r.clean(preview(out), "read output"),
        })
    elif name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        if result is None:
            # An interrupted log may contain the request but no outcome.
            call["other"].append({"type": name + " (unconfirmed)"})
            return call
        if failed:
            # A rejected file action is not evidence of a completed change.
            call["other"].append({"type": name + " (failed)"})
            return call
        path = inp.get("file_path") or inp.get("notebook_path") or ""
        patch = (structured or {}).get("structuredPatch") or []
        diff = "\n".join(l for h in patch for l in h.get("lines", []))
        overwrite = (name == "Write" and structured and structured.get("type") == "update"
                     and structured.get("filePath") == path)
        if overwrite and not diff:
            # No hunks can mean unchanged, a skipped large file, or a timed-out
            # diff. The proposed body is never a list of added lines here.
            original = structured.get("originalFile")
            if isinstance(original, str) and original == structured.get("content"):
                call["other"].append({"type": "Write (unchanged)"})
            else:
                call["edits"].append(edit_summary(r, path, "update", "", None, None))
        elif not diff and name == "Write":
            # A creation can be modified at approval time. Prefer the returned
            # contents (even an empty file) only when the result names this path.
            content = inp.get("content") or ""
            if (structured and structured.get("type") == "create" and structured.get("filePath") == path
                    and isinstance(structured.get("content"), str)):
                content = structured["content"]
            call["edits"].append(write_edit(r, path, content))
        else:
            change = "create" if name == "Write" and not overwrite else "update"
            call["edits"].append(edit(r, path, change, diff, hunk_lines=True))
    elif name in ("Agent", "Task"):
        call["other"].append({"type": "subagent"})
    else:
        call["other"].append({"type": name})
    return call


def parse_claude(rows, r):
    rows = [x for x in rows if isinstance(x, dict)]
    first = next((x for x in rows if x.get("cwd")), {})
    if not r.repo:
        cwd = next((x["cwd"] for x in rows if usable_cwd(x.get("cwd"))), "")
        r.repo = cwd.rstrip("/") or None
    results, call_paths, ambiguous, grouped = {}, {}, set(), []

    def record_result(block, detail):
        tool_id = claude_tool_id(block.get("tool_use_id"))
        if tool_id is not None:
            receipt = (block, detail)
            if tool_id in results and results[tool_id] != receipt:
                ambiguous.add(tool_id)
            results[tool_id] = receipt

    for x in rows:
        message = x.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), list):
            continue
        if claude_model_response(x):
            for c in message["content"]:
                if isinstance(c, dict) and c.get("type") == "tool_use":
                    tool_id = claude_tool_id(c.get("id"))
                    if tool_id is not None:
                        if tool_id in call_paths:
                            ambiguous.add(tool_id)
                        inp = as_object(c.get("input"))
                        call_paths[tool_id] = (inp.get("file_path") or inp.get("notebook_path")
                                               if c.get("name") in ("Edit", "MultiEdit", "NotebookEdit", "Write") else None)
        elif x.get("type") == "user":
            blocks = [c for c in message["content"] if isinstance(c, dict) and c.get("type") == "tool_result"]
            detail = x.get("toolUseResult")
            detail = detail if isinstance(detail, dict) else None
            if len(blocks) > 1 and detail and "structuredPatch" in detail:
                grouped.append((blocks, detail))
            else:
                for c in blocks:
                    record_result(c, detail)
    # One row-level patch cannot measure every operation in a grouped receipt.
    # Resolve it only after all calls are known, including out-of-order exports.
    for blocks, detail in grouped:
        ids = [claude_tool_id(c.get("tool_use_id")) for c in blocks]
        path = detail.get("filePath")
        owner = None
        if isinstance(path, str) and path.strip() and all(i in call_paths and i not in ambiguous for i in ids):
            matches = [i for i in ids if call_paths[i] == path]
            if len(matches) == 1:
                owner = matches[0]
        for c, i in zip(blocks, ids):
            record_result(c, detail if i == owner else None)
    # A reused invocation ID or conflicting receipts cannot establish an outcome.
    for tool_id in ambiguous:
        results.pop(tool_id, None)

    context, task, steps, events = [], None, [], []
    by_id, turn, seen_assistant, version, model = {}, 0, False, None, None
    turn_start, turn_end, prompts = {}, {}, []
    for x in rows:
        t = x.get("type")
        version = version or x.get("version")
        if t == "attachment" and not seen_assistant:
            a = as_object(x.get("attachment"))
            context.append({"label": f"attachment.{a.get('type', 'unknown')}", "chars": len(json.dumps(a, ensure_ascii=False))})
        elif t == "system" and x.get("subtype") == "compact_boundary":
            events.append({"type": "compaction", "t": ts(x["timestamp"]), "after_step": len(steps)})
        elif t == "user":
            text = claude_prompt(x)
            if text:
                turn += 1
                turn_start[turn] = ts(x["timestamp"])
                prompts.append(r.clean(preview(text, 12, 2), "user message"))
                if task is None:
                    task = r.clean(text, "task")
        elif claude_model_response(x):
            m = x["message"]
            seen_assistant = True
            sid = claude_response_id(x)
            u = m.get("usage") or {}
            # Without a response identifier there is no evidence that two rows are fragments.
            step = by_id.get(sid) if sid else None
            response_stamp = ts(x["timestamp"])
            if step is None:
                # A partial export can start in the middle of an earlier turn.
                # Reserve that turn before the first recorded user request.
                turn = max(turn, 1)
                step = {"step": None, "t_abs": response_stamp, "turn": turn, "model": m.get("model"),
                        "input": 0, "cached": 0, "write_5m": None, "write_1h": None, "output": 0, "reasoning": 0,
                        "cache_reason": None, **new_step()}
                if sid:
                    by_id[sid] = step
                steps.append(step)
            # One API call retains its first timestamp in the replay, but
            # later response fragments are still observed work in its turn.
            n = step["turn"]
            turn_end[n] = max(turn_end.get(n, response_stamp), response_stamp)
            # Metadata can arrive on later fragments of the same response.
            step["model"] = step["model"] or m.get("model")
            model = model or step["model"]
            # Null counters are missing measurements, unlike explicit zeros.
            step.setdefault("_usage_fields", set()).update(key for key, value in u.items() if value is not None)
            input_tokens, output_tokens = u.get("input_tokens"), u.get("output_tokens")
            # One API response is logged as several lines with the same usage; keep the maximum.
            cc = u.get("cache_creation") or {}
            step["_writes"] = max(step.get("_writes", 0), u.get("cache_creation_input_tokens") or 0)
            step["fresh_in"] = max(step.get("fresh_in", 0), 0 if input_tokens is None else input_tokens)
            step["cached"] = max(step["cached"], u.get("cache_read_input_tokens") or 0)
            for key, field in (("ephemeral_5m_input_tokens", "write_5m"), ("ephemeral_1h_input_tokens", "write_1h")):
                count = cc.get(key)
                if count is not None:  # an explicit zero is a measurement
                    step[field] = max(step[field] or 0, count)
            step["output"] = max(step["output"], 0 if output_tokens is None else output_tokens)
            step["reasoning"] = max(step["reasoning"], (u.get("output_tokens_details") or {}).get("thinking_tokens") or 0)
            reason = ((m.get("diagnostics") or {}).get("cache_miss_reason") or {}).get("type")
            step["cache_reason"] = step["cache_reason"] or reason
            for block in m.get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "thinking":
                    step["reasoning_blocks"] += 1
                elif block.get("type") == "text":
                    text = block.get("text")
                    if isinstance(text, str) and text.strip():
                        step["messages"].append(r.clean(text, "assistant message"))
                elif block.get("type") == "tool_use":
                    result, detail = results.get(claude_tool_id(block.get("id")), (None, None))
                    step["calls"].append(claude_tool(r, block, result, detail))
    for s in steps:
        # Resolve a missing lifetime from the aggregate after all fragments.
        # Aggregate-only legacy reports retain the default five-minute lifetime.
        aggregate = s.pop("_writes")
        if s["write_1h"] is None:
            s["write_1h"] = max(0, aggregate - s["write_5m"]) if s["write_5m"] is not None else 0
        if s["write_5m"] is None:
            s["write_5m"] = max(0, aggregate - s["write_1h"])
        s["input"] = s.pop("fresh_in") + s["cached"] + s["write_5m"] + s["write_1h"]
    intervals = []
    for n, (first_step, last_step) in turn_bounds(steps):
        # A lone response with no recorded request has no interval to measure.
        start = turn_start.get(n)
        if start is None:
            if first_step is last_step:
                continue
            start = first_step["t_abs"]
        if turn_end[n] >= start:
            intervals.append((start, turn_end[n]))
    # Delayed response fragments can overlap a later request. Measure the
    # union, excluding idle gaps and without counting the same time twice.
    active, covered_until = None, None
    for start, end in sorted(intervals):
        boundary = start if covered_until is None else max(start, covered_until)
        active = (0.0 if active is None else active) + max(0.0, end - boundary)
        covered_until = end if covered_until is None else max(end, covered_until)
    earliest = latest = None
    for row in rows:
        if stamp := row.get("timestamp"):
            value = ts(stamp)
            if earliest is None or value < earliest:
                earliest = value
            if latest is None or value > latest:
                latest = value
    t0 = min([steps[0]["t_abs"]] + list(turn_start.values())) if steps else (earliest if earliest is not None else 0)
    # A partial transcript can record compaction before its first visible turn.
    if steps and events:
        t0 = min(t0, min(event["t"] for event in events))
    for e in events:
        e["t"] = round(e["t"] - t0, 1)

    def current_response(sid):
        return sid not in by_id or by_id[sid]["turn"] == turn

    sdk = claude_sdk_entrypoint(rows)
    originator = first.get("entrypoint")
    if sdk and not originator:
        originator = sdk
    return {
        "agent": "Claude Code", "agent_version": version, "originator": originator,
        "model": model or "unknown", "context_window": None, "t0": t0, "end": latest,
        "active_s": active, "prompts": prompts, "last_ts": latest,
        # Keep the first observed request as the task, but only attach it to
        # the turn it started, even if earlier assistant steps lack a prompt.
        "turn_prompts": dict(zip(turn_start, prompts)) if prompts and 1 not in turn_start else None,
        "finished": claude_finished(rows, current_response),
        "automated": bool(sdk or first.get("isSidechain")),
        "task": task, "context": context, "steps": steps, "events": events,
        "long_gap_s": 3600,  # Claude Code writes 1-hour cache entries
    }


# ---------------------------------------------------------------- shared
def same_recorded_model(left, right):
    """Return None when the log cannot establish whether the model changed."""
    if any(not isinstance(name, str) or name.strip() in ("", "unknown") for name in (left, right)):
        return None
    return left == right


def cache_event(s, prev, nxt, compacted, shared, long_gap, pr):
    """shared: tokens cached on the session's first call, i.e. the prefix every session
    shares (system prompt and tool definitions). Hitting only that much means this
    conversation's own cache was gone. Anthropic logs a reason for some misses."""
    if prev is None:
        if s["input"] and s["cached"] < 0.5 * s["input"]:
            return {"type": "cold_start", "extra_cost_usd": None, "reported_reason": s["cache_reason"]}
        return None
    expected = min(prev["input"], s["input"])
    if s["input"] < 1024 or s["cached"] >= 0.5 * expected:
        return None
    gap = s["t"] - prev["t"]
    same_model = same_recorded_model(s["model"], prev["model"])
    kind = ("model_switch" if same_model is False else
            "after_compaction" if compacted else
            "long_gap" if gap > long_gap else
            "low_reuse" if same_model is None else
            "server_miss" if s["cached"] <= shared + 128 else
            "prefix_changed")
    extra = (expected - s["cached"]) * (pr["fresh"] - pr["cached"]) / 1e6 if pr else None
    return {
        "type": kind,
        "reported_reason": s["cache_reason"],
        "gap_s": round(gap, 1),
        "expected_cached": expected,
        "prev_hit_pct": round(100 * prev["cached"] / prev["input"], 1) if prev["input"] else None,
        "next_hit_pct": round(100 * nxt["cached"] / nxt["input"], 1) if nxt and nxt["input"] else None,
        # A successor on a different or unidentified model can report hits
        # without demonstrating recovery for the model that missed.
        "recovered_next": bool(nxt and nxt["input"] > 0
                               and same_recorded_model(s["model"], nxt["model"]) is True
                               and nxt["cached"] >= 0.8 * min(s["input"], nxt["input"])),
        "same_model": same_model,
        "extra_cost_usd": extra,
    }


def finish(parsed):
    steps, events, window = parsed["steps"], parsed["events"], parsed["context_window"]
    t0 = parsed["t0"]
    models = sorted({s["model"] for s in steps if s["model"]})
    prices = {m: price_for(m) for m in models}
    for i, s in enumerate(steps):
        s["step"] = i + 1
        s["t"] = round(s.pop("t_abs") - t0, 1)
        s["fresh"] = s["input"] - s["cached"]
        # Claude usage may be absent; explicit zero counters are still measurements.
        fields = s.pop("_usage_fields", None)
        measured = fields is None or {"input_tokens", "output_tokens"} <= fields
        pr = prices.get(s["model"]) if measured else None
        s["cost_usd"] = None if not pr else (
            (s["fresh"] - s["write_5m"] - s["write_1h"]) * pr["fresh"] + s["cached"] * pr["cached"]
            + s["write_5m"] * pr["write_5m"] + s["write_1h"] * pr["write_1h"] + s["output"] * pr["output"]) / 1e6
    # Native parsers reserve the first key, so no dictionary needs copying.
    # Preserve the readable field order for hand-built records as well.
    for i, s in enumerate(steps):
        if next(iter(s)) != "step":
            steps[i] = {"step": s.pop("step"), **s}
    tot = {k: sum(s[k] for s in steps) for k in ("input", "cached", "fresh", "write_5m", "write_1h", "output", "reasoning")}
    tot["cache_write"] = tot["write_5m"] + tot["write_1h"]
    end, active = parsed["end"], parsed.get("active_s")
    commands = failed_commands = lines_added = lines_removed = 0
    edited_paths = set()
    for step in steps:
        for call in step["calls"]:
            commands += len(call["commands"])
            failed_commands += sum(m["exit_code"] not in (0, None) for m in call["commands"])
            for e in call["edits"]:
                edited_paths.add(e["path"])
                if lines_added is not None:
                    lines_added = None if e["added"] is None else lines_added + e["added"]
                if lines_removed is not None:
                    lines_removed = None if e["removed"] is None else lines_removed + e["removed"]
    derived = {
        "steps": len(steps),
        "duration_s": round(end - t0, 1) if end is not None else None,
        "active_s": round(active, 1) if active is not None else None,
        "commands": commands,
        "failed_commands": failed_commands,
        "files_edited": len(edited_paths),
        "lines_added": lines_added,
        "lines_removed": lines_removed,
        "tokens": tot,
        "cache_hit_pct": round(100 * tot["cached"] / tot["input"], 1) if tot["input"] else None,
        "first_input": steps[0]["input"] if steps else None,
        "max_input": max((s["input"] for s in steps), default=None),
        "max_window_pct": None,
        "context_chars": sum(c["chars"] for c in parsed["context"]),
        "compactions": len(events),
    }
    # Only show a session total when every step could be priced.
    priced = bool(steps) and all(s["cost_usd"] is not None for s in steps)
    total = 0.0
    if priced:
        parts = {"fresh": 0.0, "cache_write": 0.0, "cached": 0.0, "output": 0.0}
        for s in steps:
            pr = prices[s["model"]]
            parts["fresh"] += (s["fresh"] - s["write_5m"] - s["write_1h"]) * pr["fresh"] / 1e6
            parts["cache_write"] += (s["write_5m"] * pr["write_5m"] + s["write_1h"] * pr["write_1h"]) / 1e6
            parts["cached"] += s["cached"] * pr["cached"] / 1e6
            parts["output"] += s["output"] * pr["output"] / 1e6
        total = sum(parts.values())
        derived["cost_usd"] = {k: round(v, 4) for k, v in parts.items()} | {"total": round(total, 4)}
        derived["cost_pct"] = {k: round(100 * v / total, 1) if total else 0.0 for k, v in parts.items()}
        base = tot["input"] + tot["output"]
        volumes = {"fresh": tot["fresh"] - tot["cache_write"], "cache_write": tot["cache_write"],
                   "cached": tot["cached"], "output": tot["output"]}
        derived["token_pct"] = {k: round(100 * v / base, 1) if base else 0.0 for k, v in volumes.items()}
    compacted_before = {e["after_step"] + 1 for e in events}
    shared = steps[0]["cached"] if steps else 0
    by_type, extra_cost = {}, 0
    for i, s in enumerate(steps):
        prev = steps[i - 1] if i else None
        nxt = steps[i + 1] if i + 1 < len(steps) else None
        s["gap_s"] = round(s["t"] - prev["t"], 1) if prev else None
        s["input_delta"] = s["input"] - prev["input"] if prev else None
        s["cache_hit_pct"] = round(100 * s["cached"] / s["input"], 1) if s["input"] else None
        step_window = s.pop("_context_window", window)
        s["window_pct"] = round(100 * s["input"] / step_window, 1) if step_window else None
        peak = derived["max_window_pct"]
        if s["window_pct"] is not None and (peak is None or s["window_pct"] > peak):
            derived["max_window_pct"] = s["window_pct"]
        # The four-decimal display total can round even a positive estimate to zero.
        if total:
            s["cost_pct"] = round(100 * s["cost_usd"] / total, 1)
        event = cache_event(s, prev, nxt, s["step"] in compacted_before, shared, parsed["long_gap_s"],
                            prices.get(s["model"]))
        s["cache_event"] = event
        if event:
            kind = event["type"]
            by_type[kind] = by_type.get(kind, 0) + 1
            # A cold start has no previous prompt to compare. For later
            # misses, an unknown rate means there is no complete total.
            cost = event["extra_cost_usd"]
            if kind != "cold_start" and extra_cost is not None:
                extra_cost = None if cost is None else extra_cost + cost
            # Round each displayed estimate only after accumulating its full value.
            if cost is not None:
                event["extra_cost_usd"] = round(cost, 4)
    derived["cache_events"] = by_type
    derived["cache_extra_cost_usd"] = round(extra_cost, 4) if extra_cost is not None else None
    derived["turns"] = []
    for n, in_turn in turn_bounds(steps):
        before = steps[in_turn[0]["step"] - 2] if in_turn[0]["step"] > 1 else None
        prompts = parsed.get("prompts") or []
        turn_prompts = parsed.get("turn_prompts")
        prompt = (turn_prompts.get(n) if turn_prompts is not None else
                  prompts[n - 1] if n - 1 < len(prompts) else None)
        derived["turns"].append({"turn": n, "prompt": prompt,
                                 "first_step": in_turn[0]["step"], "last_step": in_turn[-1]["step"],
                                 "model": in_turn[0]["model"],
                                 "gap_before_s": round(in_turn[0]["t"] - before["t"], 1) if before else None})
    last_event = parsed.get("last_ts") or parsed["end"] or (t0 + steps[-1]["t"] if steps else t0)
    idle = time.time() - last_event
    status = ("aborted" if parsed.get("aborted") else "finished" if parsed.get("finished")
              else "running" if idle < 600 else "unfinished")
    main_model = parsed["model"]
    main_price = prices[main_model] if main_model in prices else price_for(main_model)
    return {
        "schema": 3,
        "agent": parsed["agent"],
        "agent_version": parsed["agent_version"],
        "originator": parsed["originator"],
        "status": status,
        "automated": bool(parsed.get("automated")),
        "snapshot_at": datetime.fromtimestamp(last_event, timezone.utc).isoformat(timespec="minutes")
        if last_event is not None else None,
        "model": parsed["model"],
        "context_window": window,
        "price": {"date": PRICE_DATE, "usd_per_mtok": main_price} if main_price else None,
        "prices": {m: pr for m, pr in prices.items() if pr},
        "task": parsed["task"],
        "context": parsed["context"],
        "derived": derived,
        "events": events,
        "steps": steps,
        "redaction": {"repo": "/repo", "home": "~",
                      "personal_outputs": "commands and reads touching files outside the repo keep size only",
                      "context": "injected context keeps size only"},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("session")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--repo", help="directory the agent worked in (default: session cwd)")
    ap.add_argument("--home", default=str(Path.home()))
    ap.add_argument("--redact", action="append", default=[], metavar="TEXT",
                    help="extra text to hide wherever it appears (a name, a handle, a client); repeatable")
    ap.add_argument("--no-git-identity", action="store_true", help="do not auto-hide git user.name / user.email")
    args = ap.parse_args()
    require_distinct_output(args.out, args.session)
    rows = []
    codex = False
    with open(args.session, encoding="utf-8-sig") as source:
        for number, line in enumerate(source, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise SystemExit(f"session JSONL line {number}: {error.msg}") from None
            # Ignore non-event JSON values before selecting the log format,
            # just as the session picker and Claude parser already do.
            if isinstance(record, dict):
                rows.append(record)
                # An exported stream can carry its format marker after the opening events.
                if not codex and record.get("type") == "session_meta":
                    codex = True
    if not rows:
        raise SystemExit("session JSONL contains no event objects")
    r = Redactor(args.repo, args.home, args.redact + ([] if args.no_git_identity else git_identity()))
    if codex:
        if any("type" not in row for row in rows):
            rows = [row for row in rows if "type" in row]
        parsed = parse_codex(rows, r)
    else:
        # Untagged objects may carry Claude session metadata.
        parsed = parse_claude(rows, r)
    if parsed.get("prompts"):
        parsed["task"] = parsed["prompts"][0]   # what the user said first, not injected context
    run = finish(parsed)
    require_clean(run, "run.json")
    write_report(run, args.out)
    d = run["derived"]
    print(f"{run['agent']}: {d['steps']} steps, {d['commands']} commands, {d['files_edited']} files edited → {args.out}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
