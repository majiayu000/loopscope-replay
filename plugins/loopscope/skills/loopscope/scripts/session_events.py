"""Shared session event identity, response boundaries and lifecycle evidence."""
from prompts import claude_prompt, claude_user_metadata


def codex_automated(meta):
    """Use the same unattended-run classification in the picker and the export."""
    source = meta.get("source")
    if meta.get("originator") == "codex_exec" or source == "exec":
        return True
    # Codex's interactive rollout sources include these two custom hosts.
    # Keep explicit background threads and unknown structured sources hidden.
    if source in ({"custom": "atlas"}, {"custom": "chatgpt"}) and meta.get("thread_source") in (None, "user"):
        return False
    return isinstance(source, dict)


def codex_usage_snapshot(row):
    """A positive token_count snapshot shows usage, but is not a model-call record."""
    payload = row.get("payload")
    if row.get("type") != "event_msg" or not isinstance(payload, dict) or payload.get("type") != "token_count":
        return False
    info = payload.get("info")
    if not isinstance(info, dict):
        return False
    for field in ("total_token_usage", "last_token_usage"):
        usage = info.get(field)
        if isinstance(usage, dict) and any(
            type(count := usage.get(key)) is int and count > 0
            for key in ("total_tokens", "input_tokens", "output_tokens", "cached_input_tokens", "reasoning_output_tokens")
        ):
            return True
    return False


def claude_sdk_entrypoint(rows):
    """An SDK entrypoint can be recorded independently of the working directory."""
    for row in rows:
        entrypoint = row.get("entrypoint")
        if entrypoint in ("sdk-cli", "sdk-py", "sdk-ts"):
            return entrypoint
    return None


def claude_response_id(row):
    for value in (row["message"].get("id"), row.get("requestId"), row.get("uuid")):
        # IDs are opaque, nonblank strings. A malformed higher-priority ID
        # must not hide a usable fallback or alias another response (True == 1).
        if isinstance(value, str) and value.strip():
            return value
    return None


def claude_model_response(row):
    """Use the same response boundary for replay steps and completion status."""
    message = row.get("message")
    return (row.get("type") == "assistant" and isinstance(message, dict)
            and not row.get("isApiErrorMessage") and message.get("model") != "<synthetic>")


def earlier_tool_results(rows, pending, is_current):
    """Every trailing result must belong only to responses from previous turns."""
    found = set()
    for row in rows:
        if not claude_model_response(row):
            continue
        content = row["message"].get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            tool_id = claude_tool_id(block.get("id"))
            if tool_id in pending:
                # An ID reused in the current turn is ambiguous.
                if is_current(claude_response_id(row)):
                    return False
                found.add(tool_id)
    return found == pending


def claude_finished(rows, is_current=None):
    """An older response's delayed fragments cannot close or reopen a newer request."""
    # The newest distinct response is the last call of a turn, even when a
    # fragment of an earlier call in that same turn arrives afterward.
    owners, turn, latest = {}, 0, None
    for row in rows:
        if is_current is None and row.get("type") == "user" and claude_prompt(row):
            turn += 1
        elif claude_model_response(row):
            sid = claude_response_id(row)
            if sid is None or sid not in owners:
                latest = sid
                if sid is not None:
                    owners[sid] = turn

    if is_current is None:
        # The picker has only its bounded tail, not the extractor's step index.
        def is_current(sid):
            return owners.get(sid, turn) == turn

    pending = set()
    for row in reversed(rows):
        message = row.get("message")
        if not isinstance(message, dict):
            continue
        if row.get("type") == "user" and not claude_user_metadata(row):
            content = message.get("content")
            if not isinstance(content, list) or not content:
                return False
            for block in content:
                if not isinstance(block, dict) or block.get("type") != "tool_result":
                    return False
                tool_id = claude_tool_id(block.get("tool_use_id"))
                if tool_id is None:
                    return False
                pending.add(tool_id)
        if claude_model_response(row) and (sid := claude_response_id(row)) == latest and is_current(sid):
            # One identified response can have a delayed content-only fragment.
            # A missing reason is not a new decision about that response.
            if sid is not None and message.get("stop_reason") is None:
                continue
            return message.get("stop_reason") == "end_turn" and (
                not pending or earlier_tool_results(rows, pending, is_current))
    return False


def turn_bounds(steps):
    """First and last observed step per turn, in numeric turn order."""
    bounds = {}
    for step in steps:
        turn = step["turn"]
        first = bounds[turn][0] if turn in bounds else step
        bounds[turn] = (first, step)
    return sorted(bounds.items())


def claude_tool_id(value):
    """Return an opaque tool identifier only when it can link a result to a call."""
    return value if isinstance(value, str) and value.strip() else None
