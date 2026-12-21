"""Live run viewer: a read-only localhost page over a run folder.

Usage: optivibe-viewer [run folder] [--port 8765] [--idle 180] [--transcript FILE] [--quit-unviewed MIN]
       optivibe-viewer --browse [ROOT ...] [--port 8780] [--idle 180]     (past-run inspection: a run list over the roots)
"""
import sys
import argparse, ast, collections, glob, hashlib, importlib.util, json, math, os, re, stat, threading, time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
RO = tuple("analyze_ get_ read_ check_ describe_ list_ trace_ render_ lookup_ find_ dump_ save_ record_ promote_ dry_run".split())
RENDERS = ("render_ray_fan", "render_field_curvature_distortion")
SAVE_ID = re.compile(r"\{'ok': True, 'design_name': '([^']*)', 'label': (?:'[^']*'|\"[^\"]*\"), 'seq': (\d+), ")   # read by position, with match on the whole return: the label is one quoted value, so text inside it cannot supply the seq
REVIEW_FIG = re.compile(r"'path': '[^']*?[\\/](review_\d+)[\\/]+((?:fan|fcd)_c\d{1,3}(?:_body)?\.png)'")
CAND_DIR = re.compile(r"'candidates_dir': '([^']*)'")                          # in the head of a save return
SYS_FILE = re.compile(r"'system_file': '([^']*)'")                             # in the head of a load_design return
THERMAL_MAX = 10
THERMAL_KEEP = ("housing", "units", "nominal_c", "range_c", "rows", "worst", "nominal_check", "refocus", "glass_td_missing",
                "glass_td_reason", "design_untouched", "temperatures_c", "restored", "state_mutated", "recovery",
                "prescription_changed", "merit_before", "merit_after", "merit_note", "focus_table", "warning",
                "error_family", "reason", "error")
YIELD_MAX = 200
PERF_MAX = 200                                      # reads kept in the MTF series
FIELDS_RE = re.compile(r"'field_type': '([A-Za-z]+)', 'fields': (\[\[[0-9eE.+\-, \[\]]*\]\])")      # the field type and its [x, y, weight] rows in a lens_spec return (first 2000 chars of it)
PERF_SNAP = ("mtf", "spot", "dist", "ri", "efl", "wfno", "merit")           # the snapshot reads the performance table shows with the lens they were read on (a saved id, or None)
WAVES_RE = re.compile(r"'wavelengths': (\[\[[0-9eE.+\-, \[\]]*\]\])")      # the [um, weight] list in a lens_spec return (first 2000 chars of it)
YIELD_MODES = {"gauge": "gauge", "quick_yield": "qy"}
GATE = {"png": 5.0, "zmx": 2.0, "trail": 2.0, "bounds": 2.0}          # minimum file age in seconds before an open
BRIEF_NAMES = ("PROMPT.md", "brief.md")             # the only names /api/brief ever opens, first present wins, in the run folder only
BRIEF_CAP = 512 * 1024
SUBAGENT_TOOLS = ("Agent", "Task")
PAST_S = 3600.0                                     # quiet this long = a past run
ROOTS_FILE = os.path.join(os.path.expanduser("~"), ".optivibe", "viewer-roots.txt")     # the one file the server writes
_LM = []


def lens_model():
    """The lens_model module, loaded on first use: the sibling module when this file is imported as part of the package, else by path
    (python run_viewer.py run from a source checkout)."""
    if not _LM:
        if __package__:
            from . import lens_model as mod
        else:
            spec = importlib.util.spec_from_file_location("lens_model", os.path.join(HERE, "lens_model.py"))
            mod = importlib.util.module_from_spec(spec)
            sys.modules["lens_model"] = mod
            spec.loader.exec_module(mod)
        _LM.append(mod)
    return _LM[0]


def _long(p):
    """Windows: an absolute path of 248+ characters gets the extended-length prefix, so open and stat work without LongPathsEnabled."""
    a = os.path.abspath(p)
    return "\\\\?\\" + a if os.name == "nt" and len(a) >= 248 and not p.startswith("\\\\") else p


def dstat(path, memo=None):
    """stat of one file by listing its folder and taking DirEntry.stat(). A path-based os.stat opens a handle on the file, and on
    Windows that can make the harness's os.replace onto that name fail (WinError 5); scandir's DirEntry.stat does not (measured 0 of 1600).
    Raises OSError (FileNotFoundError) when the name is not there now, like os.stat. With a memo dict a folder is listed at most once
    ({normcase(folder): {normcase(name): DirEntry}}); the caller owns its lifetime (the viewer clears it at every refresh)."""
    d, name = os.path.split(path)
    ents = memo.get(os.path.normcase(d)) if memo is not None else None
    if ents is None and memo is None:
        with os.scandir(d or ".") as it:                    # one name, no memo: stop at the exact-case entry, never build the folder's dict (a 700-save folder read once per file was quadratic)
            for e in it:
                if e.name == name:
                    return e.stat()
    if ents is None:
        with os.scandir(d or ".") as it:
            ents = {os.path.normcase(e.name): e for e in it}
        if memo is not None:
            memo[os.path.normcase(d)] = ents
    if os.path.normcase(name) in ents:
        return ents[os.path.normcase(name)].stat()
    raise FileNotFoundError(2, "not in folder", path)


def read_file(path, kind="log", start=0, length=None):
    """The only open() on a run-folder path. Returns bytes, or None for 'not now' (any OSError, BEST_*, too young)."""
    if os.path.basename(path).startswith("BEST_"):
        return None
    try:
        age = time.time() - dstat(path).st_mtime
        if age < GATE.get(kind, -1.0):                      # appended-only files (log kinds) have no age gate
            sys.stderr.write("not now: %s (%.1f s old)\n" % (path, age))
            return None
        with open(_long(path), "rb") as f:
            f.seek(start)
            return f.read() if length is None else f.read(length)
    except OSError:
        return None


def mtime(p):
    try:
        return os.path.getmtime(_long(p))
    except OSError:
        return None


