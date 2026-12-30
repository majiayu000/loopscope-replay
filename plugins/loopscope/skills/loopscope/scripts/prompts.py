"""Shared conversation prompt projection for the session picker and replay."""
import re


def as_object(value):
    return value if isinstance(value, dict) else {}


def codex_text(content):
    """Concatenate recorded text parts without inventing text for other media."""
    if not isinstance(content, list):
        return ""
    return "".join(c["text"] for c in content
                   if isinstance(c, dict) and isinstance(c.get("text"), str))


def starts_context_tag(stripped):
    # A Markdown HTTP(S) autolink can open a real request.
    return stripped.startswith("<") and re.match(r"(?ai:<https?://)[^\s<>]+>", stripped) is None


def injected_codex_context(text, *, prompt_event=False):
    stripped = text.lstrip()
    if starts_context_tag(stripped) or stripped.startswith("# AGENTS.md"):
        return True
    if prompt_event:
        # A prompt event can quote the tag in ordinary prose. Ignore the
        # file-context wrapper, not every mention of its opening marker.
        return re.match(r"\s*File context:\s*<INSTRUCTIONS>", text[:500]) is not None
    return "<INSTRUCTIONS>" in text[:500]


def codex_response_prompt(row):
    """Return user text from a response item when no prompt event was recorded."""
    p = as_object(row.get("payload"))
    if row.get("type") != "response_item" or p.get("type") != "message" or p.get("role") != "user":
        return ""
    text = codex_text(p.get("content"))
    return text if text.strip() and not injected_codex_context(text) else ""


def codex_prompt(x):
    """Return a request, not injected context, from either event envelope."""
    if x.get("type") != "event_msg":
        return ""
    p = as_object(x.get("payload"))
    item = as_object(p.get("item"))
    text = ""
    if p.get("type") == "item_completed" and item.get("type") == "UserMessage":
        text = codex_text(item.get("content"))
    elif p.get("type") == "user_message" and isinstance(p.get("message"), str):
        text = p["message"]
    return text if text.strip() and not injected_codex_context(text, prompt_event=True) else ""


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c["text"] for c in content if isinstance(c, dict) and c.get("type") == "text"
                         and isinstance(c.get("text"), str))
    return ""


def claude_user_metadata(row):
    """These user envelopes describe the transcript rather than a new request."""
    return row.get("isMeta") or row.get("isCompactSummary")


def claude_prompt(row):
    """Share the same request boundary between the picker and the replay."""
    if row.get("type") != "user" or claude_user_metadata(row):
        return ""
    message = row.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
        return ""
    text = text_of(content)
    stripped = text.lstrip()
    if not stripped or starts_context_tag(stripped) or stripped.startswith("[Request interrupted"):
        return ""
    return text
