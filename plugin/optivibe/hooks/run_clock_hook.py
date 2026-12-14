#!/usr/bin/env python
"""Run clock, required review and review hold for an OptiVibe design session (Claude Code hook, stdlib only)."""
import contextlib
import json
import math
import os
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

PREFIX = "mcp__plugin_optivibe_optivibe__"
PLUGIN_AGENT_PREFIX = "optivibe:"  # the plugin names its agents optivibe:<name>
CLOCK_SUB = "_clock"    # this hook's own folder under the session's state dir (apart from rules_log.lock)
LOG_NAME = "clock_log.jsonl"
NOTE_TOOLS = ("optimize", "promote_best", "load_design")
NOTE_EVERY_S = 300.0
RESERVE_S = 1200.0      # 20 min kept for the final measure, save, promote and report
WRAP_NOTE_S = 1200.0    # the note adds the wrap-up line under this much time left
MAX_BLOCKS = 3
MIN_FIELDS = 4
MODES = ("enforce", "note", "log", "off")
DEFAULT_MODE = "note"
# Tools that never change the lens in memory (reads, reference lookups, merit and variable-flag edits). Every other
# optivibe tool is treated as changing it.
LENS_NEUTRAL_PREFIXES = ("analyze_", "get_", "describe_", "list_", "lookup_", "find_glass", "render_", "verify_",
                         "read_")
LENS_NEUTRAL = frozenset((
    "search_reference", "check_clearance", "capture_graphic", "trace_rays", "surface_count",
    "dump_merit_function",
    "serialize_merit", "explain_glass_swaps", "dry_run", "record_findings", "load_catalog",
    "build_merit", "add_operand", "edit_operand", "remove_operand", "clear_merit", "load_merit", "save_merit",
    "apply_merit_recipe", "add_math_constraint",
    "vary", "set_variable", "clear_variable", "clear_all_variables", "set_asphere_variable", "set_cb_variable",
    "set_grin_variable", "set_config_variable"))
SAVE_PATH_KEYS = {"save_candidate": "zmx_path", "save_snapshot": "path"}
ENV_MODE = "OPTIVIBE_CLOCK_MODE"
ENV_BUDGET = "OPTIVIBE_RUN_BUDGET_MIN"
ENV_BAR = "OPTIVIBE_STOP_BAR"
ENV_T0_FILE = "OPTIVIBE_RUN_T0_FILE"
ENV_REVIEW_MODE = "OPTIVIBE_REVIEW_MODE"
ENV_REVIEW_REQUIRED = "OPTIVIBE_REVIEW_REQUIRED"
ENV_BASE_URL = "ANTHROPIC_BASE_URL"
ENV_MODEL = "ANTHROPIC_MODEL"
LOST_NAME = "tracking_lost"
RV_MAX_BLOCKS = 2
PK_MAX_BLOCKS = 4       # hold refusals a session, then the session runs free
PK_PASS = ("load_design", "record_findings", "promote_best", "release_engine", "save_snapshot")  # pass while held
PK_RENDER_MAX = 3       # render=False refusals a session, counted apart from the park
ABERRATION_TYPE = "aberration-reviewer"
VISION_TYPE = "vision-reviewer"
RENDER_FACTS = {"render_ray_fan": "fan", "render_field_curvature_distortion": "fcd"}
REVIEW_FACTS = {"vision": ("vread", "vrec"), "aberration": ("fan", "fcd", "acheck")}
DEFAULT_REQUIRED = "vision,aberration"
# Endpoints whose reviewer identity is known. Key: (endpoint, served model); the Anthropic API is keyed by the API alone.
# Only True enforces; any other endpoint runs the review checks as notes. No setting adds an entry at run time.
ENFORCE_CLIENTS = {
    ("anthropic-api", None): True,
}


def _float_env(name, default):
    try:
        v = float(os.environ.get(name, "").strip())
    except (ValueError, AttributeError):
        return default
    return v if v == v and v not in (float("inf"), float("-inf")) and v > 0 else default


def budget_s():
    v = _float_env(ENV_BUDGET, None)
    return None if v is None else v * 60.0


def bar():
    """The Strehl bar, or None when OPTIVIBE_STOP_BAR is unset (the keeper branches of the stop check are then off)."""
    v = _float_env(ENV_BAR, None)
    return v if v is not None and 0.0 < v <= 1.0 else None  # a Strehl bar outside (0, 1] (e.g. a percent) is unset


def mode_of(arg):
    env = os.environ.get(ENV_MODE, "").strip().lower()
    if env in MODES:
        return env
    return arg if arg in MODES else DEFAULT_MODE


def agent_type_of(data):
    """The subagent type, bare: a plugin install names its agents `optivibe:<name>`."""
    v = data.get("agent_type")
    if isinstance(v, str) and v.startswith(PLUGIN_AGENT_PREFIX):
        return v[len(PLUGIN_AGENT_PREFIX):]
    return v


def short(tool):
    t = str(tool or "")
    return t[len(PREFIX):] if t.startswith(PREFIX) else None


def t0_of(events, now):
    """Run start: OPTIVIBE_RUN_T0_FILE if readable, else this session's first logged event, else now."""
    p = os.environ.get(ENV_T0_FILE, "").strip()
    if p and os.path.isfile(p):
        try:
            with open(p, encoding="utf-8-sig") as fh:
                v = float(fh.read().strip())
            if math.isfinite(v) and v <= now:  # a t0 in the future is not a run start
                return v
        except (OSError, ValueError):
            pass
    for ev in events:
        t = ev.get("t")
        if isinstance(t, (int, float)) and not isinstance(t, bool):
            return float(t)
    return now


def sdir_of(session_id):
    import design_rules_hook as dr
    d = os.path.join(dr.state_dir(session_id), CLOCK_SUB)
    os.makedirs(d, exist_ok=True)
    return d


def read_log(sdir):
    out = []
    p = os.path.join(sdir, LOG_NAME)
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
    return out


def append_log(sdir, ev):
    with open(os.path.join(sdir, LOG_NAME), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ev) + "\n")


def min_poly(res):
    """Lowest per-field polychromatic Strehl (image plane) when the read covers MIN_FIELDS or more fields, else None."""
    pf = res.get("per_field") if isinstance(res, dict) else None
    if not isinstance(pf, list) or len(pf) < MIN_FIELDS:
        return None
    vals = []
    for f in pf:
        poly = f.get("polychromatic") if isinstance(f, dict) else None
        v = poly.get("value") if isinstance(poly, dict) else None
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v):
            return None
        vals.append(float(v))
    return min(vals)


def file_sha(path, run_dir):
    """sha256 hex of a .zmx the tool named (relative to the run dir), or None if unreadable."""
    import hashlib
    if not isinstance(path, str) or not path.strip():
        return None
    p = path if os.path.isabs(path) else os.path.join(run_dir, path)
    try:
        import design_rules_hook as dr
        p = dr.long_path(p)
    except ImportError:
        pass
    try:
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except (OSError, ValueError):
        return None


def tool_sha(res, path, run_dir):
    """The identity a save or promote returned (artifact_sha256, when a 64-hex string), else the sha of the file."""
    a = res.get("artifact_sha256")
    if isinstance(a, str) and len(a) == 64 and all(c in "0123456789abcdefABCDEF" for c in a):
        return a.lower()
    return file_sha(path, run_dir)


def lens_neutral(name):
    return name in LENS_NEUTRAL or name.startswith(LENS_NEUTRAL_PREFIXES)


def _dicts(v):
    if isinstance(v, dict):
        return [v]
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def not_restored(res):
    """True when an analysis result says it left the lens changed (mutation_warning, restore_verified)."""
    seen = []
    for d in [res] + _dicts(res.get("per_field")):
        seen.append(d)
        seen.extend(_dicts(d.get("at_best_focus")))
    return any(d.get("mutation_warning") or d.get("restore_verified") is False for d in seen)


def gauge_mutated(res):
    """True when a gauge result says it left the lens mutated: not_restored(res) or state_mutated True."""
    return not_restored(res) or res.get("state_mutated") is True