def ts_of(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return None


def lit(s):
    try:
        return ast.literal_eval(s) if s else None
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return None


def logged_path(s):
    """A path as it stands in a result_repr (doubled backslashes), folded for comparison: one forward slash per separator run,
    no trailing slash, lower case."""
    return re.sub(r"[\\/]+", "/", str(s)).rstrip("/").lower()


def thermal_entry(r, status, family, base):
    """One env-panel entry from a logged thermal row. Never raises.
    Returns {"seq", "ts", "status", "family", "base", "mode", "readable"} plus each THERMAL_KEEP key the parsed result holds.
    readable is False when lit(result_repr) is not a dict (then no result key is copied) or when the kept values cannot be written as JSON
    (json.dumps(clean(...), allow_nan=False), the form the server sends); then no result key is copied either, except that a refused or
    raised row whose parse holds design_untouched carries it as the boolean "is True", so a refused row that changed the lens stays an edit.
    mode is result["mode"], else the 'mode' value read from the args text by regex, else "?"."""
    try:
        res = lit(r.get("result_repr"))
        ok = isinstance(res, dict)
        m = re.search(r"'mode': '([^']*)'", str(r.get("args") or ""))
        mode = (res.get("mode") if ok else None) or (m.group(1) if m else "?")
        out = {"seq": r.get("seq"), "ts": r.get("ts"), "status": status, "family": family, "base": base, "mode": mode if isinstance(mode, str) else "?",
               "readable": ok}
        if ok:
            kept = {k: res[k] for k in THERMAL_KEEP if k in res}
            try:
                json.dumps(clean(dict(out, **kept)), allow_nan=False)      # the form the server sends: a set or an inf key makes the entry unreadable
                out.update(kept)
            except Exception:
                out["readable"] = False                     # keeps seq, ts, status, family, base and mode; copies no result key
                if status != "ok" and "design_untouched" in res:
                    out["design_untouched"] = res["design_untouched"] is True      # a refused row that changed the lens is still an edit
        return out
    except Exception:                                       # a row the page cannot read is still one entry
        return {"seq": r.get("seq") if isinstance(r, dict) else None, "ts": None, "status": status, "family": family, "base": base, "mode": "?", "readable": False}


def num01(v):
    """v as a float when it is a finite number in [0, 1] (never a bool), else None."""
    f = finite(v)
    return f if f is not None and 0 <= f <= 1 else None


def whole(v):
    """v when it is an int that is not a bool and not negative, else None."""
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def interval(iv, point, hi_null_ok=False, unit=True):
    """{"lo", "hi"[, "hi_reason"]} from a served interval dict, else None. lo and hi are finite numbers (in [0, 1] when unit) with lo <= point <= hi;
    no point (None) gives None. With hi_null_ok (the p90 interval: null below 36 trials, or with failed trials above the rank) a null hi
    is kept with the served hi_reason, and lo <= point still holds."""
    if not isinstance(iv, dict) or finite(point) is None:
        return None
    lo, hi = finite(iv.get("lo")), finite(iv.get("hi"))
    if lo is None or (hi is None and not (hi_null_ok and iv.get("hi") is None)):
        return None
    if unit and (not 0 <= lo <= 1 or (hi is not None and not 0 <= hi <= 1)):
        return None
    if lo > point or (hi is not None and point > hi):
        return None
    out = {"lo": lo, "hi": hi}
    if hi is None:
        why = iv.get("hi_reason")
        out["hi_reason"] = why[:200] if isinstance(why, str) else None
    return out


def yield_mode(r):
    """"gauge" or "quick_yield" when the call's args name that mode, else None (the cheap string test first: a sensitivity call costs no parse)."""
    a = r.get("args") or ""
    if "'mode': 'gauge'" not in a and "'mode': 'quick_yield'" not in a:
        return None
    d = lit(a)
    m = d.get("mode") if isinstance(d, dict) else ("gauge" if "'mode': 'gauge'" in a else "quick_yield")
    return m if m in YIELD_MODES else None


def yield_entry(r, status, family, lens):
    """One Yield-tab entry from a logged tolerance row of mode gauge or quick_yield. Never raises. lens is the anchor ref the read was taken
    against (("id", cid) or ("file", name)), or None when no live anchor named a saved lens. Returns None for any other mode.
    A refused or raised call is {"kind", "seq", "ts", "ok": False, "family"}. An ok call whose return cannot be parsed (the log cut it) is
    {"kind", "seq", "ts", "ok": True, "cut": True, "lens"}. Every number is None unless it is finite (a yield and a Quick Yield value also lie
    in [0, 1]); n_pass and n_trials are both ints with n_pass <= n_trials or both None."""
    try:
        mode = yield_mode(r)
        if mode is None:
            return None
        kind = YIELD_MODES[mode]
        out = {"kind": kind, "seq": r.get("seq"), "ts": r.get("ts"), "ok": status == "ok"}
        if status != "ok":
            out["family"] = family
            return out
        out["lens"] = lens
        res = lit(r.get("result_repr"))
        if not isinstance(res, dict):                       # the log cut the return (or it is not a repr): no numbers, and the row says so
            out["cut"] = True
            return out
        y = res.get("yield") if isinstance(res.get("yield"), dict) else {}      # a return that parsed but holds no yield dict gives null fields, not "cut"
        val = lambda d: (d.get("value") if isinstance(d, dict) else None)
        if kind == "gauge":
            n_pass, n_trials = whole(y.get("n_pass")), whole(y.get("n_trials"))
            if n_pass is None or n_trials is None or n_pass > n_trials:
                n_pass = n_trials = None
            out.update(yield_=num01(y.get("yield")), n_pass=n_pass, n_trials=n_trials, n_at_bound=whole(y.get("n_at_bound")),
                       threshold=finite(y.get("threshold")), p90=finite(y.get("p90")))
            out["yield"] = out.pop("yield_")
            out["yield_interval"] = interval(y.get("yield_interval"), out["yield"])
            out["p90_interval"] = interval(y.get("p90_interval"), out["p90"], hi_null_ok=True, unit=False)
        else:
            f = y.get("field")
            why = y.get("se_reason")
            out.update(value=num01(y.get("value")), se=finite(y.get("se")), se_reason=why[:200] if isinstance(why, str) else None, threshold=finite(y.get("threshold")),
                       field=whole(f), uncertain=y.get("selection_uncertain") is True,
                       p50=finite(val(res.get("p50"))), p90=finite(val(res.get("p90"))))
        return out
    except Exception:
        return {"kind": "gauge", "seq": r.get("seq") if isinstance(r, dict) else None, "ts": None, "ok": False, "family": "unreadable"}


def clean(o):
    if isinstance(o, float):
        return "inf" if math.isinf(o) and o > 0 else ("-inf" if math.isinf(o) else (None if math.isnan(o) else o))
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    return o


def cid(design, seq):
    return "%s:%d" % (design, seq)


def safe_join(base, name):
    """base/name only when name is one plain file name, else None so the result stays inside base. No realpath: it opens a handle on the
    file on every poll, and a handle on a saved candidate's PNG makes the harness's os.replace onto that name fail on Windows."""
    if not isinstance(name, str) or not name or name != os.path.basename(name.replace("\\", "/")) or name in (".", ".."):
        return None
    return os.path.join(base, name)


# ---------------------------------------------------------------- discovery
def cand_dirs(root):
    return [d for d in [os.path.join(root, "candidates", "zmx")] + sorted(glob.glob(os.path.join(root, "*", "candidates", "zmx")))
            if os.path.isdir(d)]


def pick_zdir(root):
    """The candidates folder the run view opens (and the list reads): the one whose manifest is newest, else its own mtime; None when none."""
    dirs = cand_dirs(root)
    return max(dirs, key=lambda d: os.path.getmtime(os.path.join(d, "manifest.jsonl")) if os.path.exists(os.path.join(d, "manifest.jsonl")) else os.path.getmtime(d)) if dirs else None


def resolve_run(start):
    is_run = lambda d: os.path.isfile(os.path.join(d, "optivibe_interactions.jsonl")) or bool(cand_dirs(d))
    if not start or not os.path.isdir(start):
        return None
    if is_run(start):
        return start
    best = None
    for e in sorted(os.listdir(start)):
        lg = os.path.join(start, e, "optivibe_interactions.jsonl")
        if os.path.isfile(lg) and (best is None or os.path.getmtime(lg) > best[0]):
            best = (os.path.getmtime(lg), os.path.join(start, e))
    return best[1] if best else None


# ---------------------------------------------------------------- tails
class Tail:
    """Reads [offset, size) of an appended-only file through read_file; keeps whole lines; resets when the file shrinks."""

    def __init__(self, path):
        self.path, self.off, self.reset = path, 0, False

    def lines(self):
        self.reset = False
        try:
            size = os.stat(_long(self.path)).st_size
        except OSError:
            return []
        if size < self.off:
            self.off, self.reset = 0, True
        if size == self.off:
            return []
        data = read_file(self.path, "log", self.off, size - self.off)
        end = -1 if data is None else data.rfind(b"\n")
        if end < 0:
            return []
        self.off += end + 1
        return [l for l in data[:end].split(b"\n") if l.strip()]

    def rows(self):
        out = []
        for l in self.lines():
            try:
                out.append(json.loads(l.decode("utf-8", "replace")))
            except ValueError:
                out.append(None)                                    # a complete line that is not JSON: the caller counts it as an edit
        return out


CUT_TAIL = re.compile(r"\.\.\.\[truncated \d+ chars\]$")          # _io.safe_repr's in-band marker for a cut return


def at_envelope_top(text, needle):
    """True when needle starts at the envelope's own top level (brace depth 1, outside any quoted string), never in quoted text."""
    depth, quote, i, n = 0, None, 0, len(text)
    while i < n:
        c = text[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = None
        else:
            if depth == 1 and text.startswith(needle, i):
                return True
            if c in "'\"":
                quote = c
            elif c in "{[(":
                depth += 1
            elif c in "}])":
                depth -= 1
        i += 1
    return False


def classify_call(r):
    e = r.get("exception")
    if e is not None:
        return "error", (e.get("type") if isinstance(e, dict) else str(e))[:60]
    rr = r.get("result_repr") or ""
    head = rr[:4000]
    if rr.startswith("{'ok': False") or at_envelope_top(head, "'result': {'ok': False"):
        m = re.search(r"'error_family': '([^']+)'", head)
        return "refused", m.group(1) if m else ""
    return "ok", ""


# ---------------------------------------------------------------- metrics + trend
def strehl_value(pf):
    """The polychromatic Strehl of one per-field entry when it is a finite number, else None."""
    try:
        v = pf["polychromatic"]["value"]
    except (KeyError, TypeError):
        return None
    return finite(v)


def finite(v):
    """v as a float when it is a finite number (not a bool or the harness's 'nan' string), else None."""
    try:
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None
    except OverflowError:                                   # an int such as 10**400 is no number the page can draw
        return None


def mtf_read(res):
    """({freq key: [min(T, S) per field]}, field count, sampling grid, sampling_too_low) of one ok get_mtf return, or None.
    The diffraction-limit series is dropped by its index. A frequency with any non-finite T or S is left out whole; no frequency left = None.
    A return that says config_evaluated is not 1 is another configuration's read: None."""
    if not isinstance(res, dict) or ("config_evaluated" in res and res["config_evaluated"] != 1):
        return None
    ser = res.get("series")
    if not isinstance(ser, list):
        return None
    if res.get("diffraction_limit_shown") is True:
        ser = [x for x in ser if not (isinstance(x, dict) and x.get("index") == res.get("diffraction_limit_series"))]
    fields = []
    for x in ser:
        at = x.get("at") if isinstance(x, dict) else None
        if not isinstance(at, list) or not at:
            return None
        row = {}
        for a in at:
            f, t, g = (finite(a.get(k)) if isinstance(a, dict) else None for k in ("frequency", "tangential", "sagittal"))
            row["%g" % f if f is not None else None] = min(t, g) if t is not None and g is not None else None
        fields.append(row)
    if not fields:
        return None
    keys = [k for k in fields[0] if k is not None and all(f.get(k) is not None for f in fields)]
    if not keys:
        return None
    sm = res.get("sampling") if isinstance(res.get("sampling"), dict) else {}
    esc = sm.get("escalation") if isinstance(sm.get("escalation"), list) and sm.get("escalation") else [{}]
    grid = sm.get("applied") if isinstance(sm.get("applied"), int) and not isinstance(sm.get("applied"), bool) else None
    return {k: [f[k] for f in fields] for k in keys}, len(fields), grid, bool(isinstance(esc[-1], dict) and esc[-1].get("sampling_too_low") is True)


def targets_of(b):
    """(targets, error) from a parsed bounds.json: the validated `targets` block (schema 1), or (None, message) for a schema this viewer does not read.
    Every key is judged alone: a malformed one drops that one target. No `targets` key (or no dict) is (None, None)."""
    t = b.get("targets") if isinstance(b, dict) else None
    if not isinstance(t, dict):
        return None, None
    sc = t.get("schema")
    if isinstance(sc, bool) or not isinstance(sc, int):
        return None, "targets has no usable schema"
    if sc != 1:
        return None, "targets schema %d not supported" % sc
    fl = t.get("fields")
    fields = [finite(x) for x in fl] if isinstance(fl, list) and 0 < len(fl) <= 40 else None
    fields = fields if fields and all(x is not None for x in fields) else None
    unit = t.get("field_unit")
    mtf = []
    for e in (t.get("mtf") if isinstance(t.get("mtf"), list) else [])[:4]:
        f = finite(e.get("frequency")) if isinstance(e, dict) else None
        fv = e.get("floors") if isinstance(e, dict) else None
        fv = [finite(x) for x in fv] if isinstance(fv, list) and 0 < len(fv) <= 40 else finite(fv)
        ok = f is not None and f > 0 and fv is not None and (all(x is not None and 0 <= x <= 1 for x in fv) if isinstance(fv, list) else 0 <= fv <= 1)
        if ok and not (isinstance(fv, list) and fields and len(fv) != len(fields)):
            mtf.append({"key": "%g" % f, "frequency": f, "floors": fv})
    pos = lambda v, hi=None: finite(v) if finite(v) is not None and finite(v) > 0 and (hi is None or finite(v) <= hi) else None
    n = len(fields) if fields else next((len(e["floors"]) for e in mtf if isinstance(e["floors"], list)), None)
    return {"lead": t.get("lead") if t.get("lead") in ("mtf", "rwce", "strehl") else None, "fields": fields, "field_unit": unit[:40] if isinstance(unit, str) else None,
            "n": n, "mtf": mtf, "wavelength_um": pos(t.get("wavelength_um")), "distortion_max_pct": pos(t.get("distortion_max_pct")),
            "relative_illumination_min": pos(t.get("relative_illumination_min"), 1)}, None


class Metrics:
    def __init__(self):
        self.edits, self.snap, self.base, self.per_cand, self.cand_path = 0, {}, "?", {}, {}
        self.trend = {"strehl": [], "merit": [], "breaks": [], "merit_edits": []}
        self.calls, self.n_rows, self.first_ts, self.last_ts = [], 0, None, None
        self.anchor, self.rv, self.cdirs, self.thermal, self.n_thermal = None, {}, set(), [], 0
        self.yields, self.n_yield = [], 0
        self.mtf, self.mtf_n, self.mtf_seg = [], None, 0          # the MTF series; the field count of the last kept read; the segment number (a count change starts a new one)
        self.fields, self.loads, self.loaded, self.cur_save = None, 0, None, None         # the field list in force ({"type", "y"}) as a row stated it; the load_design count; what the last load_design named ({"ref", "edits", "seq"})
        self.prior = {}                                             # round 4: the newest snapshot read of each metric taken before the last load_design (the page dims it when nothing newer exists)
        self.waves, self.waves_assumed = None, False                # the wavelength list in force (um, in index order), and whether a load_design may have changed it

    def apply(self, r, who="main"):
        tool = r["call"].split("(")[0]
        t = ts_of(r["ts"])
        status, family = classify_call(r)
        slow = tool == "duration_watchdog" or r.get("intent") == "slow_call"       # the server's slow-call breadcrumb is no tool call: it changes no lens, anchor or snapshot (exact match, not an RO prefix)
        th = thermal_entry(r, status, family, self.base) if tool == "thermal" else None
        if th is not None:
            self.thermal.append(th)
            del self.thermal[:-THERMAL_MAX]
            self.n_thermal += 1
        if tool == "tolerance":                              # before the refused early return and before the edits bump: the read is taken against the anchor as it stood before the call
            ye = yield_entry(r, status, family, self.anchor[0] if self.anchor is not None and self.anchor[1] == self.edits else None)
            if ye is not None:
                self.yields.append(ye)
                del self.yields[:-YIELD_MAX]
                self.n_yield += 1
        res = lit(r.get("result_repr")) if tool in ("optimize", "analyze_strehl", "get_first_order", "save_candidate", "get_mtf", "get_spot", "analyze_distortion", "analyze_relative_illumination", "set_wavelength", "set_field") and status == "ok" else None
        res = res if isinstance(res, dict) else {}
        self.n_rows += 1
        self.first_ts = self.first_ts if self.first_ts is not None else t
        self.last_ts = t
        txt = str(res.get("verdict", "ok")) if tool == "optimize" and res else status
        self.calls.append({"ts": r["ts"], "seq": r["seq"], "tool": tool, "status": status, "status_txt": txt, "family": family, "who": who,
                           "dur": r["dur_ms"] / 1000.0 if r.get("dur_ms") is not None else None, "args": (r.get("args") or "")[:100]})
        del self.calls[:-20]
        if status != "ok":
            logged = r.get("result_repr") or ""
            gone = "'replaced_prior_system': True" in logged or "'state_mutated': True" in logged      # a refused call that already changed the lens
            cut = CUT_TAIL.search(logged) is not None                  # a cut return may have lost its flag: owner's ruling, a cut is a change
            unparsed_changed = lit(logged) is None and at_envelope_top(logged, "'design_untouched': False")   # e.g. a bare inf in the differences
            if gone or cut or unparsed_changed or (th is not None and th.get("design_untouched", True) is not True):
                self.edits += 1
                if tool in ("apply_lens_spec", "set_field", "load_design"):
                    self.fields = None                           # a refused call that changed the lens may have changed its field list: no list is in force                      # the lens is no longer proven to be the one before this call
            return
        args = lit(r.get("args")) or {}
        stamp = lambda v: {"v": v, "stamp": self.edits, "seq": r["seq"], "ts": r["ts"]}
        if not tool.startswith(RO) and not slow and not (th is not None and th.get("design_untouched") is True):
            self.edits += 1
            if any(w in tool for w in ("operand", "merit", "constraint")):
                self.trend["merit_edits"].append(t)
        rr = r.get("result_repr") or ""
        if tool == "set_wavelength":
            self.set_waves([w.get("value") for w in res.get("wavelengths", []) if isinstance(w, dict)] if isinstance(res.get("wavelengths"), list) else None)
        elif tool in ("apply_lens_spec", "read_lens_spec"):
            m = WAVES_RE.search(rr[:2000])
            self.set_waves([w[0] for w in lit(m.group(1)) or [] if isinstance(w, list) and w] if m else None)
            m = FIELDS_RE.search(rr[:2000])
            self.fields = None if tool == "apply_lens_spec" else self.fields      # an apply that states no list parsed here leaves none in force (a read that states none leaves the one before: it changes nothing)
            if m:
                self.set_fields(m.group(1), [f[1] for f in lit(m.group(2)) or [] if isinstance(f, list) and len(f) > 1])
        elif tool == "set_field":
            self.fields = None                                        # a return that states no usable list leaves none in force
            fl = res.get("fields")
            self.set_fields(res.get("field_type"), [f.get("y") for f in fl if isinstance(f, dict)] if isinstance(fl, list) else None)
        elif tool == "load_design" and self.waves is not None:
            self.waves_assumed = True                              # the list is carried over, not read
        if tool == "save_candidate":
            m = SAVE_ID.match(rr)
            self.anchor = (("id", cid(m.group(1), int(m.group(2)))), self.edits) if m else None
            self.cur_save = {"ref": self.anchor[0], "edits": self.edits, "seq": r["seq"]} if m and self.loads else None      # a save after a load names the lens now in hand
            d = CAND_DIR.search(rr[:1200])
            if d:
                self.cdirs.add(logged_path(d.group(1)))
        elif tool == "load_design":
            m = SYS_FILE.search(rr[:1500])
            p = logged_path(m.group(1)) if m else ""
            ok = p.endswith(".zmx") and os.path.dirname(p) in self.cdirs
            self.anchor = (("file", os.path.basename(p)), self.edits) if ok else None
        elif tool in RENDERS:
            m = REVIEW_FIG.search(rr[:4000])
            if m:
                live = self.anchor is not None and self.anchor[1] == self.edits
                self.rv[(m.group(1), m.group(2))] = (self.anchor[0] if live else None, self.n_rows)
        if tool == "load_design":
            self.prior.update(self.snap)
            self.snap = {}
            self.fields = None                                        # the list the lens file holds now is not one a row stated
            self.loads += 1
            mf = SYS_FILE.search(rr[:1500])
            self.loaded = {"ref": self.anchor[0] if self.anchor is not None else None, "edits": self.edits, "seq": r["seq"],
                           "file": mf.group(1).replace("\\\\", "\\") if mf else None}      # the file as logged (unfolded): the viewer reads it only when it lies under the run
            self.cur_save = None
            p, b = args.get("path"), args.get("best")
            self.base = os.path.basename(str(p).replace("\\", "/")) if p else ("BEST %s" % b if b else "?")
            if who == "main":
                self.trend["breaks"].append(t)
        elif tool == "optimize" and finite(res.get("merit_after")) is not None:
            self.snap["merit"] = dict(stamp(res["merit_after"]), lens=self.live_ref())
            if who == "main":
                self.trend["merit"].append([t, res["merit_after"], r["seq"]])
        elif tool == "analyze_strehl" and "'fields': 'all'" in (r.get("args") or ""):
            vals = [strehl_value(pf) for pf in res.get("per_field", [])]
            if vals and all(v is not None for v in vals):             # one degraded field voids the whole read: no partial minimum
                self.snap["strehl"] = stamp(vals)
                self.trend["strehl"].append([t, min(vals), r["seq"], who == "sub", self.base])
        elif tool == "get_mtf":
            mr = mtf_read(res)
            if mr is not None:
                vals, n, grid, low = mr
                self.mtf_seg += self.mtf_n is not None and n != self.mtf_n          # a field-count change breaks the line
                self.mtf_n = n
                live = self.anchor[0] if self.anchor is not None and self.anchor[1] == self.edits else None
                fi = self.fields if self.fields and len(self.fields["y"]) == n else None      # the list in force at this read, when a row stated one of this count
                self.mtf.append({"t": t, "seq": r["seq"], "ts": r["ts"], "stamp": self.edits, "seg": self.mtf_seg, "lens": live, "grid": grid, "low": low, "v": vals, "fields": fi, "ld": self.loads})
                del self.mtf[:-PERF_MAX]
                self.snap["mtf"] = dict(stamp({"f": vals, "n": n, "grid": grid, "low": low, "fields": fi}), lens=live)
        elif tool == "get_spot" and "per_wave" not in (r.get("args") or "") and "'field'" not in (r.get("args") or ""):
            sp = res.get("spots")
            rms = [finite(x.get("rms")) if isinstance(x, dict) and x.get("valid") is True and x.get("traced") is True else None for x in sp] if isinstance(sp, list) else []
            if res.get("rms_reference") == "polychromatic" and rms and all(x is not None for x in rms):
                self.snap["spot"] = dict(stamp({"max": max(rms), "field": rms.index(max(rms)) + 1, "n": len(rms)}), lens=self.live_ref())
        elif tool == "analyze_distortion":
            pf = res.get("per_field")
            vs = [finite(x.get("value")) for x in pf if isinstance(x, dict)] if isinstance(pf, list) else []
            vs = [abs(x) for x in vs if x is not None]
            mx = max(vs) if vs else (abs(finite(res.get("max_distortion_percent"))) if finite(res.get("max_distortion_percent")) is not None else None)
            if mx is not None:
                self.snap["dist"] = dict(stamp(dict({"max": mx}, **self.wave_of(res))), lens=self.live_ref())
        elif tool == "analyze_relative_illumination":
            mi = finite(res.get("min_relative_illumination"))
            if mi is not None and 0 <= mi <= 1:
                self.snap["ri"] = dict(stamp(dict({"min": mi}, **self.wave_of(res))), lens=self.live_ref())
        elif tool == "get_first_order":
            h = res.get("headline") or {}
            for k, src in (("efl", "effective_focal_length"), ("wfno", "working_f_number")):
                if finite(h.get(src)) is not None:                    # a missing or non-finite value is no measurement: the page shows a dash, never 0
                    self.snap[k] = dict(stamp(finite(h.get(src))), lens=self.live_ref())
        elif tool == "save_candidate" and res.get("design_name") is not None:
            self.per_cand[cid(res["design_name"], res["seq"])] = {k: {"v": v["v"], "seq": v["seq"], "ts": v["ts"], "since": 0}
                                                                  for k, v in self.snap.items() if v["stamp"] == self.edits}
            self.cand_path[cid(res["design_name"], res["seq"])] = str(res.get("zmx_path") or "")      # the file these numbers were measured on
            ref = ("id", cid(res["design_name"], res["seq"]))                  # a read with no edit since is now a read on this saved lens
            for e in self.mtf + [self.snap[k] for k in PERF_SNAP if k in self.snap]:
                if e["stamp"] == self.edits and e["lens"] is None:
                    e["lens"] = ref
            self.base = os.path.basename(str(res.get("zmx_path", "")).replace("\\", "/")) or self.base

    def live_ref(self):
        """The anchor ref of the lens as it stands (a saved lens with no edit since), or None."""
        return self.anchor[0] if self.anchor is not None and self.anchor[1] == self.edits else None

    def set_waves(self, vals):
        """The wavelength list (um, index order) a row states. A list with a non-finite or non-positive entry is not taken."""
        ws = [finite(v) for v in vals] if isinstance(vals, list) else []
        if ws and all(w is not None and w > 0 for w in ws):
            self.waves, self.waves_assumed = ws, False

    def set_fields(self, ftype, ys):
        """The field list in force (type, y values) as a row states it. A list with a non-finite entry is not taken."""
        ys = [finite(y) for y in ys] if isinstance(ys, list) else []
        if ys and all(y is not None for y in ys) and isinstance(ftype, str) and len(ys) <= 40:
            self.fields = {"type": ftype[:40], "y": ys}

    def wave_of(self, res):
        """{"wave": index, "nm": nm, "assumed": bool} for a distortion or RI return: the result carries an index only, resolved here through the list in force."""
        w = res.get("wave")
        i = w if isinstance(w, int) and not isinstance(w, bool) else None
        nm = round(self.waves[i - 1] * 1000, 1) if i is not None and self.waves and 1 <= i <= len(self.waves) else None
        return {"wave": i, "nm": nm, "assumed": bool(nm is not None and self.waves_assumed)}

    def now(self):
        out = {k: dict({"v": v["v"], "seq": v["seq"], "ts": v["ts"], "since": self.edits - v["stamp"]}, **({"lens": v["lens"]} if "lens" in v else {})) for k, v in self.snap.items()}
        out.update(base=self.base, refused_in_20=sum(1 for c in self.calls if c["status"] != "ok"))
        return out


# ---------------------------------------------------------------- transcript + agents
class Transcript:
    def __init__(self, path):
        self.tail, self.msgs, self.uses, self.results, self.open_ids = Tail(path), [], {}, {}, []

    def poll(self):
        for line in self.tail.lines():
            if not (b'"assistant"' in line or b"tool_use" in line or b"tool_result" in line):
                continue
            try:
                d = json.loads(line.decode("utf-8", "replace"))
            except ValueError:
                continue
            content = (d.get("message") or {}).get("content")
            if d.get("type") not in ("assistant", "user"):          # api-request-blob and other untimestamped lines repeat old blocks
                continue
            if d.get("isSidechain") or d.get("parent_tool_use_id") or not isinstance(content, list):
                continue
            t, tur = ts_of(d.get("timestamp") or ""), d.get("toolUseResult")
            tur = tur if isinstance(tur, dict) else {}
            for b in content:
                if not isinstance(b, dict):
                    continue
                if d.get("type") == "assistant" and b.get("type") == "text" and (b.get("text") or "").strip():
                    self.msgs.append({"ts": d.get("timestamp"), "text": b["text"][:600]})
                    del self.msgs[:-5]
                elif b.get("type") == "tool_use" and b.get("id") not in self.uses:
                    self.uses[b["id"]] = {"t": t, "ts": d.get("timestamp"), "name": b.get("name", ""), "input": b.get("input") or {}}
                    self.open_ids.append(b["id"])
                elif b.get("type") == "tool_result":
                    txt = b.get("content")
                    txt = " ".join(x.get("text", "") for x in txt if isinstance(x, dict)) if isinstance(txt, list) else (txt or "")
                    self.results[b.get("tool_use_id")] = {"t": t, "is_error": bool(b.get("is_error")), "agentId": tur.get("agentId"),
                                                         "status": tur.get("status"), "text": str(txt).strip()[:400]}
                    if b.get("tool_use_id") in self.open_ids:
                        self.open_ids.remove(b["tool_use_id"])


class AgentFile:
    """One subagent's own transcript: its tool calls by name (first occurrence of each id)."""

    def __init__(self, path):
        self.tail, self.seen, self.counts, self.last, self.nopt = Tail(path), set(), {}, None, 0

    def poll(self):
        for line in self.tail.lines():
            if b"tool_use" not in line:
                continue
            try:
                d = json.loads(line.decode("utf-8", "replace"))
            except ValueError:
                continue
            for b in (d.get("message") or {}).get("content") or [] if d.get("type") == "assistant" else []:
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("id") not in self.seen:
                    self.seen.add(b["id"])
                    self.nopt += b.get("name", "").startswith("mcp__optivibe__")
                    self.last = b.get("name", "").replace("mcp__optivibe__", "")
                    self.counts[self.last] = self.counts.get(self.last, 0) + 1


def agent_rows(tr, sub_dir, files, idle, now):
    """Dispatch rows from the main transcript, subagent metas and subagent files. Returns (rows, windows)."""
    metas = {}
    for mp in sorted(glob.glob(os.path.join(sub_dir, "agent-*.meta.json"))):
        raw = read_file(mp)
        try:
            m = json.loads(raw.decode("utf-8", "replace")) if raw else None
        except ValueError:
            m = None
        if m:
            metas[m.get("toolUseId")] = (os.path.basename(mp)[6:-10], m)
    rows, windows, known = [], [], {}
    for uid, u in tr.uses.items():
        name, inp, r = u["name"], u["input"], tr.results.get(uid)
        if name in SUBAGENT_TOOLS:
            aid = (r or {}).get("agentId") or metas.get(uid, (None,))[0]
            meta = metas.get(uid, (None, {}))[1]
            known[aid] = inp.get("subagent_type", "?")
            af = files.setdefault(aid, AgentFile(os.path.join(sub_dir, "agent-%s.jsonl" % aid))) if aid else None
            mt = mtime(af.tail.path) if af else None
            bg = bool(inp.get("run_in_background"))
            if r and r["is_error"]:
                state = "REFUSED"
            elif not bg:
                state = "done" if r else "running"
            elif meta.get("finished"):
                state = "done"
            else:
                state = "running" if (mt is not None and now - mt < idle) or (mt is None and r is None) else "stopped, no finish recorded"
            end = r["t"] if r else None
            if state != "REFUSED":
                windows.append((u["t"], end))
            rows.append({"ts": u["ts"], "t": u["t"], "type": inp.get("subagent_type", "?"), "desc": inp.get("description", ""), "id": aid,
                         "state": state, "dur": (end - u["t"]) if end else None, "reuse": False,
                         "refusal": r["text"] if state == "REFUSED" else None, "_af": af, "mt": mt})
        elif name == "SendMessage":
            rows.append({"ts": u["ts"], "t": u["t"], "reuse": True, "to": inp.get("to"), "desc": "(reuse) %s" % inp.get("summary", ""),
                         "dur": None})
    out = []
    for row in rows:
        af = row.pop("_af", None)
        if row["reuse"]:
            if row["to"] not in known:
                continue
            f = files.setdefault(row["to"], AgentFile(os.path.join(sub_dir, "agent-%s.jsonl" % row["to"])))
            f.poll()
            mt = mtime(f.tail.path)
            row.update(type=known[row["to"]], id=row["to"], state="running" if mt and now - mt < 15 else "done", calls={}, n_calls=0, n_optivibe=0, last=None)
        else:
            if af:
                af.poll()
            c = af.counts if af else {}
            row.update(calls=dict(c), n_calls=sum(c.values()), last=af.last if af else None,
                       n_optivibe=af.nopt if af else 0)
        out.append(row)
    return out[::-1], windows


# ---------------------------------------------------------------- the viewer state
class Viewer:
    def __init__(self, start, idle=180.0, transcript=None, past_s=None):
        self.start, self.idle, self.transcript_arg, self.past_s, self.key, self._dirs = start, float(idle), transcript, past_s, None, {}
        self.lock = threading.Lock()
        self.root = self.zdir = self.log = self.tr = None
        self.metrics, self.man_key, self.man_rows, self.cands, self.live = Metrics(), None, [], [], None
        self.parsed, self.agent_files, self.payloads, self._file_hit = {}, {}, {}, None
        self.windows, self.result, self.agents = [], None, []
        self.ytarget = None
        self.tgt = (None, None)                      # the last (targets, error) read from bounds.json

    # -- refresh (all file work; callers hold self.lock). A file that vanishes or is locked mid-poll keeps the last good data.
    def refresh(self):
        self._dirs.clear()                                          # the folder-listing memo lives for one lock hold
        try:
            self._refresh()
        except OSError as e:
            sys.stderr.write("not now: refresh kept the last good data (%s)\n" % e)

    def _refresh(self):
        if self.root is None:
            self.root = resolve_run(self.start)
            if self.root is None:
                return
        self.zdir = pick_zdir(self.root) or self.zdir
        if self.log is None:
            self.log = Tail(os.path.join(self.root, "optivibe_interactions.jsonl"))
        tpath = self.transcript_arg or next(iter(sorted(glob.glob(os.path.join(self.root, "cc-config", "projects", "*", "*.jsonl")),
                                                         key=os.path.getmtime, reverse=True)), None)
        tpath = tpath or (os.path.join(self.root, "events.jsonl") if os.path.exists(os.path.join(self.root, "events.jsonl")) else None)
        if tpath and (self.tr is None or self.tr.tail.path != tpath):
            self.tr = Transcript(tpath)
        if self.tr:
            self.tr.poll()
        self.agents, self.windows = [], []
        if self.tr and not self.tr.tail.path.endswith("events.jsonl"):
            self.agents, self.windows = agent_rows(self.tr, self.tr.tail.path[:-6] + "/subagents", self.agent_files, self.idle, time.time())
        rows = self.log.rows()
        if self.log.reset:
            self.metrics = Metrics()
        for r in rows:
            try:
                t = ts_of(r["ts"])
                self.metrics.apply(r, "sub" if any(a <= t and (b is None or t <= b) for a, b in self.windows) else "main")
            except Exception as e:                                  # one malformed row must not lose the rows after it
                self.metrics.edits += 1                             # an unknown row counts as lens-changing
                sys.stderr.write("skipped one log row (%s: %s)\n" % (type(e).__name__, e))
        if self.result is None and os.path.exists(os.path.join(self.root, "result.json")):
            raw = read_file(os.path.join(self.root, "result.json"))
            try:
                got = json.loads(raw.decode("utf-8", "replace")) if raw else None
            except ValueError:
                got = None
            self.result = got if isinstance(got, dict) else None
        self._manifest()
        self._groups()
        self._live()

    def _manifest(self):
        mp = os.path.join(self.zdir, "manifest.jsonl") if self.zdir else None
        st = os.stat(mp) if mp and os.path.exists(mp) else None
        key = (mp, st.st_size, st.st_mtime_ns) if st else None            # the path too: another candidates folder is another manifest
        if key != self.man_key:
            raw = read_file(mp) if st else None
            if raw is not None or not st:
                self.man_key = key
                self.man_rows = jrows(raw)
            elif not self.man_key or self.man_key[0] != mp:       # a failed read of another folder's manifest: never keep the old folder's rows
                self.man_key, self.man_rows = None, []
        if not self.zdir:
            self.cands = []
            return
        has = lambda m, *ks: all(m.get(k) is not None for k in ks)             # a row missing a field is skipped, never a KeyError for the whole page
        audits = {(m["design_name"], m["seq"]): m for m in self.man_rows if m.get("event") == "candidate_audit" and has(m, "design_name", "seq")}
        best = [cid(m["design_name"], m["seq"]) for m in self.man_rows if m.get("event") == "promote" and has(m, "design_name", "seq")]
        cands = []
        for m in self.man_rows:
            if m.get("event") is not None or not m.get("ok") or "filename" not in m or not has(m, "seq", "ts"):
                continue
            p = safe_join(self.zdir, m["filename"])
            design = (m.get("meta") or {}).get("workspace") or (re.sub(r"_\d{3}_.*$", "", m["filename"]) if re.search(r"_\d{3}_", m["filename"]) else "unnamed")
            try:
                pst = dstat(p, self._dirs) if p is not None else None
            except OSError:
                pst = None
            if pst is None or not stat.S_ISREG(pst.st_mode) or pst.st_size != m.get("bytes"):
                continue
            a = audits.get((design, m["seq"]), {})
            png = safe_join(self.zdir, a.get("png_filename")) if a.get("png_filename") else None
            c = {"id": cid(design, m["seq"]), "design": design, "seq": m["seq"], "label": m.get("label", ""), "ts": m["ts"], "t": ts_of(m["ts"]),
                 "filename": m["filename"], "sha": a.get("zmx_sha256"), "png": a["png_filename"] if png else None,
                 "verdict": (a.get("audit") or {}).get("verdict", "?"), "nviol": ((a.get("audit") or {}).get("summary") or {}).get("n_violations", 0),
                 "track": (a.get("form") or {}).get("total_track_mm"), "best": False}
            cands.append(c)
        if best:
            for c in cands:
                c["best"] = c["id"] == best[-1]
        self.cands = cands

    def _lens_of(self, c):
        """Parsed lens of a saved candidate, cached by (path, mtime_ns, size); None when not readable now."""
        p = os.path.join(self.zdir, c["filename"])
        try:
            st = dstat(p, self._dirs)
        except OSError:
            return None
        key = (p, st.st_mtime_ns, st.st_size)                         # the path too: the same id in another candidates folder is another file
        hit = self.parsed.get(c["id"])
        if hit and hit[0] == key:
            return hit[1]
        raw = read_file(p, "zmx")
        try:
            lens = lens_model().parse_zmx(raw) if raw is not None else None
        except ValueError:
            lens = None
        if lens is not None:
            self.parsed[c["id"]] = (key, lens)
        return lens

    def _groups(self):
        """Same lens by prescription, never by sha. Sets c['group'] (head id), same_as_prev, png_id, metrics."""
        lm = lens_model() if self.cands else None
        dirs = {os.path.normcase(os.path.normpath(d)) for d in cand_dirs(self.root)} if self.root else set()
        heads = {}                                   # design -> [(head id, lens)]
        prev = {}
        for c in self.cands:
            lens = self._lens_of(c)
            hs = heads.setdefault(c["design"], [])
            g = next((h for h, hl in hs if lens is not None and lm.same_lens(lens, hl)), None)
            if g is None:
                g = c["id"]
                if lens is not None:
                    hs.append((g, lens))
            c["group"] = g
            c["same_as_prev"] = prev.get(c["design"]) == g
            prev[c["design"]] = g
            c["metrics"] = self.metrics.per_cand.get(c["id"], {}) if self._measured_here(c, dirs) else {}
            c["review"] = self._review(c, dirs, time.time())
        for c in self.cands:
            mem = [o for o in self.cands if o["group"] == c["group"] and o["png"]]
            own = [o for o in mem if o is c]
            near = own or sorted(mem, key=lambda o: (abs(o["seq"] - c["seq"]), o["seq"]))[:1]
            c["png_id"] = near[0]["id"] if near else None
            pl = self._pooled([o for o in self.cands if o["group"] == c["group"]], PERF_SNAP)      # a same-lens save also holds the numbers read on its group: only sent when a sibling adds or supersedes
            c.pop("pooled", None)
            if any(x["lens"] != c["id"] for x in pl.values()):
                c["pooled"] = {k: x["lens"] for k, x in pl.items()}      # metric -> the id of the save that read it (its numbers are in that save's own metrics)

    def _measured_here(self, c, dirs):
        """False when the save row named this id's file in ANOTHER candidates folder of the run (same design and seq, other prescription).
        A path outside the run's only folder (a copied or moved single-folder run) cannot be compared and is trusted; with two or more
        folders it identifies nothing, so nothing attaches."""
        sp = self.metrics.cand_path.get(c["id"])
        if not sp:
            return True
        n = os.path.normcase(os.path.normpath(sp))
        return n == os.path.normcase(os.path.normpath(os.path.join(self.zdir, c["filename"]))) or (len(dirs) == 1 and os.path.dirname(n) not in dirs)

    def _review(self, c, dirs, now):
        """{fig: {"dir": "review_<n>", "files": [names]}} for fig in ("fan", "fcd"), or None.
        refs = {("id", c["id"])} when self._measured_here(c, dirs); plus ("file", c["filename"].lower()) when len(dirs) <= 1.
        For each fig: among the metrics.rv files owned by one of refs whose name starts with fig, take the folder of the newest
        row. pngs = that folder's owned names of this fig, sorted; each only when dstat on it (through the folder memo) succeeds, is a
        regular file of size > 0, and is at least GATE["png"] seconds old. An OSError leaves the name out. With no PNG left the fig is
        left out, reply or not. Otherwise the reply "<fig>_reply.md" is added, under the same tests, only when (a) every rv file of
        this fig in this folder is owned by one of refs, and (b) its mtime is not before the newest mtime in pngs: a reply older than
        a figure beside it was written about other bytes."""
        refs = set()
        if self._measured_here(c, dirs):
            refs.add(("id", c["id"]))
        if len(dirs) <= 1:
            refs.add(("file", c["filename"].lower()))
        rv = self.metrics.rv
        out = {}

        def readable(folder, name):
            try:
                st = dstat(os.path.join(self.root, folder, name), self._dirs)
            except OSError:
                return None
            return st.st_mtime if stat.S_ISREG(st.st_mode) and st.st_size > 0 and now - st.st_mtime >= GATE["png"] else None

        for fig in ("fan", "fcd"):
            mine = {k: v for k, v in rv.items() if k[1].startswith(fig) and v[0] in refs}
            if not mine:
                continue
            folder = max(mine, key=lambda k: mine[k][1])[0]
            times = {n: readable(folder, n) for n in sorted(k[1] for k in mine if k[0] == folder)}
            times = {n: t for n, t in times.items() if t is not None}
            if not times:
                continue
            files = list(times)
            reply = fig + "_reply.md"
            rt = readable(folder, reply)
            if rt is not None and rt >= max(times.values()) and all(v[0] in refs for k, v in rv.items() if k[0] == folder and k[1].startswith(fig)):
                files.append(reply)
            out[fig] = {"dir": folder, "files": files}
        return out or None

    def _yield_target(self):
        """bounds.json's yield_target: a number in (0, 1], else None. Read on every state (the bench may write the file mid-run), through read_file
        under the "bounds" age gate; a file too young or locked keeps the last value, a missing file or anything else is no target."""
        p = os.path.join(self.root, "bounds.json")
        try:
            dstat(p, self._dirs)
        except OSError:
            self.ytarget = None
            return None
        raw = read_file(p, "bounds")
        if raw is None:
            return self.ytarget
        try:
            b = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            b = None
        v = b.get("yield_target") if isinstance(b, dict) else None
        self.ytarget = float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v <= 1 else None      # the range first: an int such as 10**400 would overflow isfinite (NaN and inf fail the range)
        return self.ytarget

    def _targets(self):
        """(targets, error) of bounds.json's `targets` block (schema 1), read on every state through read_file under the "bounds" age gate, like
        _yield_target: a file too young or locked keeps the last value; a missing or unreadable file is no targets."""
        p = os.path.join(self.root, "bounds.json")
        try:
            dstat(p, self._dirs)
        except OSError:
            self.tgt = (None, None)
            return self.tgt
        raw = read_file(p, "bounds")
        if raw is None:
            return self.tgt
        try:
            b = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            b = None
        self.tgt = targets_of(b)
        return self.tgt

    def _perf_state(self, dirs):
        """{"perf": ...} for a run whose lead is MTF (targets.mtf present, or get_mtf reads, and no other declared lead), else {}. The series keeps no
        stamp: the newest read carries its `since`, and every lens ref is resolved to a candidate id here (or None: never saved)."""
        m = self.metrics
        tg, err = self._targets()
        lead = tg.get("lead") if tg else None
        mt = tg["mtf"] if tg and tg["mtf"] else []
        if (lead not in (None, "mtf")) or not (mt or m.mtf):
            return {}
        if mt:
            keys = [e["key"] for e in mt]
        else:
            cnt = collections.Counter(k for e in m.mtf for k in e["v"])
            keys = [k for k, _ in sorted(cnt.items(), key=lambda kv: (-kv[1], float(kv[0])))][:2]
        pub = lambda e: {k: e[k] for k in ("t", "seq", "ts", "seg", "grid", "low", "v", "fields")}
        series = [dict(pub(e), lens=self._lens_id(e["lens"], dirs)) for e in m.mtf]
        last = dict(series[-1], since=m.edits - m.mtf[-1]["stamp"]) if m.mtf and m.mtf[-1]["ld"] == m.loads else None      # a read from before the last load_design is no read of the lens now loaded
        if last is None and m.loaded is not None:
            last = self._loaded_mtf(dirs)
        prior = self._prior_reads(series, last, dirs)
        return {"perf": {**({"prior": prior} if prior else {}), "lead": "mtf", "lead_source": "bounds" if mt else "reads", "freqs": keys, "targets": tg, "targets_err": err,
                         "series": {"mtf": series}, "latest": last, "loaded": m.loads > 0}}

    def _prior_reads(self, series, last, dirs):
        """Round 4: after a load_design, the newest read of each metric from before it, for the default view only: {"load": seq of the last load, "mtf": a series
        entry or None, "now": {metric: read}}. A metric the current lens (or an identical saved one) has its own read of is not listed: the page reads own and
        pooled first. None when nothing was loaded or nothing earlier exists. Each read carries `since` (the edits since it was read) and `lens` (a saved id or None)."""
        m = self.metrics
        mt = dict(series[-1], since=m.edits - m.mtf[-1]["stamp"]) if last is None and series else None
        now = {k: dict({"v": v["v"], "seq": v["seq"], "ts": v["ts"], "since": m.edits - v["stamp"]}, lens=self._lens_id(v.get("lens"), dirs))
               for k, v in m.prior.items() if k in PERF_SNAP and k != "mtf" and k not in m.snap}
        return {"load": m.loaded["seq"], "mtf": mt, "now": now} if mt or now else None      # m.prior fills only at a load_design, and a read after the last load is "last", so no load means nothing here

    def _same_cands(self, lens):
        """Every saved candidate whose lens is identical to `lens` (lens_model.same_lens, the test _groups uses for "same lens as #NNN"), then the
        members of their groups."""
        lm = lens_model()
        hit = {c["group"] for c in self.cands if (hl := self._lens_of(c)) is not None and lm.same_lens(lens, hl)}
        return [c for c in self.cands if c["group"] in hit]

    def _file_lens(self, path):
        """The parsed lens of a logged load_design file, only when it lies under the run folder; read like a candidate (dstat, read_file under the
        age gate, parse_zmx), cached by (path, mtime_ns, size). None when outside the run, not readable now, or not a lens. A None is never cached."""
        if not path or not self.root:
            return None
        p = os.path.normpath(path)
        root = os.path.normcase(os.path.normpath(self.root))
        if not p.lower().endswith(".zmx") or not os.path.isabs(p) or not os.path.normcase(p).startswith(root.rstrip(os.sep) + os.sep):
            return None
        try:
            st = dstat(p, self._dirs)
        except OSError:
            return None
        key = (p, st.st_mtime_ns, st.st_size)
        if self._file_hit and self._file_hit[0] == key:
            return self._file_hit[1]
        raw = read_file(p, "trail")
        try:
            lens = lens_model().parse_zmx(raw) if raw is not None else None
        except ValueError:
            lens = None
        if lens is not None:
            self._file_hit = (key, lens)
        return lens

    def _current_pool(self, dirs):
        """(members, edits) of the lens in hand since the last load_design: the last save after the load, else the loaded lens (named through its saved
        id, else by the content of its file under the run), resolved to the saved candidates that hold the same lens. edits = the edit count at that
        event. None when nothing identical is saved."""
        m = self.metrics
        if m.loaded is None:
            return None
        cs = m.cur_save
        ref, edits, file = (cs["ref"], cs["edits"], None) if cs else (m.loaded["ref"], m.loaded["edits"], m.loaded.get("file"))
        c = next((c for c in self.cands if c["id"] == self._lens_id(ref, dirs)), None) if ref else None
        mem = [o for o in self.cands if o["group"] == c["group"]] if c else []
        if not mem and file:
            lens = self._file_lens(file)
            mem = self._same_cands(lens) if lens is not None else []
        return (mem, edits) if mem else None

    @staticmethod
    def _pooled(mem, keys):
        """{key: {"v","seq","ts","since": 0, "lens": id}}: the newest read (highest log seq) of each metric across the members, each tagged with the
        candidate it was read on."""
        out = {}
        for o in mem:
            for k in keys:
                x = o["metrics"].get(k)
                if isinstance(x, dict) and "v" in x and (k not in out or x["seq"] > out[k]["seq"]):
                    out[k] = dict(x, lens=o["id"])
        return out

    def _loaded_mtf(self, dirs):
        """The MTF read measured on the lens now in hand (any identical saved candidate), in the shape of a series entry, or None: never a read from before the load."""
        pool, m = self._current_pool(dirs), self.metrics
        x = self._pooled(pool[0], ("mtf",)).get("mtf") if pool else None
        if not x or not isinstance(x.get("v"), dict):
            return None
        v = x["v"]
        return {"t": ts_of(x["ts"]), "seq": x["seq"], "ts": x["ts"], "seg": 0, "grid": v.get("grid"), "low": v.get("low"), "v": v["f"], "fields": v.get("fields"),
                "lens": x["lens"], "since": m.edits - pool[1]}

    def _fill_loaded(self, now_blk, dirs):
        """After a load_design the engine numbers are empty until a read: fill each missing one from the newest read on any saved candidate identical to the
        lens in hand, each with its own source id, counted as stale by the edits since. Nothing comes from a read before the load."""
        pool, m = self._current_pool(dirs), self.metrics
        got = self._pooled(pool[0], PERF_SNAP) if pool else {}
        for k in PERF_SNAP:
            if now_blk.get(k) is None and k in got:
                now_blk[k] = dict(got[k], since=m.edits - pool[1])

    def _lens_id(self, ref, dirs):
        """The candidate id a yield read's anchor ref names, or None: an id ref when that save was measured in this run's folder (_measured_here),
        a file ref only with one candidates folder (the same rules as _review)."""
        if not ref:
            return None
        for c in self.cands:
            if ref[0] == "id" and c["id"] == ref[1] and self._measured_here(c, dirs):
                return c["id"]
            if ref[0] == "file" and len(dirs) <= 1 and c["filename"].lower() == ref[1]:
                return c["id"]
        return None

    def _yield_state(self):
        m = self.metrics
        if not m.n_yield:
            return {}
        dirs = {os.path.normcase(os.path.normpath(d)) for d in cand_dirs(self.root)}
        reads = [dict(e, lens=self._lens_id(e.get("lens"), dirs)) if "lens" in e else e for e in m.yields]
        return {"yield": {"n": m.n_yield, "target": self._yield_target(), "reads": reads}}

    def _live(self):
        pool = []
        valid = {c["filename"] for c in self.cands}
        if self.zdir:
            pool += [(p, "zmx") for p in glob.glob(os.path.join(self.zdir, "*.zmx")) if os.path.basename(p) in valid]
            for tr in {os.path.join(os.path.dirname(self.zdir), "trail"), os.path.join(self.root, "candidates", "trail")}:
                for dp, _, fs in os.walk(tr):
                    pool += [(os.path.join(dp, f), "trail") for f in fs if f.lower().endswith(".zmx") and not f.startswith("BEST_")]
        stats = []
        for p, k in pool:
            try:
                stats.append((dstat(p, self._dirs), p, k))
            except OSError:
                pass
        if not stats:
            return
        st, p, kind = max(stats, key=lambda x: x[0].st_mtime)
        mt = st.st_mtime
        key = (p, st.st_mtime_ns, st.st_size)
        if self.live and self.live["key"] == key:
            return
        raw = read_file(p, kind)
        try:
            lens = lens_model().parse_zmx(raw) if raw is not None else None
        except ValueError:
            lens = None
        if lens is not None:
            rel = os.path.relpath(p, os.path.join(self.root, "candidates") if os.path.isdir(os.path.join(self.root, "candidates")) else self.root)
            cand = next((c for c in self.cands if os.path.join(self.zdir, c["filename"]) == p), None) if kind == "zmx" else None
            self.live = {"key": key, "path": p, "mtime": mt, "rel": rel.replace("\\", "/"), "is_trail": kind == "trail", "lens": lens,
                         "cand": cand["id"] if cand else None}

    # -- derived views
    def ranked(self):
        rows = []
        for h in [c for c in self.cands if c["group"] == c["id"]]:
            mem = [c for c in self.cands if c["group"] == h["id"]]
            sm = next((c for c in mem if c["metrics"].get("strehl")), None)
            mm = next((c for c in mem if c["metrics"].get("merit")), None)
            rows.append({"id": h["id"], "seq": h["seq"], "design": h["design"], "extra": len(mem) - 1, "label": h["label"], "track": h["track"],
                         "measured": sm is not None, "measured_on": sm["seq"] if sm else None,
                         "strehl": [min(sm["metrics"]["strehl"]["v"]), sm["metrics"]["strehl"]["seq"]] if sm else None,
                         "merit": [mm["metrics"]["merit"]["v"], mm["metrics"]["merit"]["seq"]] if mm else None,
                         "best": any(c["best"] for c in mem), "latest": self.cands[-1]["group"] == h["id"]})
        meas = sorted([r for r in rows if r["measured"]], key=lambda r: (-r["strehl"][0], r["merit"][0] if r["merit"] else 1e9))
        return meas + [r for r in rows if not r["measured"]]

    def notes(self):
        has = lambda m, *ks: all(m.get(k) is not None for k in ks)             # a row missing a key is skipped, never a KeyError for the whole state
        finds, judg = [], []                                                    # (row, ...) built once per row: a row that raises on a malformed value is skipped, like a key-less one
        for m in self.man_rows:
            try:
                if m.get("event") == "finding" and has(m, "design_name", "seq", "finding_id"):
                    hash((m["design_name"], m["finding_id"])), cid(m["design_name"], m["seq"])
                    finds.append((m, {"direction": m.get("direction"), "key": m.get("key"), "note": m.get("note", "")}))
                elif m.get("event") == "judgment" and has(m, "design_name", "seq"):
                    ids = m.get("finding_ids") or []
                    if not isinstance(ids, list):
                        raise TypeError("finding_ids is not a list")
                    hash(tuple(ids)), cid(m["design_name"], m["seq"])
                    judg.append((m, ids, m.get("reason", "")[:240], m.get("disposition") or "answered"))
            except Exception:
                continue
        named = {(j["design_name"], f) for j, ids, _, _ in judg for f in ids}
        out = {}
        for f, base in finds:
            ans = [{"kind": kind, "seq": j["seq"], "reason": reason}
                   for j, ids, reason, kind in judg if j["design_name"] == f["design_name"] and f["finding_id"] in ids]
            out.setdefault(cid(f["design_name"], f["seq"]), []).append(dict(base, answers=ans))
        for j, ids, reason, kind in judg:
            if not ids:
                out.setdefault(cid(j["design_name"], j["seq"]), []).append({"free": True, "seq": j["seq"], "reason": reason})
            for f, base in (fb for fb in finds if fb[0]["design_name"] == j["design_name"] and fb[0]["finding_id"] in ids and fb[0]["seq"] != j["seq"]):
                out.setdefault(cid(j["design_name"], j["seq"]), []).append({"answered": {"seq": f["seq"], "direction": base["direction"], "key": base["key"]},
                                                                            "kind": kind, "reason": reason})
        return out, sum(1 for f, _ in finds if (f["design_name"], f["finding_id"]) not in named)

    def state(self):
        with self.lock:
            self.refresh()
            return clean(self._state())

    def _past(self, now):
        """Browse mode only: run.past (nothing newer than past_s in the log or manifest; true with neither file) and run.key."""
        if self.past_s is None:
            return {}
        ts = [t for t in (mtime(os.path.join(self.root, LOG)), mtime(os.path.join(self.zdir, "manifest.jsonl")) if self.zdir else None) if t is not None]
        return {"past": not ts or now - max(ts) > self.past_s, "key": self.key}

    def _state(self):
        m, now = self.metrics, time.time()
        if self.root is None:
            return {"run": None, "waiting": self.start, "server_now": now}
        notes, unanswered = self.notes()
        ranked = self.ranked()
        saved = [[next(c for c in self.cands if c["seq"] == r["measured_on"] and c["group"] == r["id"])["t"], r["strehl"][0], r["id"]]
                 for r in ranked if r["measured"]]
        saved.sort()
        distinct = [c for c in self.cands if not c["same_as_prev"]]
        sub_dir = (self.tr.tail.path[:-6] + "/subagents") if self.tr and not self.tr.tail.path.endswith("events.jsonl") else None
        sub_mt = max([mtime(p) or 0 for p in glob.glob(os.path.join(sub_dir, "agent-*.jsonl"))] or [0]) if sub_dir else 0
        tmt = mtime(self.tr.tail.path) if self.tr else None
        open_main = next(({"name": self.tr.uses[i]["name"].replace("mcp__optivibe__", ""), "t": self.tr.uses[i]["t"]} for i in reversed(self.tr.open_ids)
                          if self.tr.uses[i]["name"] not in SUBAGENT_TOOLS + ("SendMessage",)), None) if self.tr else None
        names = sorted({c["design"] for c in self.cands})
        rev = {c["id"]: c["review"] for c in self.cands if c.get("review")}
        now_blk = dict(m.now(), last_save_ts=distinct[-1]["t"] if distinct else None, unanswered=unanswered, open_main=open_main,
                       last_call=m.calls[-1] if m.calls else None, base_id=next((c["id"] for c in self.cands if c["filename"] == m.base), None))
        for k in ("strehl", "merit", "efl", "wfno"):
            now_blk.setdefault(k, None)
        pdirs = {os.path.normcase(os.path.normpath(d)) for d in cand_dirs(self.root)}
        for k in PERF_SNAP:
            if isinstance(now_blk.get(k), dict) and "lens" in now_blk[k]:
                now_blk[k]["lens"] = self._lens_id(now_blk[k]["lens"], pdirs)
        perf = self._perf_state(pdirs)
        if perf and m.loaded is not None:
            self._fill_loaded(now_blk, pdirs)
        return {"server_now": now,
                "run": {"name": os.path.basename(self.root), "root": self.root, "started": m.first_ts, "last_call_ts": m.last_ts, "transcript_mtime": tmt,
                        "sub_mtime": sub_mt or None, "finished": self.result is not None or os.path.exists(os.path.join(self.root, "result.json")),
                        "wall_s": (self.result or {}).get("wall_s"), "idle_s": self.idle, "design": names[-1] if names else None, "n_designs": len(names),
                        "candidates_dir": self.zdir, "n_cand_dirs": len(cand_dirs(self.root)), "n_calls": m.n_rows, "brief": self._brief_meta(), **self._past(now)},
                "now": now_blk, "candidates": [{k: c[k] for k in PAGE_CAND if k in c} for c in self.cands], "ranked": ranked, "notes": notes,
                "live": {k: self.live[k] for k in ("rel", "mtime", "is_trail", "cand")} if self.live else None,
                "calls": m.calls[::-1], "messages": self.tr.msgs[::-1] if self.tr else [], "transcript": self.tr.tail.path if self.tr else None,
                "agents": self.agents if sub_dir else None,
                "trend": dict(m.trend, saved=saved),
                **({"reviews": rev} if rev else {}),
                **({"thermal": {"n": m.n_thermal, "calls": m.thermal[::-1]}} if m.n_thermal else {}),
                **self._yield_state(), **perf}

    def _brief_meta(self):
        """{"name", "size", "rev"} of the run's brief (the first of BRIEF_NAMES present in the run folder, nothing else is ever opened), or None.
        rev = "<st_mtime_ns>-<st_size>" from dstat, as _png_rev does."""
        if self.root is None:
            return None
        for name in BRIEF_NAMES:
            try:
                st = dstat(os.path.join(self.root, name), self._dirs)
            except OSError:
                continue
            return {"name": name, "size": st.st_size, "rev": "%d-%d" % (st.st_mtime_ns, st.st_size)}
        return None

    def brief(self):
        """(status, bytes|None, name|None): the run's brief, at most BRIEF_CAP bytes (a longer file gets a note). 404 none, 503 not readable now.
        No age gate: the file is written once, before the run starts."""
        with self.lock:
            self.refresh()
            meta = self._brief_meta()
            if meta is None:
                return 404, None, None
            data = read_file(os.path.join(self.root, meta["name"]), "brief", 0, BRIEF_CAP)
            if data is None:
                return 503, None, None
            if meta["size"] > BRIEF_CAP:
                data += ("\n\n[truncated: showing the first 512 KiB of %d bytes]" % meta["size"]).encode("utf-8")
            return 200, data, meta["name"]

    def _png_rev(self, ident):
        """Revision token of the PNG of candidate `ident`: "<st_mtime_ns>-<st_size>" from dstat (never a path stat of a file the harness replaces), or None
        when there is no PNG or it cannot be stat'ed now. A re-rendered PNG changes it, so the page asks for a new URL."""
        c = next((c for c in self.cands if c["id"] == ident), None)
        p = safe_join(self.zdir, c["png"]) if c and c["png"] else None
        try:
            st = dstat(p, self._dirs) if p else None
        except OSError:
            return None
        return "%d-%d" % (st.st_mtime_ns, st.st_size) if st else None

    def lens(self, which):
        """Payload for /api/lens, or None when the id is not live and not a current candidate (caller sends 400)."""
        with self.lock:
            self.refresh()
            if which == "live":
                if not self.live:
                    return {"empty": True}
                c = next((c for c in self.cands if c["id"] == self.live["cand"]), None)
            else:
                c = next((c for c in self.cands if c["id"] == which), None)
                if c is None:
                    return None
            if c is not None:
                lens = self._lens_of(c)
                earlier = [o for o in self.cands[:self.cands.index(c)] if o["design"] == c["design"]]
                base = next((o for o in reversed(earlier) if o["group"] != c["group"]), None)
                summary = ("same lens as #%03d" % next(o for o in earlier if o["id"] == c["group"])["seq"]) if c["same_as_prev"] else (None if base else "first saved candidate")
                extra = {"cand": c["id"], "png_id": c["png_id"], "file": c["filename"], "mtime": None, "is_trail": False}
                ident = (c["id"],) + self.parsed[c["id"]][0] if lens is not None else None
            else:
                lens, base = self.live["lens"], (self.cands[-1] if self.cands else None)
                summary = None if base else "first saved candidate"
                extra = {"cand": None, "is_trail": True, "file": self.live["rel"], "mtime": self.live["mtime"],
                         "png_id": next((o["png_id"] for o in reversed(self.cands) if o["png_id"]), None)}
                ident = self.live["key"]
            bl = self._lens_of(base) if base is not None and not (c and c["same_as_prev"]) else None
            if lens is None or (base is not None and bl is None and not (c and c["same_as_prev"])):
                return {"empty": True}
            key = (ident, base["id"] if base else None, (self.parsed.get(base["id"]) or (None,))[0] if base else None)
            if key not in self.payloads:
                try:
                    self.payloads[key] = lens_model().lens_payload(lens, bl)
                except (ZeroDivisionError, ValueError, OverflowError, IndexError):   # an exact-edge or malformed lens must not fail the /api/lens request
                    return {"empty": True}
            if which == "live" and c is not None:
                extra.update(file=self.live["rel"], mtime=self.live["mtime"])
            extra["png_rev"] = self._png_rev(extra["png_id"])                 # beside the cached payload, never in it: the file can change under the same lens
            return clean(dict(self.payloads[key], id=which if which == "live" else c["id"], diff_base=base["id"] if base else None,
                              diff_summary=summary, **extra))

    def png(self, ident, f=None):
        """(status, bytes|None): 404 unknown id or no PNG (by lookup), 503 not now. With f: one file of the candidate's aberration review,
        by equality with a name in the server's own list; the folder comes from the server's map, the logged path is never opened."""
        with self.lock:
            self.refresh()
            c = next((c for c in self.cands if c["id"] == ident), None)
            if f is not None:
                one = ((c or {}).get("review") or {}).get(f[:3])
                if not one or f not in one["files"]:
                    return 404, None
                data = read_file(os.path.join(self.root, one["dir"], f), "png")
                return (200, data) if data is not None else (503, None)
            if c is None or not c["png"]:
                return 404, None
            data = read_file(os.path.join(self.zdir, c["png"]), "png")
            return (200, data) if data is not None else (503, None)


# ---------------------------------------------------------------- browse mode: the run list
PAGE_CAND = ("id", "design", "seq", "label", "t", "verdict", "nviol", "best", "same_as_prev", "metrics", "group", "pooled")      # the candidate fields run_viewer.html reads, plus group; Viewer.cands keeps the rest
LOG, TS = "optivibe_interactions.jsonl", re.compile(rb'"ts"\s*:\s*"([^"]+)"')


def jrows(raw):
    out = []
    for l in (raw or b"").split(b"\n"):
        try:
            r = json.loads(l.decode("utf-8", "replace"))
        except ValueError:
            continue
        if isinstance(r, dict):                                     # a line that is JSON but not an object is dropped
            out.append(r)
    return out


def scan_runs(root, maxdepth=4):
    """[(run_dir, log DirEntry|None, result.json DirEntry|None)]. A run holds the log or candidates/zmx directly; the scan does not enter a run,
    skips dot folders and links, and stops maxdepth folders below the root."""
    out = []

    def walk(d, depth):
        try:
            with os.scandir(d) as it:
                ents = sorted(it, key=lambda e: e.name)
        except OSError:
            return
        by = {e.name: e for e in ents}
        if LOG in by or os.path.isdir(os.path.join(d, "candidates", "zmx")):
            return out.append((d, by.get(LOG), by.get("result.json")))
        for e in ents:
            if depth < maxdepth and not e.name.startswith(".") and e.is_dir(follow_symlinks=False) and not getattr(e.stat(follow_symlinks=False), "st_file_attributes", 0) & 1024:
                walk(e.path, depth + 1)
    walk(root, 0)
    return out


def log_born(run_dir):
    """Creation time (st_ctime_ns on Windows, the inode elsewhere) of the run's log, or None when there is no log: tells the run in a folder from another one moved
    into the same name. Through dstat, never a path-based stat."""
    try:
        st = dstat(os.path.join(run_dir, LOG))
        return st.st_ctime_ns if os.name == "nt" else (st.st_dev, st.st_ino)       # elsewhere ctime moves with every append: the inode names the file
    except OSError:
        return None


def run_facts(run_dir, log_st, result_st, man):
    """(facts, complete) from the files only, no clock. complete is False when an existing source could not be read (it is then not cached)."""
    f, raws = {"t0": None, "last_ts": None, "saves": 0, "best": False, "result": None}, []
    if log_st:
        lp = os.path.join(run_dir, LOG)
        raws += [read_file(lp, "log", 0, 256), read_file(lp, "log", max(0, log_st.st_size - 65536))]
        h, t = TS.search(raws[0] or b""), TS.findall(raws[1] or b"")
        f["t0"], f["last_ts"] = ts_of(h.group(1).decode()) if h else None, ts_of(t[-1].decode()) if t else None
    if result_st:
        raws.append(read_file(os.path.join(run_dir, "result.json")))
        try:
            r = json.loads((raws[-1] or b"").decode("utf-8", "replace"))
        except ValueError:
            r = None
        f["result"] = {k: r[k] for k in ("wall_s", "main_model", "arm", "timed_out", "stall_killed", "rc") if k in r} if isinstance(r, dict) else None
    if man:
        raws.append(read_file(man))
        rows = jrows(raws[-1])
        saves = [m for m in rows if m.get("event") is None and m.get("ok") and "filename" in m]
        f["saves"], f["best"] = len(saves), any(m.get("event") == "promote" for m in rows)
        if not log_st and saves:
            f["t0"] = ts_of(saves[0].get("ts"))
    return f, None not in raws


def run_row(key, facts, last, now):
    """One /api/runs row. State and the wall estimate come from the clock, never from a stored row."""
    r = facts["result"]
    state = ("active" if last is not None and now - last < PAST_S else "ended") if r is None else \
            "timeout" if r.get("timed_out") else "killed" if r.get("stall_killed") else "failed" if r.get("rc") not in (None, 0) else "done"
    est = r is None and state == "ended" and None not in (facts["t0"], facts["last_ts"])
    model = (r or {}).get("main_model")
    return dict(key=key, group=facts["group"], name=facts["name"], t0=facts["t0"], last=last, saves=facts["saves"], best=facts["best"], wall_est=bool(est),
                wall_s=(facts["last_ts"] - facts["t0"]) if est else (r or {}).get("wall_s"), arm=(r or {}).get("arm"), state=state,
                model=model[7:] if isinstance(model, str) and model.startswith("claude-") else model)


class Browser:
    """The run list and one Viewer per opened run (the newest 3 kept). Every rows() call scans again; a run is read again only when its stats change.
    roots_file: the file the roots are saved to (None: this session only)."""

    def __init__(self, roots, idle=180.0, roots_file=None):
        self.roots, self.idle, self.roots_file = [os.path.abspath(r) for r in roots], idle, roots_file
        self.keys, self.facts, self.viewers = {}, {}, collections.OrderedDict()
        self.logs = {}                                                       # run key -> log_born() when its cached Viewer was made
        self.lock = threading.Lock()

    def rows(self, now=None):
        with self.lock:
            return self._rows(time.time() if now is None else now)

    def _rows(self, now):
        keys, facts, out, missing = {}, {}, [], []
        for root in self.roots:
            if not os.path.isdir(root):
                missing.append(root)
                continue
            for d, lg, rs in scan_runs(root):
                key = os.path.normcase(d).replace("\\", "/")
                if key in keys:                                              # a run reached from two roots is listed once, under the first
                    continue
                rel = os.path.relpath(d, root).replace("\\", "/")
                parts, z = rel.split("/"), pick_zdir(d)
                mp = z and os.path.join(z, "manifest.jsonl")
                mp = mp if mp and os.path.exists(mp) else None
                keys[key], ls, rss, ms = d, (lg.stat() if lg else None), (rs.stat() if rs else None), (os.stat(mp) if mp else None)
                rev = (ls and ls.st_size, ls and ls.st_mtime_ns, rss and rss.st_mtime_ns, mp, ms and ms.st_size, ms and ms.st_mtime_ns)
                if self.facts.get(key, (0,))[0] == rev:
                    facts[key] = self.facts[key]
                else:
                    f, ok = run_facts(d, ls, rss, mp)
                    facts[key] = (rev, f) if ok else (None, f)           # stored only when every source that exists was read
                base = os.path.basename(os.path.normpath(root)) or root     # group and name follow the current root: never cached
                gn = (base, parts[-1] if rel != "." else base) if len(parts) == 1 else (parts[0], "/".join(parts[1:]))
                out.append(run_row(key, dict(facts[key][1], group=gn[0], name=gn[1]), max([x.st_mtime for x in (ls, ms) if x], default=None), now))
        self.keys, self.facts = keys, {k: v for k, v in facts.items() if v[0] is not None}
        return {"server_now": now, "roots": self.roots, "missing": missing, "runs": out, "saved": self.roots_file is not None}

    def change(self, req):
        """The roots request: (status, answer). Validate, write the file, set the roots and scan, all in one hold of the lock."""
        with self.lock:
            roots, norm = list(self.roots), lambda p: os.path.normcase(os.path.abspath(p))
            if "add" in req:
                p = req["add"]
                if not (os.path.isabs(p) and os.path.isdir(p)):
                    return 400, {"error": "not a folder: %s" % p}
                if norm(p) not in map(norm, roots):
                    roots.append(os.path.abspath(p))
            else:
                roots = [r for r in roots if norm(r) != norm(req["remove"])]
            if roots != self.roots:
                if self.roots_file is not None:
                    try:
                        os.makedirs(os.path.dirname(self.roots_file), exist_ok=True)
                        with open(self.roots_file, "w", encoding="utf-8", newline="\n") as f:
                            f.write("".join(r + "\n" for r in roots))
                    except OSError as e:
                        return 500, {"error": "cannot save roots: %s" % e}
                self.roots = roots
            return 200, self._rows(time.time())

    def viewer(self, key):
        """The Viewer of a listed run, or None (unknown key, or its folder is gone). A key is only looked up, never made into a path."""
        with self.lock:
            if not self.keys:
                self._rows(time.time())
            key = os.path.normcase(key).replace("\\", "/")                    # fold like the scan
            d = self.keys.get(key)
            if d is not None and not os.path.isdir(d):
                self.keys.pop(key), self.facts.pop(key, None), self.viewers.pop(key, None), self.logs.pop(key, None)
                d = None
            if d is None:
                return None
            v, born = self.viewers.pop(key, None), self.logs.get(key)
            if v is not None and born != log_born(d):                       # another run now sits in this folder: never answer for the old one
                v = None
            if v is None:
                v = Viewer(d, self.idle, None, PAST_S)
                self.logs[key] = log_born(d)
            v.key, self.viewers[key] = key, v
            while len(self.viewers) > 3:
                self.logs.pop(self.viewers.popitem(last=False)[0], None)
            return v


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "run_viewer"

    def log_message(self, fmt, *a):
        pass

    def _send(self, code, body=b"", ctype="application/json", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        for k, x in (extra or {}).items():
            self.send_header(k, x)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, allow_nan=False).encode("utf-8"))

    def _state_json(self, obj):
        """/api/state with an ETag: a hash of the state WITHOUT server_now (the one field that changes on every poll). If-None-Match equal -> 304, no body."""
        etag = '"%s"' % hashlib.sha256(json.dumps({k: x for k, x in obj.items() if k != "server_now"}, allow_nan=False).encode("utf-8")).hexdigest()[:20]
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-store")
            return self.end_headers()
        body = json.dumps(obj, allow_nan=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("ETag", etag)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _drain(self):
        """Read and drop a request body of 1..65536 bytes (the accepted path's cap) so that a refused answer does not close on unread bytes, which resets the
        connection on Windows before the client reads the answer. Never parsed, never used; a larger body or a missing or bad length is not read."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if 0 < n <= 65536:
                self.rfile.read(n)
        except (ValueError, OSError):
            pass

    def _host_ok(self):
        """Host must be 127.0.0.1:<port> or localhost:<port>: a foreign page that resolves its name to this machine is refused; the body is read and dropped, never used."""
        ok = (self.headers.get("Host") or "").lower() in ("127.0.0.1:%d" % self.server.server_address[1], "localhost:%d" % self.server.server_address[1])
        if not ok:
            if self.command == "POST":
                self._drain()      # a GET is refused as before
            self._json(403, {"error": "bad host"})
        return ok

    def _is_view(self, path):
        """A view (for --quit-unviewed): the page itself, or a fetch from this page; a request from another site never counts."""
        site = self.headers.get("Sec-Fetch-Site")
        if site is not None:
            return site in ("same-origin", "none")
        ref = self.headers.get("Referer")
        if ref:
            return (urlparse(ref).hostname or "") in ("127.0.0.1", "localhost")
        return path == "/"

    def do_POST(self):
        if not self._host_ok():
            return
        br = self.server.browser
        if urlparse(self.path).path != "/api/roots" or br is None:
            self._drain()
            return self._json(404, {"error": "not found"})
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            self._drain()
            return self._json(415, {"error": "content type must be application/json"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            req = json.loads(self.rfile.read(n) if 0 < n <= 65536 else b"")
        except (ValueError, RecursionError):
            req = None
        if not isinstance(req, dict) or sorted(req) not in (["add"], ["remove"]) or not all(isinstance(v, str) for v in req.values()):
            return self._json(400, {"error": "bad request"})
        code, ans = br.change(req)
        self._json(code, clean(ans))

    def do_GET(self):
        if not self._host_ok():
            return
        u = urlparse(self.path)
        if self._is_view(u.path):
            self.server.last_request = time.time()                  # --quit-unviewed: only a VIEW counts as "someone is looking": a view is what _is_view
            # says; http.client and urllib send no Sec-Fetch-Site and no Referer, so a plain HTTP probe of anything but / is no view
        q = parse_qs(u.query)
        br, v = self.server.browser, self.server.viewer
        if br is not None and u.path in ("/api/state", "/api/lens", "/png", "/api/brief") and not (u.path == "/api/state" and "run" not in q):
            v = br.viewer((q.get("run") or [""])[0])
            if v is None:
                return self._json(404, {"error": "unknown run"})
        if u.path == "/api/runs" and br is not None:
            return self._json(200, clean(br.rows()))
        if u.path == "/":
            try:
                with open(os.path.join(HERE, "run_viewer.html"), "rb") as f:
                    page = f.read()
            except OSError:
                return self._send(500, b"run_viewer.html cannot be read", "text/plain; charset=utf-8")
            return self._send(200, page, "text/html; charset=utf-8")
        if u.path == "/api/state":
            return self._state_json(v.state() if v else {"run": None, "browse": True, "server_now": time.time()})
        if u.path == "/api/lens":
            r = v.lens((q.get("id") or [""])[0])
            return self._json(400, {"error": "unknown id"}) if r is None else self._json(200, r)
        if u.path == "/api/brief":
            if v is None:
                return self._json(404, {"error": "no brief"})
            code, data, name = v.brief()
            if data is None:
                return self._json(code, {"error": "no brief"})
            return self._send(code, data, "text/plain; charset=utf-8", {"X-Brief-Name": name})
        if u.path == "/png":
            f = (q.get("f") or [None])[0]
            code, data = v.png((q.get("id") or [""])[0], f)
            ctype = "text/plain; charset=utf-8" if f and f.endswith(".md") else "image/png"
            return self._send(code, data, ctype) if data else self._json(code, {"error": "no png"})
        self._json(404, {"error": "not found"})


def make_server(start, port=8765, idle=180.0, transcript=None, browse=None, roots_file=None):
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.browser = Browser(browse, idle, roots_file) if browse is not None else None
    srv.viewer = None if browse is not None else Viewer(start, idle, transcript)
    return srv


def default_roots():
    """The roots a first --browse lists when no roots file exists: OPTIVIBE_WORKSPACE_ROOT, else the current directory (read at start-up)."""
    return [os.environ.get("OPTIVIBE_WORKSPACE_ROOT") or os.getcwd()]


def start_roots(args):
    """(roots, roots_file) for --browse: roots given -> this session only; else the saved file; else default_roots(), saved from the first change."""
    if args:
        return args, None
    try:
        with open(ROOTS_FILE, encoding="utf-8-sig") as f:
            return [l.strip() for l in f.read().splitlines() if l.strip()], ROOTS_FILE
    except FileNotFoundError:
        return default_roots(), ROOTS_FILE
    except (OSError, ValueError) as e:
        sys.exit("cannot read %s (%s)" % (ROOTS_FILE, e))


def main(argv=None):
    sys.dont_write_bytecode = True                                  # the running server writes no bytecode
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", nargs="?")
    ap.add_argument("--port", type=int, default=None, help="default 8765, or 8780 with --browse")
    ap.add_argument("--browse", nargs="*", metavar="ROOT", help="past-run inspection: list the runs under each ROOT, or under the saved roots when none is given (no folder, --transcript or --quit-unviewed)")
    ap.add_argument("--idle", type=float, default=180.0)
    ap.add_argument("--transcript")
    ap.add_argument("--quit-unviewed", type=float, default=None, metavar="MIN",
                    help="exit cleanly when no page view has arrived for MIN minutes: a view is GET /, or a request whose Sec-Fetch-Site is same-origin or none, or, without that header, whose Referer is on 127.0.0.1 or localhost (default: never)")
    a = ap.parse_args(argv)
    if a.browse is not None and (a.folder or a.transcript or a.quit_unviewed is not None):
        ap.error("--browse takes the roots only: no folder, --transcript or --quit-unviewed")
    a.port = a.port if a.port is not None else (8780 if a.browse is not None else 8765)
    start = a.folder or os.environ.get("OPTIVIBE_WORKSPACE_ROOT") or os.getcwd()
    roots, roots_file = start_roots(a.browse) if a.browse is not None else (None, None)
    try:
        srv = make_server(start, a.port, a.idle, a.transcript, roots, roots_file)
    except OSError as e:
        sys.exit("cannot bind 127.0.0.1:%d (%s); pick another with --port" % (a.port, e))
    if srv.browser:
        print("run viewer (browse): http://127.0.0.1:%d/  roots: %s" % (srv.server_address[1], "; ".join(srv.browser.roots)), flush=True)
    else:
        srv.viewer.refresh()
        print("run viewer: http://127.0.0.1:%d/  run folder: %s" % (srv.server_address[1], srv.viewer.root or "(waiting under %s)" % start), flush=True)
    srv.last_request = time.time()
    if a.quit_unviewed is not None:
        limit = a.quit_unviewed * 60.0

        def watch():
            while time.time() - srv.last_request < limit:
                time.sleep(min(1.0, limit / 4))
            srv.shutdown()                                          # from this thread, never the serve_forever one
        threading.Thread(target=watch, daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
