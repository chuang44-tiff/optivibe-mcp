#!/usr/bin/env python
"""Mode guard for the tolerance analyst: denies desensitize and monte_carlo (Claude Code hook, stdlib only)."""
# The analyst's tool list cannot restrict a mode of `tolerance`, so this denies the mode that changes the lens and the
# slow full run when the caller is the analyst; any other caller or mode passes, and the tool refuses a missing mode.
# Fails open on unreadable input: the agent file forbids both modes too, so this hook is the second fence.
import json
import sys

TOOL = "mcp__plugin_optivibe_optivibe__tolerance"
AGENT = "tolerance-analyst"
DENIED_MODES = ("desensitize", "monte_carlo")
PLUGIN_AGENT_PREFIX = "optivibe:"  # the plugin names its agents optivibe:<name>


def agent_type_of(data):
    """The subagent type, bare: a plugin install names its agents `optivibe:<name>` (as run_clock_hook.py)."""
    v = data.get("agent_type")
    if isinstance(v, str) and v.startswith(PLUGIN_AGENT_PREFIX):
        return v[len(PLUGIN_AGENT_PREFIX):]
    return v


def decide(data):
    """The hook's stdout for one PreToolUse event, or None. Pure: no I/O."""
    if not isinstance(data, dict) or data.get("tool_name") != TOOL:
        return None
    if agent_type_of(data) != AGENT:
        return None
    ti = data.get("tool_input")
    mode = ti.get("mode") if isinstance(ti, dict) else None
    if not isinstance(mode, str) or mode not in DENIED_MODES:
        return None
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": f"the tolerance analyst reads only: tolerance mode={mode!r} is not allowed here; "
                                    "use sensitivity, gauge, pick_push or quick_yield"}})


def main():
    try:
        out = decide(json.loads(sys.stdin.read() or "null"))
    except Exception:
        return 0
    if out:
        sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
