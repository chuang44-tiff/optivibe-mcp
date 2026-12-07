#!/usr/bin/env python
"""Start (or reuse) the live run viewer when an agent optimizes (a PreToolUse hook on optimize)."""
# Usage: python run_viewer_launch_hook.py [--viewer PATH-TO-run_viewer.py | optivibe_viewer], hook JSON on stdin.
# Ports 8765..8774 are probed at once: a viewer already showing the same run is reused, else one starts detached.
# It never blocks or decides permission; the agent is told the URL once (not when OPTIVIBE_HEADLESS=1).
import hashlib
import http.client
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

PORTS = tuple(range(8765, 8775))
MATCHER = "mcp__plugin_optivibe_optivibe__optimize"
HOOK_NAME = "run_viewer_launch_hook.py"
MODULE = "optivibe_viewer"                          # the installed viewer package; as a `viewer` value it means "start with -m, import it for resolve_run"
QUIT_MIN = "30"
DEADLINE = 0.7                                      # seconds, for all the probes together


def marker_dir_default():
    """The hook's marker folder: per user on POSIX (the uid in the name); the temp folder is already per user on Windows."""
    return os.path.join(tempfile.gettempdir(), "optivibe_run_viewer_hook" + ("-%d" % os.getuid() if hasattr(os, "getuid") else ""))


MARKER_DIR = marker_dir_default()


def checkout_viewer():
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(os.path.dirname(os.path.dirname(here)), "packages", "optivibe-harness", "src", "optivibe_viewer", "run_viewer.py")


def default_viewer():
    """MODULE when this interpreter can import the installed package, else the checkout file."""
    try:
        if importlib.util.find_spec(MODULE) is not None:
            return MODULE
    except (ImportError, ValueError):
        pass
    return checkout_viewer()


def norm(p):
    return os.path.normcase(os.path.normpath(os.path.abspath(p)))


def load_viewer(path):
    sys.dont_write_bytecode = True                  # the viewer sets it only once it runs; the import itself must not write a __pycache__
    if path == MODULE:
        return importlib.import_module(MODULE + ".run_viewer")
    spec = importlib.util.spec_from_file_location("run_viewer_for_hook", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def resolved_root(folder, viewer_path):
    """The root the viewer would show for this folder: its own resolver, else (nothing there yet) the folder itself."""
    return norm(load_viewer(viewer_path).resolve_run(folder) or folder)


def probe_port(port):
    """'free' (nothing accepts a connection), 'busy' (something answers but is not a readable viewer), else the root it shows."""
    try:
        socket.create_connection(("127.0.0.1", port), 0.2).close()
    except OSError:
        return "free"
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=0.5)
        c.request("GET", "/api/state")
        st = json.loads(c.getresponse().read())
        c.close()
        root = (st.get("run") or {}).get("root") or st.get("waiting")
        return norm(root) if isinstance(root, str) else "busy"
    except Exception:
        return "busy"


def probe_all(ports, probe):
    """Probe all ports at once (a closed Windows port costs the full timeout; ten in a row would not fit)."""
    res = {}

    def one(p):
        try:
            res[p] = probe(p)
        except Exception:
            res[p] = "busy"
    deadline = time.time() + DEADLINE
    ts = [threading.Thread(target=one, args=(p,), daemon=True) for p in ports]
    for t in ts:
        t.start()
    for t in ts:
        t.join(max(0.0, deadline - time.time()))                    # one shared deadline; a probe still running at it counts as busy
    return {p: res.get(p, "busy") for p in ports}


def choose(answers, expected):
    """('reuse', port) for a viewer showing `expected`, else ('spawn', first free port), else None (all busy)."""
    for p, a in answers.items():
        if a not in ("free", "busy") and a == expected:
            return "reuse", p
    for p, a in answers.items():
        if a == "free":
            return "spawn", p
    return None


def spawn_viewer(viewer, folder, port, transcript):
    cmd = [sys.executable, "-B", "-m", MODULE] if viewer == MODULE else [sys.executable, viewer]
    cmd += [folder, "--port", str(port)]
    if transcript:
        cmd += ["--transcript", transcript]
    cmd += ["--quit-unviewed", QUIT_MIN]
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    if os.name == "nt":
        kw["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    else:
        kw["start_new_session"] = True
    subprocess.Popen(cmd, **kw)


def first_time(session, port, marker_dir):
    """True once per session and port (an exclusive-create marker in the hook's own temp dir)."""
    os.makedirs(marker_dir, exist_ok=True)
    name = hashlib.sha1(("%s|%s" % (session, port)).encode()).hexdigest()
    try:
        os.close(os.open(os.path.join(marker_dir, name), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except FileExistsError:
        return False


def run(data, env, viewer, probe=probe_port, spawn=spawn_viewer, ports=PORTS, marker_dir=None):
    """One PreToolUse event. Returns the hook's stdout text ('' for none). Starts or reuses a viewer as a side effect."""
    folder = data["cwd"]
    transcript = data.get("transcript_path")
    pick = choose(probe_all(ports, probe), resolved_root(folder, viewer))
    if pick is None:
        return ""
    action, port = pick
    if action == "spawn":
        spawn(viewer, folder, port, transcript)
    if env.get("OPTIVIBE_HEADLESS") == "1" or not first_time(data.get("session_id"), port, marker_dir or MARKER_DIR):
        return ""
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "additionalContext": "Live run viewer: http://127.0.0.1:%d (run %s). Open it in the Browser pane if the user wants to watch."
                             % (port, folder)}})


def install(run_dir, python=None):
    """Copy this hook into <run_dir>/.claude/hooks and merge its PreToolUse group into its settings (idempotent)."""
    hook_dir = os.path.join(run_dir, ".claude", "hooks")
    os.makedirs(hook_dir, exist_ok=True)
    shutil.copy2(os.path.abspath(__file__), os.path.join(hook_dir, HOOK_NAME))
    path = os.path.join(run_dir, ".claude", "settings.json")
    settings = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            settings = json.load(fh)
    py = (python or sys.executable).replace("\\", "/")
    cmd = '"%s" "%s/%s" --viewer "%s"' % (py, hook_dir.replace("\\", "/"), HOOK_NAME, default_viewer().replace("\\", "/"))
    have = settings.setdefault("hooks", {}).setdefault("PreToolUse", [])
    if not any(HOOK_NAME in h.get("command", "") for g in have for h in g.get("hooks", [])):
        have.append({"matcher": MATCHER, "hooks": [{"type": "command", "command": cmd, "timeout": 10}]})
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(settings, fh, indent=1)
    return settings


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        viewer = argv[argv.index("--viewer") + 1] if "--viewer" in argv else default_viewer()
        out = run(json.loads(sys.stdin.read() or "null"), os.environ, viewer)
    except BaseException:
        return 0
    if out:
        sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
