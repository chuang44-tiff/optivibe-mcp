"""The review hook (run_clock_hook.py with design_rules_hook.py beside it), run the way Claude Code runs it."""
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
HOOKS = os.path.join(os.path.abspath(os.path.join(HERE, "..")), ".claude", "hooks")
HOOK = os.path.join(HOOKS, "run_clock_hook.py")
GUARD = ("import os,sys,runpy;p=sys.argv[1];sys.argv=sys.argv[1:];"
         "os.path.isfile(p) and runpy.run_path(p,run_name='__main__')")
P = "mcp__optivibe__"


@pytest.fixture
def env(tmp_path, monkeypatch):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("OPTIVIBE_", "ANTHROPIC_"))}
    e["OPTIVIBE_RULES_DIR"] = str(tmp_path / "rules")
    return e


def run(env, mode, which, data, hook=HOOK):
    r = subprocess.run([sys.executable, "-c", GUARD, hook, mode, which], input=json.dumps(data).encode(),
                       capture_output=True, env=env, timeout=60)
    return r.returncode, (json.loads(r.stdout) if r.stdout.strip() else None)


def test_garbage_on_stdin_fails_open(env):
    r = subprocess.run([sys.executable, HOOK, "note", "pre"], input=b"not json", capture_output=True, env=env,
                       timeout=60)
    assert (r.returncode, r.stdout) == (0, b"")


def test_a_missing_hook_file_exits_zero_through_the_guard(env, tmp_path):
    assert run(env, "note", "pre", {}, hook=str(tmp_path / "gone.py")) == (0, None)


def test_a_render_false_save_without_a_judgment_is_refused_in_enforce(env, tmp_path):
    data = {"session_id": "s1", "cwd": str(tmp_path), "tool_name": P + "save_candidate",
            "tool_input": {"design_name": "d", "render": False}}
    rc, out = run(env, "enforce", "pre", data)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_judgment_save_passes(env, tmp_path):
    data = {"session_id": "s1", "cwd": str(tmp_path), "tool_name": P + "save_candidate",
            "tool_input": {"design_name": "d", "render": False, "judgment": {"reason": "kept the previous form"}}}
    assert run(env, "enforce", "pre", data) == (0, None)


def test_a_rendered_save_prints_the_review_panel_note(env, tmp_path):
    zmx = tmp_path / "c1.zmx"
    zmx.write_text("lens")
    res = {"ok": True, "design_name": "d", "seq": 1, "zmx_path": str(zmx), "png_path": str(tmp_path / "c1.png")}
    data = {"session_id": "s1", "cwd": str(tmp_path), "tool_name": P + "save_candidate",
            "tool_input": {"design_name": "d"},
            "tool_response": [{"type": "text", "text": repr({"ok": True, "result": res})}]}
    rc, out = run(env, "note", "post", data)
    assert "Review panel for checkpoint seq 1" in out["hookSpecificOutput"]["additionalContext"]


def test_a_rendered_save_lists_a_thickness_at_its_limit(env, tmp_path):
    zmx = tmp_path / "c1.zmx"
    zmx.write_text("UNIT MM\nSURF 0\n  DISZ INFINITY\nSURF 1\n  CURV 0.0\n  DISZ 11.8\n  GLAS N-BK7\n  DIAM 5.0\n"
                   "SURF 2\n  CURV 0.0\n  DISZ 20.0\n  DIAM 5.0\nSURF 3\n  DISZ 0\n")
    (tmp_path / "bounds.json").write_text(json.dumps({"max_ct_mm": 8.0, "near_fraction": 0.05}))
    res = {"ok": True, "design_name": "d", "seq": 1, "zmx_path": str(zmx), "png_path": str(tmp_path / "c1.png")}
    data = {"session_id": "s1", "cwd": str(tmp_path), "tool_name": P + "save_candidate",
            "tool_input": {"design_name": "d"},
            "tool_response": [{"type": "text", "text": repr({"ok": True, "result": res})}]}
    rc, out = run(env, "note", "post", data)
    assert "S1-S2 centre thickness 11.80 mm is past the 8.00 mm cap" in out["hookSpecificOutput"]["additionalContext"]