def lens_events(name, ok, res, run_dir, now, tool_input=None):
    """Log events one tool call adds about the lens in memory and its reads; a gauge read changes no lens."""
    res = res if isinstance(res, dict) else {}
    if lens_neutral(name) and not_restored(res):  # any read-only tool that says it left the lens changed
        return [{"kind": "changed", "t": now, "via": name, "ok": ok}]
    if ok and name == "get_operand":
        return rwce_events(res, tool_input, now)  # lens-neutral; a polychromatic RWCE read at one field (spec reads)
    if ok and name == "analyze_strehl":
        if isinstance(tool_input, dict) and tool_input.get("config") is not None:
            return []  # a read of a named configuration is not a read of the file's lens
        m = min_poly(res)
        out = [{"kind": "strehl", "t": now, "min": m, "n": len(res.get("per_field"))}] if m is not None else []
        return out + strehl_field_events(res, run_dir, now)
    if ok and name == "load_design":
        f = res.get("system_file")
        pin = res.get("pinned_configuration") is not None or (
            isinstance(tool_input, dict) and tool_input.get("pin_config") is not None)
        if pin:  # the lens in memory is a configuration of the file, not the file
            return [{"kind": "changed", "t": now, "via": name, "ok": ok}]
        return [{"kind": "lens", "t": now, "sha": file_sha(f, run_dir), "file": f, "via": name}]
    if name in SAVE_PATH_KEYS:
        if not ok:
            return []  # a failed save is not a change
        f = res.get(SAVE_PATH_KEYS[name])
        ev = {"kind": "saved", "t": now, "sha": tool_sha(res, f, run_dir), "file": f, "via": name}
        if name == "save_candidate":  # RV binds a promote's (design_name, seq) and a reviewer's PNG read to this save
            ev.update(design_name=res.get("design_name"), seq=res.get("seq"), png=res.get("png_path"))
        return [ev]
    if ok and name == "promote_best":
        f = res.get("best_zmx")
        return [{"kind": "promote", "t": now, "best_zmx": f, "sha": tool_sha(res, f, run_dir)}]
    if name == "promote_best" or lens_neutral(name):
        return []
    if ok and gauge_event(name, ok, res, tool_input) is not None and not gauge_mutated(res):
        return []  # an ok gauge call restored the lens, so a gauge read can bind to the file's sha
    return [{"kind": "changed", "t": now, "via": name, "ok": ok}]


def minute_of(elapsed_s):
    """The minute a note prints and the same-minute test compares: one expression for both."""
    return int("%.0f" % (elapsed_s / 60.0))


def state(events, spec=None):
    st = {"promoted": False, "best_zmx": None, "keeper_sha": None, "last_min": None,
          "last_min_t": None, "blocks": 0, "last_note_t": None, "last_note_minute": None}
    cur_sha, cur_read, by_sha, files = None, None, {}, {}   # a read is (min, t); by_sha binds reads to file shas
    cur_gauge, gauge_by_sha = None, {}   # the gauge yield of the lens in memory; the same binding, by file sha
    cur_f, f_by_sha, f_hist = {}, {}, []  # per-field spec reads {(metric, hy): value}: lens in memory, by sha, history
    for ev in events:
        k = ev.get("kind")
        if k == "lens":
            cur_sha = ev.get("sha")
            cur_read = by_sha.get(cur_sha) if cur_sha else None
            cur_gauge = gauge_by_sha.get(cur_sha) if cur_sha else None
            cur_f = dict(f_by_sha.get(cur_sha, {})) if cur_sha else {}
            if cur_sha and ev.get("file"):
                files[cur_sha] = ev["file"]
        elif k == "changed":
            cur_sha, cur_read, cur_gauge, cur_f = None, None, None, {}
        elif k == "saved":
            sha = ev.get("sha")
            if sha:
                if cur_gauge is not None:
                    gauge_by_sha[sha] = cur_gauge
                elif sha in gauge_by_sha:
                    cur_gauge = gauge_by_sha[sha]
                if cur_read is not None:
                    by_sha[sha] = cur_read
                elif sha in by_sha:
                    cur_read = by_sha[sha]
                if cur_f:
                    f_by_sha[sha] = dict(cur_f)
                    f_hist.append((sha, dict(cur_f)))
                elif sha in f_by_sha:
                    cur_f = dict(f_by_sha[sha])
                cur_sha = sha
                if ev.get("file"):
                    files[sha] = ev["file"]
        elif k == "strehl" and ev.get("min") is not None:
            cur_read = (ev["min"], ev.get("t"))
            st["last_min"], st["last_min_t"] = ev["min"], ev.get("t")
            if cur_sha:
                by_sha[cur_sha] = cur_read
        elif k in ("rwce", "strehl_f"):
            for key, val in spec_read_items(ev):
                cur_f.pop(key, None)  # the latest read of a field goes last: a match takes the newest
                cur_f[key] = val
            if cur_sha and cur_f:
                f_by_sha[cur_sha] = dict(cur_f)
                f_hist.append((cur_sha, dict(cur_f)))
        elif k == "gauge" and ev.get("yield") is not None:
            cur_gauge = ev["yield"]
            if cur_sha:
                gauge_by_sha[cur_sha] = cur_gauge
        elif k == "promote":
            st["promoted"], st["best_zmx"] = True, ev.get("best_zmx")
            st["keeper_sha"] = ev.get("sha")
            if ev.get("sha") and ev["sha"] not in by_sha and cur_read is not None and cur_sha == ev["sha"]:
                by_sha[ev["sha"]] = cur_read
            if ev.get("sha") and ev["sha"] not in f_by_sha and cur_f and cur_sha == ev["sha"]:
                f_by_sha[ev["sha"]] = dict(cur_f)
        elif k == "stop" and ev.get("decision") == "block" and ev.get("printed", ev.get("enforced", True)):
            st["blocks"] += 1  # a block counts when it was printed (clock enforce, or an RV block); older rows say `enforced`
        elif k == "note":
            st["last_note_t"] = ev.get("t")
            m = ev.get("minute")
            if m is None and isinstance(ev.get("elapsed_s"), (int, float)):
                m = minute_of(ev["elapsed_s"])
            st["last_note_minute"] = m
    kr = by_sha.get(st["keeper_sha"]) if st["keeper_sha"] else None
    st["keeper_yield"] = gauge_by_sha.get(st["keeper_sha"]) if st["keeper_sha"] else None
    st["keeper_min"], st["keeper_min_t"] = kr if kr is not None else (None, None)
    st["keeper_file"] = (os.path.basename(str(st["best_zmx"] or "")) or
                         os.path.basename(str(files.get(st["keeper_sha"]) or "")) or None)
    if spec is not None:
        kf = f_by_sha.get(st["keeper_sha"]) if st["keeper_sha"] else None
        st["keeper_ratio"], st["keeper_rows"] = spec_ratio(kf or {}, spec)
        st["rounds"] = spec_rounds(f_hist, spec)
        st["no_gain"] = no_gain_count(st["rounds"])
    return st


# ---- the nominal spec and the design effort (bounds.json: nominal, effort) ----------------------------------------------

NOMINAL_KEY, EFFORT_KEY = "nominal", "effort"
METRICS = ("rwce", "strehl")
DEFAULT_EFFORT = "standard"
# effort -> (stretch s, no-gain rounds N, time floor f as a share of the budget, block cap)
EFFORTS = {"quick": (0.0, 1, 0.0, MAX_BLOCKS), "standard": (0.10, 2, 0.5, MAX_BLOCKS), "thorough": (0.25, 3, 0.8, 5)}
NOISE_REL = 0.01     # a round must beat the best ratio before it by more than this share to count as a gain
HY_TOL = 0.01        # a read matches a spec field within this much normalized field
RATIO_EPS = 1e-9     # float slack on every comparison against a threshold
GUARDRAIL = ("Keep only changes that do not make the lens more sensitive; do not trade NA, working distance, EFL or a "
             "stated cap for performance; do not move the stop unless the brief allows it.")


