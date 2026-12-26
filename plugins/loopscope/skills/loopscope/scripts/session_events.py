"""Shared session event identity, response boundaries and lifecycle evidence."""
from prompts import claude_prompt, claude_user_metadata


def codex_automated(meta):
    """Use the same unattended-run classification in the picker and the export."""
    return (meta.get("originator") == "codex_exec" or meta.get("source") == "exec"
            or isinstance(meta.get("source"), dict))


def claude_sdk_entrypoint(rows):
    """An SDK entrypoint can be recorded independently of the working directory."""
    for row in rows:
        entrypoint = row.get("entrypoint")
        if entrypoint in ("sdk-cli", "sdk-py", "sdk-ts"):
            return entrypoint
    return None


def claude_response_id(row):
    value = row["message"].get("id") or row.get("requestId") or row.get("uuid")
    # Only scalar IDs can be used as keys in the response index.
    return value if value and not isinstance(value, (dict, list)) else None


def claude_model_response(row):
    """Use the same response boundary for replay steps and completion status."""
    message = row.get("message")
    return (row.get("type") == "assistant" and isinstance(message, dict)
            and not row.get("isApiErrorMessage") and message.get("model") != "<synthetic>")


def claude_finished(rows, is_current=None):
    """An older response's delayed fragments cannot close or reopen a newer request."""
    if is_current is None:
        # The picker has only its bounded tail, not the extractor's step index.
        owners, turn = {}, 0
        for row in rows:
            if row.get("type") == "user" and claude_prompt(row):
                turn += 1
            elif claude_model_response(row):
                if sid := claude_response_id(row):
                    owners.setdefault(sid, turn)

        def is_current(sid):
            return owners.get(sid, turn) == turn

    for row in reversed(rows):
        message = row.get("message")
        if not isinstance(message, dict):
            continue
        if row.get("type") == "user" and not claude_user_metadata(row):
            return False
        if claude_model_response(row) and is_current(claude_response_id(row)):
            return message.get("stop_reason") == "end_turn"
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
