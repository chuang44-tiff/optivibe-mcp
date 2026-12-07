"""Shared helpers for run_clock_hook.py: tool-reply parsing, paths, the session state dir, the lock, the deny reply."""
# Public subset, authored for the release: it differs from the private design_rules_hook.py by design.
# It carries only what run_clock_hook.py imports; private edits do not flow here automatically.
import ast
import contextlib
import json
import os
import posixpath
import re
import stat
import tempfile
import time

LOG_NAME = "rules_log.jsonl"
LOCK_NAME = "rules_log.lock"
LOCK_TIMEOUT_S = 10.0
LOCK_STALE_S = 60.0
ENV_DIR = "OPTIVIBE_RULES_DIR"
SPILL_RE = re.compile(r"^Error: result \(.*\) exceeds maximum allowed tokens\. Output has been saved to "
                      r"(?P<p>.+?)\.?\r?\n")
SPILL_MAX_BYTES = 64 * 1024 * 1024


def sanitise_session(sid):
    """The session id with only letters, digits, '_' and '-' kept; 'nosession' when nothing is left."""
    s = re.sub(r"[^A-Za-z0-9_-]", "", str(sid)) if sid is not None else ""
    return s or "nosession"


def state_dir(session_id):
    """The session's state folder: OPTIVIBE_RULES_DIR (else <tempdir>/optivibe-rules) / <session id>."""
    root = os.environ.get(ENV_DIR) or os.path.join(tempfile.gettempdir(), "optivibe-rules")
    return os.path.join(root, sanitise_session(session_id))


def spilled_path(text):
    """The saved-file path when `text` is Claude Code's pointer to a result that was too large, else None."""
    m = SPILL_RE.match(text if isinstance(text, str) else "")
    if not m:
        return None
    p = m.group("p").strip()
    return p or None


def long_path(path):
    """A Windows path over MAX_PATH with the extended-length prefix; any other path unchanged."""
    p = str(path)
    if os.name == "nt" and len(p) >= 240 and not p.startswith("\\\\?\\"):
        p = os.path.abspath(p)
        return "\\\\?\\UNC\\" + p[2:] if p.startswith("\\\\") else "\\\\?\\" + p
    return p


def open_spill(path):
    """A binary handle on a saved result under a tool-results folder (regular file, not a link, size-capped), or None."""
    fh = None
    try:
        lp = long_path(path)
        if os.path.islink(lp):
            return None
        rp = os.path.realpath(lp)
        parts = re.split(r"[\\/]", rp)
        if len(parts) < 2 or parts[-2] != "tool-results":
            return None
        fh = open(rp, "rb")
        st = os.fstat(fh.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > SPILL_MAX_BYTES:
            fh.close()
            return None
        return fh
    except (OSError, ValueError):
        if fh is not None:
            fh.close()
        return None


def read_spill(path):
    """The saved file's bytes, read through one handle and capped at SPILL_MAX_BYTES, or None when refused."""
    fh = open_spill(path)
    if fh is None:
        return None
    with fh:
        data = fh.read(SPILL_MAX_BYTES + 1)
    return None if len(data) > SPILL_MAX_BYTES else data


def parse_tool_response(tool_response):
    """The tool's reply envelope as a dict; a spill pointer is followed to the saved file."""
    if isinstance(tool_response, dict):
        return tool_response
    if isinstance(tool_response, str):
        text = tool_response
    else:
        text = "".join(b.get("text", "") for b in tool_response if isinstance(b, dict) and b.get("type") == "text")
    sp = spilled_path(text)
    if sp is not None:
        data = read_spill(sp)
        if data is None:
            raise ValueError("spilled result path refused")
        text = data.decode("utf-8-sig")
    return ast.literal_eval(text)


def response_ok(tool_response):
    """(ok, result dict): the envelope's ok and the tool result's own ok. Unparsable -> (False, {})."""
    try:
        env = parse_tool_response(tool_response)
    except BaseException:
        return False, {}
    if not isinstance(env, dict):
        return False, {}
    res = env.get("result") if isinstance(env.get("result"), dict) else {}
    ok = bool(env.get("ok")) and res.get("ok", True) is not False and bool(res.get("ok", True))
    return ok, res


def norm_path(path):
    """A path normalized, lower-cased, '/'-separated, with trailing dots and spaces cut from each component."""
    p = posixpath.normpath(str(path).replace("\\", "/")).lower()
    return "/".join((c.rstrip(". ") or c) for c in p.split("/"))


def append_log(sdir, ev):
    """Append one JSON event line to the session's rules log."""
    with open(os.path.join(sdir, LOG_NAME), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ev) + "\n")


@contextlib.contextmanager
def locked(sdir):
    """Hold <sdir>/rules_log.lock around one read-decide-append step; yields False when it timed out."""
    path = os.path.join(sdir, LOCK_NAME)
    held = False
    deadline = time.time() + LOCK_TIMEOUT_S
    while True:
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            held = True
            break
        except (FileExistsError, PermissionError):  # Windows raises PermissionError while a peer deletes the lock
            try:
                if time.time() - os.path.getmtime(path) > LOCK_STALE_S:
                    os.remove(path)
                    continue
            except OSError:
                pass
        if time.time() >= deadline:
            append_log(sdir, {"kind": "error", "t": time.time(), "why": "lock_timeout"})
            break
        time.sleep(0.05)
    try:
        yield held
    finally:
        if held:
            try:
                os.remove(path)
            except OSError:
                pass


def deny_output(reason):
    """The PreToolUse reply that refuses the call with `reason`."""
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": reason}})
