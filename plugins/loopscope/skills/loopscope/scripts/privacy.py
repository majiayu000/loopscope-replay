"""Shared checks for local replay files. Never echo a matched string."""
import os
import posixpath
import re
from urllib.parse import unquote

SECRET = re.compile(
    r"sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}|"
    r"(?i:\bBearer\s+[a-z0-9._~+/=-]{16,}|[?&](?:access_token|api_key|token|signature)=[^\s&#]{8,})"
)
PRIVATE = re.compile(
    r"/Users/|/home/|/private/|[A-Za-z]:[\\/]+Users[\\/]|"
    r"(?:Developer ID (?:Application|Installer)|Apple (?:Development|Distribution):?)"
    r"[^<\n]+\([A-Z0-9]{10}\)"
)


def sensitive(value):
    """Check the entire JSON tree, including metadata and keys."""
    if isinstance(value, str):
        return bool(SECRET.search(value) or PRIVATE.search(value))
    if isinstance(value, dict):
        return any(sensitive(k) or sensitive(v) for k, v in value.items())
    if isinstance(value, list):
        return any(sensitive(v) for v in value)
    return False


def require_clean(value, source):
    if sensitive(value):
        raise SystemExit(f"{source}: private-looking string detected. Review the file locally before continuing.")


def usable_cwd(value):
    """Only path-shaped text that can survive filesystem and UTF-8 output."""
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        return False
    try:
        value.encode("utf-8")
        os.fsencode(value)
    except UnicodeError:
        return False
    return True


def normalized_path(path):
    return re.sub(r"^/private(?=/(tmp|var)(?:/|$))", "", posixpath.normpath(path))


def move_destination(target, repo, home):
    """Keep relative names relative; expose absolute names only within the recorded repo."""
    if target.startswith("file:///"):
        # Decode the URI path once. A literal POSIX filename containing a percent
        # sequence is already a path and must stay unchanged.
        uri_path = target.removeprefix("file://")
        if "?" in uri_path or "#" in uri_path:
            return None
        # URI percent escapes must be complete ASCII hex triplets before decoding.
        if re.search(r"%(?![0-9A-Fa-f]{2})", uri_path):
            return None
        try:
            target = unquote(uri_path, errors="strict")
        except UnicodeDecodeError:
            return None
        if "\0" in target:
            return None
    if "://" in target or target.startswith(("//", "\\")) or re.match(r"^[a-zA-Z]:", target):
        return None  # Not a local POSIX path that we can place in the project.
    if target.startswith("~/"):
        target = home + target[1:]
    if not target.startswith("/"):
        # No per-command cwd here: do not invent an absolute destination.
        relative = posixpath.normpath(target)
        return None if relative == ".." or relative.startswith("../") else relative
    if not repo or not repo.startswith("/") or outside_repo(target, repo, home):
        return None
    relative = posixpath.relpath(normalized_path(target), normalized_path(repo))
    return "/repo" if relative == "." else "/repo/" + relative


def outside_repo(target, repo, home):
    """Check recorded absolute paths lexically, without accessing their filesystem."""
    target = target.removeprefix("file://")
    if target.startswith("~/"):
        target = home + target[1:]
    if not target.startswith("/"):
        return False
    if not repo:
        return True

    repo, path = normalized_path(repo), normalized_path(target)
    return path != repo and not path.startswith(repo.rstrip("/") + "/")