def _num(v):
    """A finite real number from a number or a numeric string (the server json.loads string arguments), else None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, str):
        try:
            v = float(v.strip())
        except ValueError:
            return None
    return float(v) if isinstance(v, (int, float)) and math.isfinite(v) else None


def nominal_spec(run_dir):
    """-> (spec, error): the per-field nominal spec and design effort from bounds.json, or None."""
    try:
        with open(os.path.join(run_dir, BOUNDS_NAME), encoding="utf-8") as fh:
            b = json.load(fh)
    except (OSError, ValueError):
        return None, None
    if not isinstance(b, dict) or b.get(NOMINAL_KEY) is None:
        return None, None
    n = b[NOMINAL_KEY]
    if not isinstance(n, dict) or n.get("metric") not in METRICS:
        return None, "nominal: metric must be one of %s" % ", ".join(METRICS)
    metric, fields = n["metric"], n.get("fields")
    if not isinstance(fields, list) or not fields:
        return None, "nominal: fields must be a non-empty list of [hy, limit]"
    out = []
    for f in fields:
        if not isinstance(f, (list, tuple)) or len(f) != 2 or any(
                isinstance(x, (bool, str)) or _num(x) is None for x in f):
            return None, "nominal: every field must be [hy, limit] with two numbers"
        hy, lim = float(f[0]), float(f[1])
        if lim <= 0 or (metric == "strehl" and lim > 1):
            return None, "nominal: a limit must be > 0 (and <= 1 for strehl)"
        out.append((hy, lim))
    eff = b.get(EFFORT_KEY)
    eff = eff.strip().lower() if isinstance(eff, str) else None
    return {"metric": metric, "fields": out, "effort": eff if eff in EFFORTS else DEFAULT_EFFORT}, None


_MISSING = object()


def _slot(inp, name):
    """A tool_input value by case-insensitive key (Wave and wave are one slot), else _MISSING."""
    for k, v in inp.items():
        if isinstance(k, str) and k.strip().lower() == name:
            return v
    return _MISSING


def rwce_events(res, inp, now):
    """An ok get_operand of RWCE at wave 0 and hx 0 -> [rwce event {hy, value}], else []. Never raises."""
    try:
        if not isinstance(inp, dict) or not isinstance(res, dict):
            return []
        op = _slot(inp, "operand")
        if not isinstance(op, str) or op.strip().upper() != "RWCE":
            return []
        if _slot(inp, "config") not in (_MISSING, None) or res.get("suspicious_sentinel"):
            return []  # a named configuration is not the file's lens; a sentinel is not a reading
        wave, hx, hy = _slot(inp, "wave"), _slot(inp, "hx"), _slot(inp, "hy")
        if wave is _MISSING or _num(wave) != 0.0:
            return []  # polychromatic only (a wavelength index is not the polychromatic value)
        if hx is not _MISSING and hx is not None and _num(hx) != 0.0:
            return []
        hy = 0.0 if hy is _MISSING or hy is None else _num(hy)
        v = _num(res.get("value") if res.get("value") is not None else res.get("config_headline"))
        if hy is None or v is None:
            return []
        return [{"kind": "rwce", "t": now, "hy": round(hy, 6), "value": v}]
    except Exception:  # noqa: BLE001 -- advice-grade input: never costs the lens tracker
        return []


def strehl_field_events(res, run_dir, now):
    """The per-field polychromatic Strehl of an ok analyze_strehl read -> [strehl_f event]. Never raises."""
    try:
        pf = res.get("per_field") if isinstance(res, dict) else None
        if not isinstance(pf, list):
            return []
        got = []
        for f in pf:
            fe = f.get("field_evaluated") if isinstance(f, dict) else None
            poly = f.get("polychromatic") if isinstance(f, dict) else None
            hy = _num(fe.get("hy")) if isinstance(fe, dict) and not isinstance(fe.get("hy"), str) else None
            v = _num(poly.get("value")) if isinstance(poly, dict) and not isinstance(poly.get("value"), str) else None
            if hy is not None and v is not None:
                got.append([round(hy, 6), v])
        if got:
            return [{"kind": "strehl_f", "t": now, "fields": got}]
        spec, _ = nominal_spec(run_dir)
        if spec is not None and spec["metric"] == "strehl":
            return [{"kind": "error", "t": now, "where": "strehl_spec",
                     "error": "analyze_strehl per_field carries no normalized hy in field_evaluated; the strehl "
                              "spec cannot be read from it"}]
        return []
    except Exception:  # noqa: BLE001
        return []


def spec_read_items(ev):
    """[((metric, hy), value)] of one rwce or strehl_f event (a malformed row adds nothing)."""
    try:
        if ev.get("kind") == "rwce":
            return [(("rwce", float(ev["hy"])), float(ev["value"]))]
        return [(("strehl", float(h)), float(v)) for h, v in ev.get("fields", [])]
    except (KeyError, TypeError, ValueError):
        return []


def field_ratio(metric, value, limit):
    """rwce value / limit; strehl deficit ratio (1 - value) / (1 - limit) (a limit of 1 asks for a perfect lens)."""
    if metric == "rwce":
        return value / limit
    d, room = 1.0 - value, 1.0 - limit
    return d / room if room > 0 else (0.0 if d <= RATIO_EPS else 1e9)


def stretch_target(metric, limit, s):
    """The value a field must reach under stretch s: limit x (1 - s) (rwce) or 1 - (1 - s)(1 - limit) (strehl)."""
    return limit * (1.0 - s) if metric == "rwce" else 1.0 - (1.0 - s) * (1.0 - limit)


def spec_ratio(reads, spec):
    """(ratio, rows) of a read set against the spec: the worst field's read over its limit; None if a field is unread."""
    rows, ratios = [], []
    for hy, lim in spec["fields"]:
        val = None
        for (m, h), v in reads.items():
            if m == spec["metric"] and abs(h - hy) <= HY_TOL + RATIO_EPS:
                val = v
        rows.append((hy, lim, val))
        if val is not None:
            ratios.append(field_ratio(spec["metric"], val, lim))
    return (max(ratios) if len(ratios) == len(rows) else None), rows


def spec_rounds(hist, spec):
    """The ratios of the rounds in completion order; a round is a lens whose reads first became complete."""
    done, out = set(), []
    for sha, reads in hist:
        if sha in done:
            continue
        r, _ = spec_ratio(reads, spec)
        if r is not None:
            done.add(sha)
            out.append(r)
    return out


def no_gain_count(ratios):
    """How many rounds at the end were no gain: not better than the best before them by more than NOISE_REL."""
    best, streak = None, 0
    for r in ratios:
        if best is None or r < best * (1.0 - NOISE_REL) - RATIO_EPS:
            streak = 0
        else:
            streak += 1
        best = r if best is None else min(best, r)
    return streak


def _fmt_field(metric, hy, lim, val, s):
    t = stretch_target(metric, lim, s)
    if metric == "rwce":
        return "hy %g: read %.4f, nominal <= %.4f, stretch target <= %.4f" % (hy, val, lim, t)
    return "hy %g: read %.4f, nominal >= %.4f, stretch target >= %.4f" % (hy, val, lim, t)


def spec_stop(st, elapsed, budget, spec, best, reload_hint):
    """The stop decision against the nominal spec (steps 1 to 4 of the design-effort build brief)."""
    s, n_rounds, floor, _ = EFFORTS[spec["effort"]]
    metric, ratio, rows = spec["metric"], st.get("keeper_ratio"), st.get("keeper_rows") or []
    if ratio is None:
        missing = ", ".join("%g" % hy for hy, _, v in rows if v is None) or ", ".join("%g" % hy for hy, _ in spec["fields"])
        how = ("get_operand RWCE wave 0 at hy" if metric == "rwce" else "analyze_strehl per_field at hy")
        return "block", "spec_not_read", (
            "Not done: the promoted lens %s has no read at spec field(s) %s, and time remains. %s Read %s %s on that "
            "lens (RWCE: polychromatic, hx 0), then save, promote and report again. %s"
            % (best, missing, reload_hint, "RWCE at every spec field:" if metric == "rwce" else "every spec field:",
               "%s %s" % (how, ", ".join("%g" % hy for hy, _ in spec["fields"])), clock_text(elapsed, budget)))
    if ratio <= 1.0 - s + RATIO_EPS:
        return "allow", "spec_met", None
    k = st.get("no_gain", 0)
    if k >= n_rounds and elapsed >= floor * budget - RATIO_EPS:
        return "allow", "no_gain", None
    lines = "; ".join(_fmt_field(metric, hy, lim, v, s) for hy, lim, v in rows)
    return "block", "under_spec", (
        "Not done: the promoted lens %s is under the nominal spec's stretch target at ratio %.3f of nominal (needs <= "
        "%.3f), and time remains. Per field: %s. Design effort %s: stretch %.0f %%, %d of %d no-gain rounds. %s %s %s"
        % (best, ratio, 1.0 - s, lines, spec["effort"], 100 * s, k, n_rounds, GUARDRAIL, reload_hint,
           clock_text(elapsed, budget)))


def clock_text(elapsed, budget):
    used, left = elapsed / 60.0, max(0.0, (budget - elapsed) / 60.0)
    msg = "Clock (measured by the run clock hook): %.0f min used of %.0f; %.0f min left." % (
        used, budget / 60.0, left)
    if budget - elapsed < WRAP_NOTE_S:
        msg += " Under %.0f min left: start no new optimize round; measure all fields, save, promote and report." % (
            WRAP_NOTE_S / 60.0)
    return msg


