#!/usr/bin/env python
"""SessionStart notice for the OptiVibe plugin: a clashing server or an unbuilt operand catalog (stdlib only)."""
# Python 3.9 and later. Prints nothing and exits 0 when all is well; never blocks, never exits non-zero, never writes
# a file. It speaks (SessionStart JSON: additionalContext for the model, systemMessage for the user) on a clashing
# server or an unbuilt catalog. An unreadable or malformed config is ignored silently.
import importlib.util
import json
import os
import sys

CATALOG_NAME = "operand_catalog.json"
# The build runs in the same uv environment the server reads (a bare `optivibe-build-data` is not on PATH).
BUILD_CMD = "uvx --python 3.11 --from optivibe-mcp==0.2.9 python -m optivibe_reference.build_data --probe"
MARKERS = ("optivibe-mcp", "optivibe_harness")


def catalog_path():
    """The file optivibe_reference reads (<package>/data/operand_catalog.json), or None if the package is not found."""
    try:
        spec = importlib.util.find_spec("optivibe_reference")
    except (ImportError, ValueError):
        return None
    if spec is None or not spec.origin:
        return None
    return os.path.join(os.path.dirname(spec.origin), "data", CATALOG_NAME)


def _load(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _norm(p):
    try:
        return os.path.normcase(os.path.normpath(os.path.abspath(p)))
    except Exception:
        return None


# A clash: another MCP server for OptiVibe besides the plugin's, in ~/.claude.json (or $CLAUDE_CONFIG_DIR/.claude.json
# when set; user and this project) or ./.mcp.json, keyed "optivibe" or naming optivibe-mcp or optivibe_harness.
def _server_maps(home, cwd):
    """Every mcpServers mapping that applies to this session, as (where, dict)."""
    out = []
    cfg = os.environ.get("CLAUDE_CONFIG_DIR")
    cj = _load(os.path.join(cfg if cfg else home, ".claude.json"))
    name = "$CLAUDE_CONFIG_DIR/.claude.json" if cfg else "~/.claude.json"
    if cj:
        if isinstance(cj.get("mcpServers"), dict):
            out.append((name, cj["mcpServers"]))
        projects = cj.get("projects")
        here = _norm(cwd)
        if isinstance(projects, dict) and here:
            for key, val in projects.items():
                if _norm(key) == here and isinstance(val, dict) and isinstance(val.get("mcpServers"), dict):
                    out.append((name + " (this project)", val["mcpServers"]))
    pj = _load(os.path.join(cwd, ".mcp.json"))
    if pj and isinstance(pj.get("mcpServers"), dict):
        out.append((".mcp.json", pj["mcpServers"]))
    return out


def _is_optivibe(key, spec):
    if str(key) == "optivibe":
        return True
    if not isinstance(spec, dict):
        return False
    parts = [str(spec.get("command", ""))]
    args = spec.get("args")
    if isinstance(args, list):
        parts += [str(a) for a in args]
    blob = " ".join(parts).lower()
    return any(m in blob for m in MARKERS)


def find_clashes(home, cwd):
    found = []
    for where, servers in _server_maps(home, cwd):
        for key, spec in servers.items():
            if _is_optivibe(key, spec):
                found.append("%s: %s" % (where, key))
    return found


def messages(home, cwd):
    """List of (additional_context, short_message) pairs; empty when all is well."""
    msgs = []
    clashes = find_clashes(home, cwd)
    if clashes:
        msgs.append((
            "Another OptiVibe MCP server is configured besides the plugin's (%s). Both would run and compete for the "
            "one OpticStudio licence seat. Tell the user to remove the old entry with: claude mcp remove optivibe. "
            "Use only the tools named mcp__plugin_optivibe_optivibe__<tool>." % "; ".join(clashes),
            "OptiVibe: another OptiVibe server is configured (%s). Remove the old entry with "
            "`claude mcp remove optivibe`; two servers compete for the one OpticStudio licence." % "; ".join(clashes)))
    cat = catalog_path()
    if cat and not os.path.isfile(cat):
        msgs.append((
            "The operand catalog is not built on this machine: lookup_operand answers operand_catalog_unavailable "
            "until the user runs the build once: " + BUILD_CMD + " (it opens OpticStudio, so the licence seat must be free).",
            "OptiVibe: the operand catalog is not built; lookup_operand refuses until you run `" + BUILD_CMD +
            "` once (it opens OpticStudio)."))
    return msgs


def main():
    try:
        home = os.path.expanduser("~")
        msgs = messages(home, os.getcwd())
        if msgs:
            sys.stdout.write(json.dumps({
                "hookSpecificOutput": {"hookEventName": "SessionStart",
                                       "additionalContext": "\n".join(m[0] for m in msgs)},
                "systemMessage": " ".join(m[1] for m in msgs)}) + "\n")
    except BaseException:
        pass
    return 0


if __name__ == "__main__":
    main()
    sys.exit(0)