def stop_decision(st, elapsed, budget, the_bar, now=None, lost=False, *, spec=None):
    """-> (decision, why, reason); decision is 'block' or 'allow'. No bar, or lost tracking: no keeper."""
    if st["blocks"] >= (EFFORTS[spec["effort"]][3] if spec is not None else MAX_BLOCKS):
        return "allow", "block_cap", None
    if budget - elapsed <= RESERVE_S:
        return "allow", "reserve", None
    best = st.get("keeper_file") or "the promoted lens"
    reload_hint = "If you released the engine, load_design that file first."
    if not st["promoted"]:
        why, what = "no_promote", "Not done: no lens has been promoted with promote_best, and time remains."
    elif the_bar is None and spec is None:
        return "allow", "no_bar", None
    elif lost:
        return "allow", "tracking_lost", None
    elif spec is not None:
        return spec_stop(st, elapsed, budget, spec, best, reload_hint)
    elif st["keeper_min"] is None:
        why, what = "keeper_not_read", (
            "The promoted lens %s has no Strehl read over all fields, and time remains. %s Then read all fields."
            % (best, reload_hint))
    elif st["keeper_min"] < the_bar:
        read_t = st.get("keeper_min_t")
        at = (" at minute %s" % minute_of(elapsed - (now - read_t))
              if now is not None and isinstance(read_t, (int, float)) else "")
        why, what = "under_bar", (
            "Not done: the promoted lens %s read a lowest polychromatic Strehl of %.3f over all fields%s, under the "
            "target %.2f, and time remains. %s" % (best, st["keeper_min"], at, the_bar, reload_hint))
    else:
        return "allow", "target_shown", None
    reason = ("%s %s Keep working on the brief's steps; a limit is claimed only as the brief's limit rule says. If you "
              "change the lens, measure all four fields, save, promote and report again."
              % (what, clock_text(elapsed, budget)))
    return "block", why, reason


def spec_line(run_dir, events):
    """The extra clock-note line when bounds.json has a valid nominal spec and the promoted lens is fully read."""
    spec, _ = nominal_spec(run_dir)
    if spec is None:
        return None
    st = state(events, spec)
    r = st.get("keeper_ratio")
    if r is None:
        return None
    s = EFFORTS[spec["effort"]][0]
    return ("Spec: the promoted lens is at %.2f of the nominal spec (%s effort: target <= %.2f)." % (r, spec["effort"], 1.0 - s))


def note_due(name, st, now, elapsed, t0):
    """A note follows a decision-point tool, or comes once NOTE_EVERY_S has passed since the last one."""
    last_t = st["last_note_t"]
    due = name in NOTE_TOOLS or now - (last_t if last_t is not None else t0) >= NOTE_EVERY_S
    return due and st["last_note_minute"] != minute_of(elapsed)


# ---- required review (RV): lens states, facts, decisions ---------------------------------------------------------------

def review_mode(arg):
    """OPTIVIBE_REVIEW_MODE, else the registered argument, else note (a bad value is note too)."""
    env = os.environ.get(ENV_REVIEW_MODE, "").strip().lower()
    if env in MODES:
        return env
    return arg if arg in MODES else DEFAULT_MODE


def _required_tokens():
    raw = os.environ.get(ENV_REVIEW_REQUIRED)
    raw = DEFAULT_REQUIRED if raw is None or not raw.strip() else raw
    return [t for t in (x.strip().lower() for x in raw.split(",")) if t]


def unknown_required():
    """Names in OPTIVIBE_REVIEW_REQUIRED that are not a review (a typo must not switch the rule off)."""
    return [t for t in _required_tokens() if t not in REVIEW_FACTS]


def required_reviews():
    """The reviews OPTIVIBE_REVIEW_REQUIRED names (default both). Any unknown name falls back to the default set."""
    toks = _required_tokens()
    if any(t not in REVIEW_FACTS for t in toks):
        toks = DEFAULT_REQUIRED.split(",")
    return toks


def required_facts():
    out = []
    for r in required_reviews():
        out.extend(f for f in REVIEW_FACTS[r] if f not in out)
    return out


def client_key():
    """(endpoint, model) of this session's API endpoint, the key of ENFORCE_CLIENTS."""
    base = os.environ.get(ENV_BASE_URL, "").strip()
    model = os.environ.get(ENV_MODEL, "").strip() or None
    if not base:
        return ("anthropic-api", None)
    try:
        u = urllib.parse.urlsplit(base if "//" in base else "//" + base)
        host, port = (u.hostname or "").lower(), u.port
    except ValueError:
        return (base.lower(), model)
    if host == "anthropic.com" or host.endswith(".anthropic.com"):
        return ("anthropic-api", None)
    return (host + (":%d" % port if port else ""), model)


def enforceable():
    return ENFORCE_CLIENTS.get(client_key()) is True


class _LensState:
    """The facts of one unchanged lens. Shared: a merge points the absorbed state at the survivor (`parent`)."""
    __slots__ = ("facts", "dps", "parent")

    def __init__(self):
        self.facts, self.dps, self.parent = set(), [], None


def _find(st):
    while st.parent is not None:
        st = st.parent
    return st


def _merge(into, other):
    into, other = _find(into), _find(other)
    if into is not other:
        other.parent = into
        into.facts |= other.facts
        into.dps.extend(other.dps)
    return into


class Review:
    """What the log says about review facts: lens states by sha, saved candidates, and their data and PNG paths."""

    def __init__(self):
        self.sha = {}      # file sha -> _LensState
        self.cur = None    # the lens in memory's state, or None
        self.saves = []    # save_candidate records, in order: {"design_name", "seq", "sha", "png"}
        self.dp = {}       # normalised data_path -> state of the render that returned it
        self.png = {}      # normalised png_path -> candidate sha

    def facts_of(self, sha):
        st = self.sha.get(sha)
        return None if st is None else _find(st).facts

    def missing(self, sha):
        have = self.facts_of(sha) or set()
        return [f for f in required_facts() if f not in have]


def review_of(events):
    import design_rules_hook as dr
    rv = Review()
    for ev in events:
        k = ev.get("kind")
        if k == "lens":
            sha = ev.get("sha")
            rv.cur = rv.sha.setdefault(sha, _LensState()) if sha else None
            last = next((x for x in reversed(rv.saves) if x.get("png")), None)
            if sha and last is not None and last["sha"] != sha and not (rv.cur is not None and rv.sha.get(last["sha"])
                                                                         is not None and _find(rv.sha[last["sha"]])
                                                                         is _find(rv.cur)):
                last["abandoned"] = True  # a load of another lens: the agent moved off that checkpoint
        elif k == "changed":
            rv.cur = None
        elif k == "saved":
            sha = ev.get("sha")
            if not sha:
                continue
            if rv.cur is not None:
                cur = _find(rv.cur)
                if sha in rv.sha:
                    cur = _merge(cur, rv.sha[sha])  # two known states are one lens
                rv.sha[sha] = rv.cur = cur
            else:
                rv.cur = rv.sha.setdefault(sha, _LensState())
            if ev.get("via") == "save_candidate":
                rv.saves.append({"design_name": ev.get("design_name"), "seq": ev.get("seq"), "sha": sha,
                                 "png": ev.get("png")})
                if isinstance(ev.get("png"), str) and ev["png"].strip():
                    rv.png[dr.norm_path(ev["png"])] = sha
        elif k == "render":
            dpk = dr.norm_path(ev["data_path"]) if isinstance(ev.get("data_path"), str) and ev["data_path"].strip() else None
            if dpk:
                old = rv.dp.pop(dpk, None)  # a render overwrote that file: whatever it held before is gone
                if old is not None:  # and the old lens must not be told to check a file that now belongs to another
                    o = _find(old)
                    o.dps[:] = [d for d in o.dps if dr.norm_path(d) != dpk]
            if ev.get("counted", True) and rv.cur is not None:  # a render made while the lens is unknown adds no fact
                cur = _find(rv.cur)
                cur.facts.add(ev.get("fact"))
                if dpk:
                    rv.dp[dpk] = cur
                    cur.dps.append(ev["data_path"])
        elif k == "acheck":
            st = rv.dp.get(dr.norm_path(ev.get("path", "")))
            if st is not None:
                _find(st).facts.add("acheck")
        elif k == "vread":
            sha = rv.png.get(dr.norm_path(ev.get("path", "")))
            if sha in rv.sha:
                _find(rv.sha[sha]).facts.add("vread")
        elif k == "vrec":
            if ev.get("sha") in rv.sha:
                _find(rv.sha[ev["sha"]]).facts.add("vrec")
    return rv


def _hex64(v):
    return isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdefABCDEF" for c in v)


def review_events(name, ok, res, data):
    """Log events one optivibe tool call adds about review facts (Read and Grep go to read_events)."""
    named = agent_type_of(data)
    main_agent = not data.get("agent_id") and not named
    if ok and name in RENDER_FACTS and (named == ABERRATION_TYPE or isinstance(res.get("data_path"), str)):
        return [{"kind": "render", "tool": name, "fact": RENDER_FACTS[name], "data_path": res.get("data_path"),
                 "counted": named == ABERRATION_TYPE, "agent_id": data.get("agent_id")}]
    if ok and name == "record_findings" and main_agent and _hex64(res.get("zmx_sha256")):
        return [{"kind": "vrec", "sha": res["zmx_sha256"].lower()}]
    return []


def read_events(data, rv):
    """A Read or Grep counts only when it names a data_path or png_path the log already holds."""
    import design_rules_hook as dr
    tn, inp = data.get("tool_name"), data.get("tool_input")
    inp = inp if isinstance(inp, dict) else {}
    named = agent_type_of(data)
    p = inp.get("file_path") if tn == "Read" else inp.get("path")
    if not isinstance(p, str) or not p.strip():
        return []
    cwd = data.get("cwd")
    if not os.path.isabs(p) and isinstance(cwd, str) and cwd.strip():
        p = os.path.normpath(os.path.join(cwd, p))  # a relative path names a file under the event's cwd
    n = dr.norm_path(p)
    if not data.get("agent_id") and not named and n in rv.dp:
        return [{"kind": "acheck", "tool": tn, "path": p}]
    if tn == "Read" and named == VISION_TYPE and n in rv.png:
        return [{"kind": "vread", "path": p, "agent_id": data.get("agent_id")}]
    return []


def is_lost(sdir):
    return os.path.exists(os.path.join(sdir, LOST_NAME))


def mark_lost(sdir, why):
    """Create tracking_lost (create-if-absent, no lock needed). Never raises."""
    try:
        os.makedirs(sdir, exist_ok=True)
        with open(os.path.join(sdir, LOST_NAME), "x", encoding="utf-8") as fh:
            fh.write("%s %r\n" % (why, time.time()))
    except OSError:
        pass


LOST_NOTE = ("Lens tracking was lost in this session (a hook fault); the review rule and the Strehl checks at Stop are "
             "off for the rest of it. When Stop checks are enforced with a run budget, a Stop still needs a promoted "
             "lens, and the yield target if one is set.")
UNPROBED_NOTE = "enforcement is off here: this endpoint has not been probed for reviewer identity."
COVER_LINE = "A review covers the lens until the next call that changes it."


def _next_call(rv, sha, fact):
    st = _find(rv.sha[sha]) if sha in rv.sha else None
    png = next((x["png"] for x in rv.saves if x["sha"] == sha and x.get("png")), None)
    if fact == "fan":
        return "aberration: no ray fan by an aberration-reviewer on this lens: dispatch aberration-reviewer"
    if fact == "fcd":
        return ("aberration: no field curvature/distortion render by an aberration-reviewer on this lens: dispatch "
                "aberration-reviewer")
    if fact == "acheck":
        dp = st.dps[-1] if st is not None and st.dps else "the returned data_path"
        return "aberration: renders done, not checked: Grep one quoted value in %s" % dp
    if fact == "vread":
        return "vision: no vision-reviewer Read of this candidate's PNG (%s): dispatch vision-reviewer" % (png or "png_path")
    return "vision: no record_findings for this candidate: call record_findings (an empty array if there are none)"


def review_text(rv, sha, missing, seq=None, design=None, promote=True):
    if promote:
        what = "seq %s (sha %s)" % (seq, sha[:12])
    elif seq is not None:
        what = "the promoted lens, seq %s (sha %s)" % (seq, sha[:12])
    else:
        what = "the promoted lens (sha %s)" % sha[:12]
    lines = [("Review incomplete: %s is not fully reviewed." if promote else "Not done: %s is not fully reviewed.") % what]
    lines += [_next_call(rv, sha, f) + "." for f in missing]
    full = [x for x in rv.saves if x["sha"] != sha and not rv.missing(x["sha"]) and x.get("design_name") == design]
    if full:
        mine = "review seq %s" % seq if seq is not None else "review the promoted one"
        lines.append("seq %s is fully reviewed: promote it, or %s." % (full[-1]["seq"], mine))
    lines.append(COVER_LINE)
    return " ".join(lines)


def count_kind(events, kind):
    return sum(1 for e in events if e.get("kind") == kind)


def exact_nonneg_int(v):
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def server_seq(v):
    """The seq the tool will see (a numeric string counts as its int); None when the tool refuses it."""
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except (ValueError, TypeError, RecursionError):
            return None
    return v if exact_nonneg_int(v) else None


_UNSET = object()


def _effective_render(v):
    """What save_candidate will do with `render`: the server json.loads a string argument, the tool takes bool(value)."""
    if v is _UNSET:
        return True
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except (ValueError, TypeError, RecursionError):
            pass
    return bool(v)


def reviews_done(rv, sha):
    """The required reviews whose facts are all on record for this lens."""
    have = rv.facts_of(sha) or set()
    return [r for r in required_reviews() if all(f in have for f in REVIEW_FACTS[r])]


def pending_checkpoint(rv):
    """The last rendered save with no complete review and not abandoned by a later load, or None."""
    last = next((x for x in reversed(rv.saves) if isinstance(x.get("png"), str) and x["png"].strip()), None)
    if last is None or last.get("abandoned") or reviews_done(rv, last["sha"]):
        return None
    return last


def panel_text(seq, png, held):
    tail = (" Until one review is complete the session is held on this lens: lens-changing calls, rendered saves and "
            "tolerance calls wait." if held else "")
    return ("Review panel for checkpoint seq %s: slow down and review this lens before the next move. Pick the panel "
            "it needs and dispatch it now, in this session and in the foreground, and wait for the replies: "
            "vision-reviewer (design-vision-review, candidate seq %s, figure %s: layout, proportions, angles of "
            "incidence), aberration-reviewer (design-aberration-review on this lens: ray fan, field curvature), or "
            "both; another reviewer agent where the task needs one. Answer every finding before the next move. "
            "Promotion needs both the vision and the aberration review.%s" % (seq, seq, png, tail))


BOUNDS_NAME = "bounds.json"  # in the run dir, written by whoever launches the run; absent -> no at-limit note
BOUND_KEYS = ("max_ct_mm", "min_edge_mm", "min_air_gap_mm", "max_track_mm", "min_wd_mm")
ZMX_MAX_BYTES = 8 * 1024 * 1024
YIELD_KEY = "yield_target"  # bounds.json: the gauge yield a Stop must reach while time is left
YIELD_MAX_BLOCKS = 2


def yield_target(run_dir):
    """The gauge yield target in <run dir>/bounds.json, a number in (0, 1], or None."""
    try:
        with open(os.path.join(run_dir, BOUNDS_NAME), encoding="utf-8") as fh:
            b = json.load(fh)
    except (OSError, ValueError):
        return None
    v = b.get(YIELD_KEY) if isinstance(b, dict) else None
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v <= 1 else None


def gauge_event(name, ok, res, tool_input):
    """A tolerance gauge call -> {"kind": "gauge", "ok", "yield"}: the served yield.yield (joint worst-field), or None."""
    res = res if isinstance(res, dict) else {}
    mode = tool_input.get("mode") if isinstance(tool_input, dict) else None
    if name != "tolerance" or (mode != "gauge" and res.get("mode") != "gauge" and not isinstance(res.get("gauge"), dict)):
        return None
    ys = res.get("yield") if isinstance(res.get("yield"), dict) else res.get("yield_stats")  # served: yield.yield
    y = ys.get("yield") if isinstance(ys, dict) else None
    y = float(y) if ok and isinstance(y, (int, float)) and not isinstance(y, bool) and 0 <= y <= 1 else None
    if gauge_mutated(res):
        y = None  # a read taken on a lens the call left mutated binds to no file and counts for nothing
    return {"kind": "gauge", "ok": bool(ok), "yield": y}


def read_zmx(path):
    """(unit, surfaces) of a saved .zmx; each surface {curv, conic, disz, glass, sd, asph}. None if unreadable."""
    import design_rules_hook as dr
    try:
        with open(dr.long_path(path), "rb") as fh:
            raw = fh.read(ZMX_MAX_BYTES + 1)
    except (OSError, ValueError):
        return None
    if len(raw) > ZMX_MAX_BYTES:
        return None
    text = raw.decode("utf-16", "replace") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig", "replace")
    unit, surfs = None, []
    for line in text.splitlines():
        w = line.split()
        if not w:
            continue
        k = w[0]
        try:
            if k == "UNIT" and len(w) > 1:
                unit = w[1]
            elif k == "SURF":
                surfs.append({"curv": 0.0, "conic": 0.0, "disz": 0.0, "glass": None, "sd": None, "asph": False})
            elif not surfs:
                continue
            elif k == "TYPE":
                surfs[-1]["asph"] = w[1] != "STANDARD"
            elif k == "CURV":
                surfs[-1]["curv"] = float(w[1])
            elif k == "CONI":
                surfs[-1]["conic"] = float(w[1])
            elif k == "DISZ":
                surfs[-1]["disz"] = math.inf if w[1].upper() == "INFINITY" else float(w[1])
            elif k == "GLAS" and w[1].upper() != "MIRROR":
                surfs[-1]["glass"] = w[1]
            elif k == "DIAM":
                surfs[-1]["sd"] = float(w[1])
        except (IndexError, ValueError):
            return None
    return (unit, surfs) if len(surfs) >= 3 else None


def sag(s, h):
    """Sag of a standard surface at height h (+ toward the image), or None for an asphere or a rim past the sphere."""
    if s["asph"] or h is None:
        return None
    c, k = s["curv"], s["conic"]
    x = (1 + k) * c * c * h * h
    return None if x >= 1 else c * h * h / (1 + math.sqrt(1 - x))


def lens_measures(surfs):
    """Elements (centre, edge), internal air gaps, track and the working distance (axial, rim) of a prescription."""
    img = len(surfs) - 1
    glass = [i for i in range(1, img) if surfs[i]["glass"]]
    out = {"ct": [], "edge": [], "air": [], "track": None, "wd": None, "skipped": []}
    if not glass:
        return out
    for i in glass:
        a, b = surfs[i], surfs[i + 1]
        out["ct"].append(("S%d-S%d" % (i, i + 1), a["disz"]))
        sa, sb = sag(a, a["sd"]), sag(b, b["sd"])
        if sa is None or sb is None:
            out["skipped"].append("edge S%d-S%d (asphere or no semi-diameter)" % (i, i + 1))
        else:
            out["edge"].append(("S%d-S%d" % (i, i + 1), a["disz"] - sa + sb))
    for j in range(glass[0] + 1, glass[-1] + 1):
        if surfs[j - 1]["glass"] and not surfs[j]["glass"]:
            k = j
            while k < img and not surfs[k]["glass"]:
                k += 1
            if k < img:
                out["air"].append(("S%d-S%d" % (j, k), sum(surfs[m]["disz"] for m in range(j, k))))
    zs = [surfs[m]["disz"] for m in range(1, img)]
    out["track"] = sum(zs) if all(math.isfinite(z) for z in zs) else None
    if math.isfinite(surfs[0]["disz"]):  # finite object: the specimen is in front of the first glass surface
        f = glass[0]
        axial = surfs[0]["disz"] + sum(surfs[m]["disz"] for m in range(1, f))
        sg = sag(surfs[f], surfs[f]["sd"])
        rim = None if sg is None else axial + min(sg, 0.0)
        side = "S%d" % f
    else:  # infinite object: the specimen sits at the image, behind the last glass surface
        e = glass[-1] + 1
        axial = sum(surfs[m]["disz"] for m in range(e, img))
        sg = sag(surfs[e], surfs[e]["sd"])
        rim = None if sg is None else axial - max(sg, 0.0)
        side = "S%d" % e
    out["wd"] = (side, axial, rim)
    return out


def bounds_note(run_dir, zmx_path, seq):
    """The at-limit note for a rendered save, or None: values within near_fraction of a bound in <run dir>/bounds.json."""
    try:
        with open(os.path.join(run_dir, BOUNDS_NAME), encoding="utf-8") as fh:
            b = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(b, dict):
        return None
    lim = {k: float(b[k]) for k in BOUND_KEYS
           if isinstance(b.get(k), (int, float)) and not isinstance(b.get(k), bool) and b[k] > 0}
    if not lim:
        return None
    nf = b.get("near_fraction", 0.05)
    nf = float(nf) if isinstance(nf, (int, float)) and not isinstance(nf, bool) and 0 <= nf < 1 else 0.05
    if not isinstance(zmx_path, str) or not zmx_path.strip():
        return None
    z = read_zmx(zmx_path if os.path.isabs(zmx_path) else os.path.join(run_dir, zmx_path))
    head = "At-limit check, checkpoint seq %s (limits from %s): " % (seq, b.get("source") or BOUNDS_NAME)
    if z is None:
        return head + "the saved lens file could not be read, so nothing was checked."
    unit, surfs = z
    if unit not in (None, "MM"):
        return head + "the lens is in %s, not mm, so nothing was checked." % unit
    m = lens_measures(surfs)
    hits = []

    def cap(key, what, rows):
        if key in lim:
            for name, v in rows:
                if v >= lim[key] * (1 - nf):
                    hits.append("%s %s %.2f mm is %s the %.2f mm cap (%.0f %%)" % (
                        name, what, v, "past" if v > lim[key] else "at", lim[key], 100 * v / lim[key]))

    def floor(key, what, rows):
        if key in lim:
            for name, v in rows:
                if v <= lim[key] * (1 + nf):
                    hits.append("%s %s %.2f mm is %s the %.2f mm floor" % (
                        name, what, v, "below" if v < lim[key] else "at", lim[key]))

    cap("max_ct_mm", "centre thickness", m["ct"])
    floor("min_edge_mm", "edge thickness", m["edge"])
    floor("min_air_gap_mm", "air gap", m["air"])
    if m["track"] is not None:
        cap("max_track_mm", "track", [("lens", m["track"])])
    if m["wd"] is not None and "min_wd_mm" in lim:
        side, axial, rim = m["wd"]
        low = axial if rim is None else min(axial, rim)
        if low <= lim["min_wd_mm"] * (1 + nf):
            hits.append("working distance at %s is %.2f mm on axis and %s, %s the %.2f mm floor" % (
                side, axial, "not computed at the rim (asphere)" if rim is None else "%.2f mm at the rim" % rim,
                "below" if low < lim["min_wd_mm"] else "at", lim["min_wd_mm"]))
    if not hits:
        return None
    tail = (" Not computed: %s." % "; ".join(m["skipped"])) if m["skipped"] and "min_edge_mm" in lim else ""
    return (head + "; ".join(hits) + ". A value riding its limit is often the form asking for something else: say "
            "whether this one is where you want it." + tail)


RENDER_TEXT = ("Review hold, not a permission denial: a checkpoint save renders the layout, so call save_candidate "
               "again without render=False. render=False is only for a save that records a judgment "
               "(judgment={\"reason\": ...}). The review panel reads that figure.")


def park_text(rv, cp, missing):
    lines = ["Review hold, not a permission denial: checkpoint seq %s (sha %s) has no complete review yet. Finish one "
             "of these reviews (your pick), then go on:" % (cp["seq"], cp["sha"][:12])]
    lines += [_next_call(rv, cp["sha"], f) + "." for f in missing]
    lines.append("Allowed meanwhile: the reviewers' calls, read-only reads, load_design, record_findings, "
                 "release_engine, save_snapshot and a save_candidate that records a judgment. If the lens has changed "
                 "since the save, load_design that candidate's file first, then review.")
    return " ".join(lines)


def _judgment(inp):
    j = inp.get("judgment")
    return isinstance(j, dict) and isinstance(j.get("reason"), str) and bool(j["reason"].strip())


def park_exempt(data, name):
    """True for a reviewer's call, a lens-neutral read, a pass-listed call or a judgment save (no lock)."""
    named = agent_type_of(data)
    if named in (ABERRATION_TYPE, VISION_TYPE):
        return True
    inp = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    return (lens_neutral(name) or name in PK_PASS or (name == "save_candidate" and _judgment(inp)))


def handle_park(data, name, mode, now, sdir):
    """PreToolUse on every optivibe tool but promote_best: the render check and the hold. -> deny or None."""
    if park_exempt(data, name):
        return None
    inp = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    events = read_log(sdir)

    def log(why, **kw):
        append_log(sdir, dict({"kind": "pk", "t": now, "tool": name, "why": why, "mode": mode, "note": None}, **kw))
    if is_lost(sdir):
        log("pk_unavailable")
        return None
    if name == "save_candidate" and not _effective_render(inp.get("render", _UNSET)):
        text, kw, cap_kind, cap = RENDER_TEXT, {"what": "render"}, "render", PK_RENDER_MAX
    else:
        rv = review_of(events)
        cp = pending_checkpoint(rv)
        if cp is None:
            return None
        missing = rv.missing(cp["sha"])
        text, kw, cap_kind, cap = (park_text(rv, cp, missing),
                                   {"what": "park", "seq": cp["seq"], "sha": cp["sha"], "missing": missing},
                                   "park", PK_MAX_BLOCKS)
    eff = "note" if mode == "enforce" and not enforceable() else mode
    if eff != mode:
        text += " (" + UNPROBED_NOTE + ")"
    budget = budget_s()
    if budget is not None and budget - (now - t0_of(events, now)) <= RESERVE_S:
        log("pk_reserve", **kw)
        return None
    if pk_used(events, cap_kind) >= cap:  # denies in enforce, printed notes in note mode: both count
        log("pk_cap", **kw)
        return None
    if eff == "enforce":
        append_log(sdir, dict({"kind": "pk_block", "t": now, "tool": name}, **kw))
        log("pk_deny", **kw)
        import design_rules_hook as dr
        return dr.deny_output(text)
    log("pk_note" if eff == "note" else "pk_miss", note=text if eff == "note" else None, **kw)
    return None


def pk_used(events, what):
    """How many park/render refusals (enforce) or printed notes (note mode) of this kind the session has had."""
    n, pending = 0, None
    for e in events:
        k = e.get("kind")
        if k == "pk_block" and e.get("what") == what:
            n += 1
        elif k == "pk" and e.get("why") == "pk_note":
            pending = e.get("what")
        elif k == "pk_noted" and pending is not None:
            n += 1 if pending == what else 0
            pending = None
    return n


def park_holds(events):
    """Would the next lens-changing call be held? (The panel note says so only when it would.)"""
    budget = budget_s()
    if budget is not None and budget - (time.time() - t0_of(events, time.time())) <= RESERVE_S:
        return False
    return pk_used(events, "park") < PK_MAX_BLOCKS


def handle_pre(data, mode, now, run_dir, sdir):
    """PreToolUse: promote_best goes to RV; every other optivibe tool to the park. `mode` is the review mode."""
    if mode == "off":
        return None
    name = short(data.get("tool_name"))
    if name is None:
        return None
    if name != "promote_best":
        return handle_park(data, name, mode, now, sdir)
    inp = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    events = read_log(sdir)

    def log(why, **kw):
        extra = {"required_unknown": unknown_required()} if unknown_required() else {}
        append_log(sdir, dict({"kind": "rv", "t": now, "where": "pre", "why": why, "mode": mode, "note": None},
                              **dict(extra, **kw)))
    if is_lost(sdir):
        first = not any(e.get("kind") == "rv" and e.get("where") == "pre" and e.get("why") == "rv_unavailable"
                        and e.get("note") for e in events)  # the note was emitted at a promote, not merely decided
        log("rv_unavailable", note=LOST_NOTE if first and mode in ("enforce", "note") else None)
        return None
    seq, design = server_seq(inp.get("seq")), inp.get("design_name")
    if seq is None:
        log("rv_bad_seq")  # the tool refuses it itself
        return None
    rv = review_of(events)
    cand = next((x for x in reversed(rv.saves) if x["seq"] == seq and x["design_name"] == design), None)
    if cand is None:
        log("rv_unknown_seq", seq=seq)
        return None
    missing = rv.missing(cand["sha"])
    if not missing:
        log("reviewed", seq=seq, sha=cand["sha"])
        return None
    eff = "note" if mode == "enforce" and not enforceable() else mode
    text = review_text(rv, cand["sha"], missing, seq, design)
    if eff != mode:
        text += " (" + UNPROBED_NOTE + ")"
    note = text if eff in ("enforce", "note") else None
    budget = budget_s()
    if budget is not None and budget - (now - t0_of(events, now)) <= RESERVE_S:
        log("rv_reserve", seq=seq, sha=cand["sha"], missing=missing, note=note)
        return None
    if count_kind(events, "rv_block") >= RV_MAX_BLOCKS:
        log("rv_cap", seq=seq, sha=cand["sha"], missing=missing)
        return None
    if eff == "enforce":
        append_log(sdir, {"kind": "rv_block", "t": now, "where": "pre", "seq": seq, "sha": cand["sha"],
                          "missing": missing})
        log("rv_deny", seq=seq, sha=cand["sha"], missing=missing)
        import design_rules_hook as dr
        return dr.deny_output(text)
    log("rv_note" if eff == "note" else "rv_miss", seq=seq, sha=cand["sha"], missing=missing, note=note)
    return None


def pk_pending_note(events):
    """The note a park decision in note mode left to print after the call (None once printed)."""
    for e in reversed(events):
        if e.get("kind") == "pk_noted":
            return None
        if e.get("kind") == "pk":
            return e.get("note") if e.get("why") == "pk_note" else None
    return None


def pending_note(events):
    """The note the last promote decision left to print after the promote (None once printed)."""
    for e in reversed(events):
        if e.get("kind") == "rv_noted":
            return None
        if e.get("kind") == "rv":
            return e.get("note")
    return None


_PROGRESS = {"lens_pending": False}  # True while an optivibe post has not yet recorded its lens events


def handle_post(data, mode, now, run_dir, sdir, rv_mode=None):
    rv_mode = review_mode(None) if rv_mode is None else rv_mode
    tn = data.get("tool_name")
    if tn in ("Read", "Grep"):
        if rv_mode != "off":
            for ev in read_events(data, review_of(read_log(sdir))):
                append_log(sdir, dict(ev, t=now))
        return None
    name = short(tn)
    if name is None:
        return None
    import design_rules_hook as dr
    _PROGRESS["lens_pending"] = True
    ok, res = dr.response_ok(data.get("tool_response"))
    append_log(sdir, {"kind": "post", "t": now, "tool": name, "ok": ok, "agent_id": data.get("agent_id")})
    for ev in lens_events(name, ok, res, run_dir, now, data.get("tool_input")):
        append_log(sdir, ev)
    _PROGRESS["lens_pending"] = False
    gv = gauge_event(name, ok, res, data.get("tool_input"))
    if gv:
        append_log(sdir, dict(gv, t=now))
    if rv_mode != "off":
        for ev in review_events(name, ok, res, data):
            append_log(sdir, dict(ev, t=now))
    parts = []
    budget = budget_s()
    if budget is not None and mode != "off":
        events = read_log(sdir)
        st = state(events)
        t0 = t0_of(events, now)
        elapsed = now - t0
        if note_due(name, st, now, elapsed, t0):
            printed = mode in ("enforce", "note")
            append_log(sdir, {"kind": "note", "t": now, "elapsed_s": round(elapsed, 1), "minute": minute_of(elapsed),
                              "printed": printed})
            if printed:
                parts.append(clock_text(elapsed, budget))
                try:
                    sl = spec_line(run_dir, events)
                except Exception:  # noqa: BLE001 -- advice only
                    sl = None
                if sl:
                    parts.append(sl)
    if name == "promote_best" and rv_mode in ("enforce", "note"):
        n = pending_note(read_log(sdir))
        if n:
            append_log(sdir, {"kind": "rv_noted", "t": now})
            parts.append(n)
    if rv_mode in ("enforce", "note") and not data.get("agent_id") and not data.get("agent_type"):
        try:
            parts.extend(panel_parts(name, ok, res, rv_mode, now, sdir, run_dir))
        except Exception as exc:  # the panel note is advice: its fault never costs the clock note
            append_log(sdir, {"kind": "error", "t": now, "where": "panel", "error": repr(exc)[:300]})
    if not parts:
        return None
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": " ".join(parts)}})


def panel_parts(name, ok, res, rv_mode, now, sdir, run_dir=None):
    """The park note left to print, and after an ok rendered save the review panel note and the at-limit note."""
    parts = []
    events = read_log(sdir)
    n = pk_pending_note(events)
    if n:
        append_log(sdir, {"kind": "pk_noted", "t": now})
        parts.append(n)
    if ok and name == "save_candidate" and isinstance(res.get("png_path"), str) and res["png_path"].strip() \
            and not is_lost(sdir):
        rv = review_of(events)
        cp = pending_checkpoint(rv)
        if cp is not None:
            eff = "note" if rv_mode == "enforce" and not enforceable() else rv_mode
            append_log(sdir, {"kind": "panel", "t": now, "seq": cp["seq"], "sha": cp["sha"]})
            parts.append(panel_text(cp["seq"], cp["png"], eff == "enforce" and park_holds(events)))
        try:
            bn = bounds_note(run_dir, res.get("zmx_path"), res.get("seq"))
        except Exception as exc:  # advice only: its fault never costs the panel note
            append_log(sdir, {"kind": "error", "t": now, "where": "bounds", "error": repr(exc)[:300]})
            bn = None
        if bn:
            append_log(sdir, {"kind": "bounds", "t": now, "seq": res.get("seq")})
            parts.append(bn)
    return parts


def rv_stop_part(st, events, rv_mode, now, budget, elapsed, sdir):
    """The RV part of a Stop. -> the block reason, or None (every other outcome is logged here)."""
    def log(why, **kw):
        extra = {"required_unknown": unknown_required()} if unknown_required() else {}
        append_log(sdir, dict({"kind": "rv", "t": now, "where": "stop", "why": why, "mode": rv_mode, "note": None},
                              **dict(extra, **kw)))
    if is_lost(sdir):
        log("rv_unavailable")
        return None
    sha = st["keeper_sha"]
    rv = review_of(events)
    if not sha or sha not in rv.sha:
        log("rv_unknown_seq")
        return None
    missing = rv.missing(sha)
    if not missing:
        return None
    if budget is not None and budget - elapsed <= RESERVE_S:
        log("rv_reserve", sha=sha, missing=missing)
        return None
    if count_kind(events, "rv_block") >= RV_MAX_BLOCKS:
        log("rv_cap", sha=sha, missing=missing)
        return None
    if st["blocks"] >= MAX_BLOCKS:
        log("block_cap", sha=sha, missing=missing)
        return None
    if rv_mode != "enforce" or not enforceable():
        log("rv_would_block", sha=sha, missing=missing)
        return None
    append_log(sdir, {"kind": "rv_block", "t": now, "where": "stop", "sha": sha, "missing": missing})
    cand = next((x for x in reversed(rv.saves) if x["sha"] == sha), {})
    return review_text(rv, sha, missing, cand.get("seq"), cand.get("design_name"), promote=False)


def yield_stop_part(st, events, rv_mode, now, budget, elapsed, run_dir, sdir):
    """Blocks a Stop while time is left and no gauge read reached bounds.json's yield_target. -> reason or None."""
    target = yield_target(run_dir)
    if target is None or budget is None:
        return None
    gauges = [e for e in events if e.get("kind") == "gauge"]
    reads = [e["yield"] for e in gauges if isinstance(e.get("yield"), (int, float))]
    best = st["keeper_yield"]   # the promoted lens's latest read, not the best of the session
    if best is not None and best >= target:
        return None
    def log(why):
        append_log(sdir, {"kind": "yield", "t": now, "why": why, "target": target, "best": best,
                          "n_gauge": len(gauges), "n_reads": len(reads), "mode": rv_mode})
    if budget - elapsed <= RESERVE_S:
        log("yield_reserve")
        return None
    refused = bool(gauges) and not any(e.get("ok") for e in gauges)
    if count_kind(events, "yield_block") >= (1 if refused else YIELD_MAX_BLOCKS) or st["blocks"] >= MAX_BLOCKS:
        log("yield_cap")
        return None
    if rv_mode != "enforce" or not enforceable():
        log("yield_would_block")
        return None
    append_log(sdir, {"kind": "yield_block", "t": now, "target": target, "best": best, "refused": refused})
    left = (budget - elapsed) / 60.0
    if refused:
        got = "Every tolerance gauge call this session was refused, so the yield is not known."
    elif not st["promoted"]:
        got = ("No lens is promoted yet, and the yield is read on the promoted lens: promote the lens you mean to "
               "deliver, then read the gauge on it.")
    elif best is None:
        got = ("No gauge read of the promoted lens has returned a yield; gauge reads of other lenses do not count. "
               "Load the promoted lens and read the gauge on it.")
    else:
        got = "The latest gauge yield read of the promoted lens is %.3f." % best
    return ("Not done: the yield is the score, and the target is %.2f. %s %.0f min of the budget are left, %.0f of them "
            "kept for the final measure, save, promote and report. Use the rest to raise the yield; read it again with "
            "the gauge after each change." % (target, got, left, RESERVE_S / 60.0))


def handle_stop(data, mode, now, run_dir, sdir, rv_mode=None):
    rv_mode = review_mode(None) if rv_mode is None else rv_mode
    events = read_log(sdir)
    spec, spec_err = nominal_spec(run_dir)
    st = state(events, spec)
    budget_all = budget_s()  # RV keeps its reserve whatever the clock mode is
    budget = budget_all if mode != "off" else None
    rv_on = rv_mode != "off" and st["promoted"]
    yield_on = rv_mode != "off" and budget_all is not None and yield_target(run_dir) is not None
    if budget is None and not rv_on and not yield_on:
        return None
    if data.get("background_tasks"):
        # a task is still running: the whole Stop is allowed and no counter moves
        append_log(sdir, {"kind": "stop", "t": now, "decision": "allow", "why": "pending",
                          "enforced": mode == "enforce", "blocks_before": st["blocks"]})
        return None
    elapsed = now - t0_of(events, now)
    if spec_err and budget is not None:
        append_log(sdir, {"kind": "error", "t": now, "where": "nominal", "error": spec_err})  # ignored: fail open
    if budget is not None:
        decision, why, reason = stop_decision(st, elapsed, budget, bar(), now, lost=is_lost(sdir), spec=spec)
    else:
        decision, why, reason = "allow", "no_budget", None
    reasons = [reason] if decision == "block" and mode == "enforce" else []
    rv_reason = rv_stop_part(st, events, rv_mode, now, budget_all, elapsed, sdir) if rv_on else None
    if rv_reason:
        reasons.append(rv_reason)
        why = why + "+rv_review" if decision == "block" else "rv_review"
        decision = "block"
    y_reason = yield_stop_part(st, events, rv_mode, now, budget_all, elapsed, run_dir, sdir) if yield_on else None
    if y_reason:
        reasons.append(y_reason)
        why = why + "+yield" if decision == "block" else "yield"
        decision = "block"
    row = {"kind": "stop", "t": now, "decision": decision, "why": why, "enforced": mode == "enforce",
           "rv_blocked": bool(rv_reason), "yield_blocked": bool(y_reason), "printed": bool(reasons),
           "elapsed_s": round(elapsed, 1), "promoted": st["promoted"], "last_min": st["last_min"],
           "keeper_min": st["keeper_min"], "keeper_sha": st["keeper_sha"],
           "blocks_before": st["blocks"], "stop_hook_active": bool(data.get("stop_hook_active"))}
    if spec is not None and budget is not None:
        row.update(keeper_ratio=st.get("keeper_ratio"), effort=spec["effort"], no_gain=st.get("no_gain"))
    append_log(sdir, row)
    if reasons:
        return json.dumps({"decision": "block", "reason": " ".join(reasons)})
    return None


# which -> handler. The required-review rule's `pre` shares the lock and the log with the clock.
HANDLERS = {"pre": handle_pre, "post": handle_post, "stop": handle_stop}


def main(argv):
    sdir = None
    _PROGRESS["lens_pending"] = False
    try:
        arg, which = argv[1] if len(argv) > 1 else None, argv[2]
        mode, rv_mode = mode_of(arg), review_mode(arg)
        if which == "pre":
            mode = rv_mode
        if mode == "off" and (which == "pre" or rv_mode == "off"):
            return 0
        data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        if which == "pre":  # a call the park never looks at takes no lock (one lock timeout ends RV for the session)
            nm = short(data.get("tool_name"))
            if nm is None or (nm != "promote_best" and park_exempt(data, nm)):
                return 0
        run_dir = data.get("cwd") or os.getcwd()
        sdir = sdir_of(data.get("session_id"))
        import design_rules_hook as dr
        stack = contextlib.ExitStack()
        try:
            held = stack.enter_context(dr.locked(sdir))
        except BaseException as exc:  # the lock itself raised: this call's events cannot be trusted to be logged
            mark_lost(sdir, "lock_raised " + repr(exc)[:200])
            raise
        with stack:
            if not held:
                mark_lost(sdir, "lock_timeout")
                return 0
            fn = HANDLERS.get(which)
            if fn is None:
                out = None
            elif which == "pre":
                out = fn(data, mode, time.time(), run_dir, sdir)
            else:
                out = fn(data, mode, time.time(), run_dir, sdir, rv_mode=rv_mode)
        if out:
            sys.stdout.write(out + "\n")
    except BaseException as exc:  # fail open, always
        try:
            if _PROGRESS["lens_pending"] and sdir:  # a post died before its lens events were recorded: the review may be stale
                mark_lost(sdir, "post_fault " + repr(exc)[:200])
            if sdir and os.path.isdir(sdir):
                append_log(sdir, {"kind": "error", "t": time.time(), "error": repr(exc)[:500]})
        except BaseException:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
