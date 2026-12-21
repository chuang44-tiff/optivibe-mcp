"""tools/_tolerance_contrast.py -- ``tolerance(criterion="contrast", contrast={...})`` (step 3).

PRIVATE: no ``TOOL_SPEC``; ``tolerance_run.tolerance`` hands a contrast request to :func:`run`, which builds the
camera contrast merit on the loaded lens, calls the SAME handler with ``criterion="merit"`` (so the budget, the
compensator, the trials, the cap and the seed run as the merit route runs them; the one difference is a larger Monte Carlo default cap), post-processes the
result, and puts the user's merit and field table back.

The merit is the worst RATIO (the judge's rule): every MTF at its frequency as ``(1 - MTF) / (1 - floor)`` for the
tangential and sagittal reads of every field, distortion as ``|d| / limit``, all at weight 0, and one ``MAXX`` over
the ratio rows at weight 1. DLS minimises the worst ratio, a build passes at ``<= 1``.

Sequence (every refusal before the first write is by reads only):

    1. :func:`validate_params` (pure), then :func:`check_system` (reads: fields, floors, multi-config);
    2. :func:`save_state` (the merit to a native ``.MF``, the fields and the merit boundary), then the mirrors
       are APPENDED to the field table (a replace-all would zero every field's vignetting);
    3. :func:`write_merit` and :func:`read_back` (merit == MAXX == max(ratio rows) at nominal, else
       ``contrast_merit_readback``);
    4. the inner run; 5. ``finally`` :func:`restore` (merit first, then the added fields), proved by a read-back.

The judge (``judge_page4.camera_merit``) is the reference behaviour. It is ported here, never imported.

Stated residual (audit): a ``focus_travel_mm`` so small that the report's 6-significant-digit print step cannot
decide it (``_tc.airgap_print_decidable``) is only found after the run, as a null yield with a warning; the inputs to
decide it are known before the run, and it is not refused up front.
"""
import math
import os
import tempfile

from .. import mc_stats as _mc_stats
from .._io import is_finite_number, safe_call, safe_exc
from ..errors import transport_loss
from ..enums import _resolve_enum
from . import _analysis_common as _ac
from . import _merit_io as _mio
from . import _optimize_common as _oc
from . import _tolerance_common as _tc

FAMILY = "tolerancing_param"
_MODES = ("sensitivity", "monte_carlo")
_COMPENSATORS = ("paraxial", "dls")
_CONTRAST_KEYS = ("frequency", "floors", "distortion_max_pct", "focus_travel_mm")
_THRESHOLD = 1.0                       # a build passes at a worst ratio <= 1, always
_SAMP = 2                              # 64 x 64 pupil sampling on the MTF rows
_MAXX_REL = 1e-9                       # MAXX == max(ratio rows) at nominal (judge_page4.py:821; exact arithmetic)
_MERIT_REL = 1e-6                      # merit == worst ratio (judge_page4.py:823; the engine's merit sum is a float sum)
_PCTS = (50, 90, 95, 99)
_ZERO_SIG_REL = 1e-6                   # the judge's "an MTF read exactly 0" match
_EPS = 1e-12
_SAVE_PREFIX = "optivibe_ckpt_"             # a prefix the checkpoint census already classifies
# The Monte Carlo wall cap the contrast route uses when the caller gave none. The merit traces every field twice
# (34 MTF rows for 17 fields, plus distortion), about 8.9 s a trial live, so the handler's own 10 s a trial + 60 s
# capped a healthy run. The cap catches a hang, not a slow lens.
_CAP_S_PER_TRIAL = 30
_CAP_SETUP_S = 300
_CAP_SOURCE = "contrast_default"


def _refuse(message, reason, family=FAMILY):
    return _tc.ToleranceError(message + "; nothing was opened", family=family, reason=reason)


# =========================================================================================== pure: parameters
def wants_contrast(params):
    """True when the call asks for the contrast route (the criterion, or a ``contrast`` object, is present)."""
    return isinstance(params, dict) and (dict.get(params, "criterion") == "contrast"
                                         or dict.get(params, "contrast") is not None)


def _number(value, what, reason, *, positive=True):
    if isinstance(value, bool) or not is_finite_number(value) or (positive and value <= 0):
        raise _refuse(f"contrast.{what} must be a finite number > 0, got {value!r}", reason)
    return float(value)


def validate_params(params, mode):
    """Pure checks of the request. Returns ``{frequency, floors, distortion_max_pct, focus_travel_mm}`` (floors as
    given: a float or a list). Raises ``tolerancing_param`` with a ``reason`` for every refusal in the brief."""
    criterion = dict.get(params, "criterion")
    given = dict.get(params, "contrast")
    if criterion != "contrast":
        raise _refuse(f"contrast={given!r} was given with criterion={criterion!r}; it belongs to criterion='contrast'",
                      "contrast_criterion")
    if mode not in _MODES:
        raise _refuse(f"criterion='contrast' runs under mode='sensitivity' or 'monte_carlo' only, not {mode!r}",
                      "contrast_mode")
    if given is None:
        raise _refuse("criterion='contrast' needs contrast={frequency, floors[, distortion_max_pct, focus_travel_mm]}",
                      "contrast_missing")
    if not isinstance(given, dict):
        raise _refuse(f"contrast must be an object with keys {list(_CONTRAST_KEYS)}, got {type(given).__name__}",
                      "contrast_keys")
    unknown = sorted(repr(k) for k in given if k not in _CONTRAST_KEYS)
    if unknown:
        raise _refuse(f"contrast takes the keys {list(_CONTRAST_KEYS)}; unknown {unknown}", "contrast_keys")
    if dict.__contains__(params, "threshold"):
        raise _refuse("threshold is fixed at 1 (the worst ratio) with criterion='contrast'; do not pass it",
                      "contrast_threshold")
    comp = dict.get(params, "compensator") or "paraxial"
    if comp not in _COMPENSATORS:
        raise _refuse(f"criterion='contrast' runs with compensator 'paraxial' or 'dls', not {comp!r}",
                      "contrast_compensator")
    for key in ("airgap", "cb_tilt", "cb_group"):
        if dict.get(params, key) is not None:
            raise _refuse(f"criterion='contrast' does not take {key!r} (a compensator that moves a surface the contrast "
                          "merit refers to)", "contrast_compensator")
    if not dict.__contains__(given, "frequency"):
        raise _refuse("contrast.frequency (lp/mm) is required", "contrast_frequency")
    if not dict.__contains__(given, "floors"):
        raise _refuse("contrast.floors (one number in (0, 1), or one per user field) is required", "contrast_floor")
    out = {"frequency": _number(given["frequency"], "frequency", "contrast_frequency"),
           "distortion_max_pct": None, "focus_travel_mm": None}
    floors = given["floors"]
    seq = floors if isinstance(floors, list) else [floors]
    if not seq:
        raise _refuse("contrast.floors is an empty list", "contrast_floor")
    for f in seq:
        if isinstance(f, bool) or not is_finite_number(f) or not 0.0 < f < 1.0:
            raise _refuse(f"every contrast floor must be a number in (0, 1), got {f!r}", "contrast_floor")
    out["floors"] = [float(f) for f in floors] if isinstance(floors, list) else float(floors)
    if dict.get(given, "distortion_max_pct") is not None:
        out["distortion_max_pct"] = _number(given["distortion_max_pct"], "distortion_max_pct", "contrast_distortion")
    if dict.get(given, "focus_travel_mm") is not None:
        out["focus_travel_mm"] = _number(given["focus_travel_mm"], "focus_travel_mm", "contrast_travel")
        if mode != "monte_carlo":
            raise _refuse("contrast.focus_travel_mm is judged on the per-trial back-gap values of a Monte Carlo run; "
                          "a sensitivity run prints none", "contrast_travel_mode")
        if comp != "dls":
            raise _refuse("contrast.focus_travel_mm needs compensator='dls' (the paraxial refocus prints no per-trial "
                          "back-gap value)", "contrast_travel_compensator")
    return out


# =========================================================================================== pure: fields and plan
def mirror_fields(fields, floors):
    """``([(x, y)], [floor])``: the user fields first and unchanged, then each non-axial ``(0, y)`` field's
    ``(0, -y)``, ``(y, 0)`` and ``(-y, 0)`` images, each taking its parent's floor (the judge's ``mirror_fields``)."""
    pts = [(float(x), float(y)) for x, y in fields]
    out_floors = list(floors)
    for (x, y), floor in zip(fields, floors):
        if abs(x) > _EPS:
            raise ValueError(f"mirror_fields expects +y fields (x = 0), got x = {x!r}")
        if abs(y) <= _EPS:
            continue
        pts += [(0.0, -float(y)), (float(y), 0.0), (-float(y), 0.0)]
        out_floors += [floor] * 3
    return pts, out_floors


def _expand_floors(floors, n_fields):
    if isinstance(floors, list):
        if len(floors) != n_fields:
            raise _refuse(f"contrast.floors has {len(floors)} entries, the lens has {n_fields} fields (one per user "
                          "field, in field order)", "contrast_floor_count")
        return list(floors)
    return [floors] * n_fields


def _row(key, code, p=None, target=0.0, weight=0.0):
    return {"key": key, "code": code, "p": dict(p or {}), "target": float(target), "weight": float(weight)}


def _ref(key):
    return ("ref", key)


def merit_plan(fields, floors, prim_wave, image_surf, freq, dist_limit=None, field_type="object"):
    """Row specs for the contrast merit. ``fields``: every field ``(x, y)`` in field order (field 1 on axis when
    ``dist_limit`` is given); ``floors``: one per field. All rows weight 0, one ``MAXX`` at weight 1.

    Returns ``{"specs", "ratio_keys", "labels"}``; ``labels`` names each ratio row for the reply."""
    raw, mid, ratios, labels = [_row("one", "CONS", target=1.0)], [], [], {}
    dist = dist_limit is not None
    if dist:
        if math.hypot(*fields[0]) > _EPS:
            raise ValueError("field 1 must be on axis (it is the distortion reference)")
        code = "PMAG" if field_type == "object" else "EFFL"
        raw.append(_row("pm", code, {"Wave": prim_wave}))
        rmax = max(math.hypot(x, y) for x, y in fields) or 1.0
    for i, (x, y) in enumerate(fields, start=1):
        cells = {"Samp": _SAMP, "Wave": 0, "Field": i, "Freq": freq, "Grid": 0, "Data Type": 0}
        raw.append(_row(f"T{i}", "MTFT", cells))
        raw.append(_row(f"S{i}", "MTFS", cells))
        if dist:
            ray = {"Surf": image_surf, "Wave": prim_wave, "Hx": x / rmax, "Hy": y / rmax, "Px": 0.0, "Py": 0.0}
            raw.append(_row(f"cx{i}", "REAX", ray))
            raw.append(_row(f"cy{i}", "REAY", ray))
        mid.append(_row(f"dT{i}", "DIFF", {"Op#1": _ref("one"), "Op#2": _ref(f"T{i}")}))
        mid.append(_row(f"dS{i}", "DIFF", {"Op#1": _ref("one"), "Op#2": _ref(f"S{i}")}))
        for kind, name in (("T", "MTFT"), ("S", "MTFS")):
            ratios.append(_row(f"r{kind}{i}", "DIVB", {"Op#": _ref(f"d{kind}{i}"), "Factor": 1.0 - floors[i - 1]}))
            labels[f"r{kind}{i}"] = f"{name} field {i} ({x:g}, {y:g})"
    if dist:
        for i, (x, y) in enumerate(fields, start=1):
            if i == 1:
                continue
            h = math.hypot(x, y) if field_type == "object" else math.hypot(math.tan(math.radians(x)),
                                                                           math.tan(math.radians(y)))
            raw.append(_row(f"h{i}", "CONS", target=h))
            mid += [_row(f"dx{i}", "DIFF", {"Op#1": _ref(f"cx{i}"), "Op#2": _ref("cx1")}),
                    _row(f"dy{i}", "DIFF", {"Op#1": _ref(f"cy{i}"), "Op#2": _ref("cy1")}),
                    _row(f"r{i}", "QSUM", {"Op#1": _ref(f"dx{i}"), "Op#2": _ref(f"dy{i}")}),
                    _row(f"ref{i}", "PROD", {"Op#1": _ref("pm"), "Op#2": _ref(f"h{i}")}),
                    _row(f"aref{i}", "ABSO", {"Op#": _ref(f"ref{i}")}),
                    _row(f"q{i}", "DIVI", {"Op#1": _ref(f"r{i}"), "Op#2": _ref(f"aref{i}")}),
                    _row(f"e{i}", "DIFF", {"Op#1": _ref(f"q{i}"), "Op#2": _ref("one")}),
                    _row(f"ae{i}", "ABSO", {"Op#": _ref(f"e{i}")})]
            ratios.append(_row(f"rD{i}", "DIVB", {"Op#": _ref(f"ae{i}"), "Factor": dist_limit / 100.0}))
            labels[f"rD{i}"] = f"distortion field {i} ({x:g}, {y:g})"
    specs = raw + mid + ratios
    specs.append(_row("maxx", "MAXX", {"Op#1": _ref(ratios[0]["key"]), "Op#2": _ref(ratios[-1]["key"])}, weight=1.0))
    keys = [s["key"] for s in specs]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate merit keys")
    return {"specs": specs, "ratio_keys": [r["key"] for r in ratios], "labels": labels}


def resolve_rows(specs, base):
    """Row number of each key when the specs are appended after ``base`` existing rows; every reference but the
    MAXX range must point backwards (a math operand reads rows above it)."""
    rows = {s["key"]: base + k + 1 for k, s in enumerate(specs)}
    for s in specs:
        for v in s["p"].values():
            if isinstance(v, tuple) and v[0] == "ref":
                if v[1] not in rows:
                    raise KeyError(f"unknown ref {v[1]} in {s['key']}")
                if s["code"] != "MAXX" and rows[v[1]] >= rows[s["key"]]:
                    raise ValueError(f"{s['key']} refers forward to {v[1]}")
    return rows


# =========================================================================================== pure: results
def percentile(sorted_values, p):
    """Nearest-rank percentile of an ascending list (the judge's rule); ``None`` for an empty list."""
    if not sorted_values:
        return None
    n = len(sorted_values)
    return sorted_values[min(n - 1, max(0, int(math.ceil(p / 100.0 * n)) - 1))]


def trial_verdicts(values, at_travel=None):
    """Per-trial ``"pass" | "ratio" | "travel" | "untraceable"``: traced, worst ratio <= 1, and (when ``at_travel``
    flags are given) the compensator inside travel. The classes are disjoint: a trial over the ratio limit is
    ``ratio`` whatever its travel; ``travel`` is a trial that otherwise passes."""
    out = []
    for k, v in enumerate(values):
        if v is None or not math.isfinite(v):
            out.append("untraceable")
        elif v > _THRESHOLD:
            out.append("ratio")
        elif at_travel is not None and at_travel[k]:
            out.append("travel")
        else:
            out.append("pass")
    return out


def zero_signatures(floors):
    """Worst ratios that mean an MTF operand read exactly 0 (a numerical failure, not optics): 1 / (1 - floor)."""
    return sorted({1.0 / (1.0 - f) for f in floors})


def count_zero_signature(values, floors):
    sigs = zero_signatures(floors)
    return sum(1 for v in values if v is not None and math.isfinite(v)
               and any(abs(v - z) <= _ZERO_SIG_REL * z for z in sigs))


def spread(series):
    """``{min, max, std}`` of a list of numbers (std over n - 1), ``None`` values for an empty list."""
    vals = [v for v in series if v is not None and math.isfinite(v)]
    if not vals:
        return {"min": None, "max": None, "std": None, "n": 0}
    mean = math.fsum(vals) / len(vals)
    std = math.sqrt(math.fsum((v - mean) ** 2 for v in vals) / (len(vals) - 1)) if len(vals) > 1 else 0.0
    return {"min": min(vals), "max": max(vals), "std": std, "n": len(vals)}


def summarize(values, floors, at_travel):
    """The contrast reply numbers from the per-trial worst ratios (``None`` = untraceable)."""
    verdict = trial_verdicts(values, at_travel)
    finite = sorted(v for v in values if v is not None and math.isfinite(v))
    n, k = len(values), verdict.count("pass")
    out = {"n_trials": n, "n_pass": k, "yield": (k / n) if n else None,
           "worst_ratio_percentiles": {str(p): percentile(finite, p) for p in _PCTS},
           "n_fail_ratio": verdict.count("ratio"), "n_fail_travel": verdict.count("travel") if at_travel is not None else None,
           "n_untraceable": verdict.count("untraceable"),
           "n_mtf_zero_signature": count_zero_signature(values, floors)}
    if n:
        lo, hi = _mc_stats.clopper_pearson_interval(k, n)
        out["yield_interval"] = {"lo": lo, "hi": hi, "method": "clopper_pearson", "confidence": 0.95}
    return out


# =========================================================================================== engine side: reads
def _read_fields(system):
    f = system.SystemData.Fields
    return [(float(f.GetField(i).X), float(f.GetField(i).Y)) for i in range(1, int(f.NumberOfFields) + 1)]


def _read_field_rows(system):
    f = system.SystemData.Fields
    return [(float(f.GetField(i).X), float(f.GetField(i).Y), float(f.GetField(i).Weight))
            for i in range(1, int(f.NumberOfFields) + 1)]


def _type_name(op):
    return _oc._base_token(op.Type).split(".")[-1]


def _merit_types(system):
    mfe = system.MFE
    return [_type_name(mfe.GetOperandAt(i)) for i in range(1, int(mfe.NumberOfOperands) + 1)]


def _num(v):
    try:
        v = float(v)
    except Exception:  # noqa: BLE001 -- an unreadable number is its own token, never equal to a read one
        return "unreadable"
    return v if math.isfinite(v) else "nan"


def merit_rows(system):
    """Every merit row as ``(type, target, weight, ((Header, value), ...))``: what a restore must give back."""
    mfe = system.MFE
    out = []
    for i in range(1, int(mfe.NumberOfOperands) + 1):
        op = mfe.GetOperandAt(i)
        cells = []
        for c in range(2, 10):
            try:
                cell = op.GetCellAt(c)
                h = _oc._base_token(cell.Header)
                if not h.strip():
                    continue
                integer = _oc._base_token(cell.DataType).endswith("Integer")
                cells.append((h, _num(cell.IntegerValue if integer else cell.DoubleValue)))
            except Exception:  # noqa: BLE001 -- an unused or unreadable column
                continue
        out.append((_type_name(op), _num(op.Target), _num(op.Weight), tuple(cells)))
    return out


def _same_value(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= 1e-11 * max(1.0, abs(a), abs(b))      # the .MF text round trip keeps 13 digits
    return a == b


def rows_equal(a, b):
    """Row-by-row equality of two :func:`merit_rows` reads (floats to the ``.MF`` round-trip precision)."""
    return len(a) == len(b) and all(
        ra[0] == rb[0] and _same_value(ra[1], rb[1]) and _same_value(ra[2], rb[2]) and len(ra[3]) == len(rb[3])
        and all(ha == hb and _same_value(va, vb) for (ha, va), (hb, vb) in zip(ra[3], rb[3]))
        for ra, rb in zip(a, b))


def check_system(system, spec):
    """Reads only: multi-config, the field table, the floors. Returns ``{fields, floors, field_type, prim_wave}``."""
    from . import tolerance_run as _tr
    _tr._multi_config_refusal(system, "criterion='contrast'")
    try:
        fields = _read_fields(system)
    except Exception as exc:  # noqa: BLE001 -- unreadable fields: fail closed
        raise _refuse(f"the field table could not be read ({exc!r})", "contrast_fields")
    if not fields:
        raise _refuse("the lens has no fields", "contrast_fields")
    floors = _expand_floors(spec["floors"], len(fields))
    for k, (x, _y) in enumerate(fields, start=1):
        if abs(x) > _EPS:
            raise _refuse(f"user field {k} has x = {x!r}; the mirroring needs +y fields (x = 0)", "contrast_field_x")
    out = {"fields": fields, "floors": floors, "field_type": None, "prim_wave": None}
    if spec["distortion_max_pct"] is not None:
        if math.hypot(*fields[0]) > _EPS:
            raise _refuse("contrast.distortion_max_pct needs field 1 on axis (the distortion reference)",
                          "contrast_field1_off_axis")
        sf = system.SystemData.Fields
        ftype = _oc._base_token(sf.GetFieldType()).split(".")[-1]
        if ftype not in ("Angle", "ObjectHeight"):
            raise _refuse(f"contrast.distortion_max_pct supports Angle or ObjectHeight fields, not {ftype!r}",
                          "contrast_field_type")
        norm = _oc._base_token(getattr(sf, "Normalization", "Radial")).split(".")[-1]
        if norm != "Radial":
            raise _refuse(f"contrast.distortion_max_pct assumes Radial field normalisation, the lens has {norm!r}",
                          "contrast_field_normalization")
        out["field_type"] = "angle" if ftype == "Angle" else "object"
        try:
            wl = system.SystemData.Wavelengths
            prim = [w for w in range(1, int(wl.NumberOfWavelengths) + 1) if bool(wl.GetWavelength(w).IsPrimary)]
        except Exception as exc:  # noqa: BLE001 -- unreadable: fail closed
            raise _refuse(f"the primary wavelength could not be read ({exc!r})", "contrast_primary_wave")
        if len(prim) != 1:
            raise _refuse(f"the primary wavelength could not be read back ({prim!r})", "contrast_primary_wave")
        out["prim_wave"] = prim[0]
    return out


# =========================================================================================== engine side: writes
def save_state(session, system):
    """Save the user's merit to a native ``.MF`` (magic-gated: a silent no-op save refuses BEFORE anything is changed)
    and record the field table, the merit's row types and the wizard boundary. Returns the state dict."""
    fd, path = tempfile.mkstemp(suffix=".MF", prefix=_SAVE_PREFIX)
    os.close(fd)
    try:
        system.MFE.SaveMeritFunction(path.replace("\\", "/"))
        if not _mio._is_merit_file(path):
            raise _refuse("the merit function could not be saved (the save wrote no native merit file), so it could "
                          "not be restored afterwards", "contrast_merit_save")
        return {"path": path, "merit_types": _merit_types(system), "merit_rows": merit_rows(system), "fields": _read_field_rows(system),
                "boundary": getattr(session, "_merit_wizard_boundary", _ABSENT), "n_added": 0}
    except BaseException:
        _unlink(path)
        raise


_ABSENT = object()


def _unlink(path):
    try:
        os.unlink(path)
    except OSError:
        pass


def add_mirror_fields(system, saved, mirrors):
    """APPEND the mirror fields (weight 1) after the user's; read the whole table back. ``saved["n_added"]`` counts
    every call that landed so a partial failure is still unwound by :func:`restore`."""
    sf = system.SystemData.Fields
    n0 = len(saved["fields"])
    for x, y in mirrors:
        sf.AddField(float(x), float(y), 1.0)
        saved["n_added"] += 1
    got = _read_fields(system)
    want = [(a, b) for a, b, _w in saved["fields"]] + [(float(x), float(y)) for x, y in mirrors]
    if len(got) != len(want) or any(abs(a - c) > 1e-9 or abs(b - d) > 1e-9 for (a, b), (c, d) in zip(got, want)):
        raise _tc.ToleranceError(f"the field table reads back {got!r}, expected {want!r}; nothing was run",
                                 family="tolerancing_run", reason="contrast_fields_readback")
    return n0


def write_merit(system, specs):
    """Clear the MFE and append the specs; every cell is written by its Header and DataType and read back.
    Returns ``{key: row number}``. (The judge's ``write_merit``: one BLNK row is added first so the specs are
    numbered after whatever the editor then holds.)"""
    mfe = system.MFE
    enum = _oc._merit_operand_enum(system)
    mfe.DeleteAllRows()
    first = mfe.AddOperand()
    if not bool(first.ChangeType(_resolve_enum(enum, "BLNK"))):
        raise _write_error("MFE ChangeType(BLNK) failed")
    base = int(mfe.NumberOfOperands)
    rows = resolve_rows(specs, base)
    for sp in specs:
        op = mfe.AddOperand()
        if not bool(op.ChangeType(_resolve_enum(enum, sp["code"]))):
            raise _write_error(f"MFE ChangeType({sp['code']}) failed")
        cells = {}
        for c in range(2, 10):
            try:
                cell = op.GetCellAt(c)
                h = _oc._base_token(cell.Header)
                if h.strip():
                    cells[h] = cell
            except Exception:  # noqa: BLE001 -- an unused column
                pass
        for h, v in sp["p"].items():
            if isinstance(v, tuple) and v[0] == "ref":
                v = rows[v[1]]
            if h not in cells:
                raise _write_error(f"{sp['key']} ({sp['code']}) has no cell {h!r}; live headers {sorted(cells)}")
            cell = cells[h]
            if _oc._base_token(cell.DataType).endswith("Integer"):
                cell.IntegerValue = int(v)
                if int(cell.IntegerValue) != int(v):
                    raise _write_error(f"{sp['key']} {h} read back {cell.IntegerValue!r}")
            else:
                cell.DoubleValue = float(v)
                if abs(float(cell.DoubleValue) - float(v)) > 1e-12 * max(1.0, abs(float(v))):
                    raise _write_error(f"{sp['key']} {h} read back {cell.DoubleValue!r}")
        op.Target = sp["target"]
        op.Weight = sp["weight"]
        if abs(float(op.Target) - sp["target"]) > 1e-12 * max(1.0, abs(sp["target"])) or float(op.Weight) != sp["weight"]:
            raise _write_error(f"{sp['key']} target/weight read back {op.Target!r}/{op.Weight!r}")
    if int(mfe.NumberOfOperands) != base + len(specs):
        raise _write_error(f"the merit holds {int(mfe.NumberOfOperands)} rows, expected {base + len(specs)}")
    for sp in specs:
        t = _type_name(mfe.GetOperandAt(rows[sp["key"]]))
        if t != sp["code"]:
            raise _write_error(f"row {rows[sp['key']]} is {t}, expected {sp['code']}")
    return rows


def _write_error(why):
    return _tc.ToleranceError(f"the contrast merit could not be written ({why}); nothing was run",
                              family="tolerancing_run", reason="contrast_merit_write")


def read_back(system, rows, plan):
    """The nominal read, the judge's two tolerances: MAXX == max(ratio rows) within 1e-9 and merit == worst ratio within 1e-6
    (relative to max(1, worst)), else ``contrast_merit_readback``.
    Returns ``{worst_ratio, worst_key, label, ratios}``."""
    mfe = system.MFE
    merit = float(mfe.CalculateMeritFunction())
    ratios = {k: float(mfe.GetOperandAt(rows[k]).Value) for k in plan["ratio_keys"]}
    maxx = float(mfe.GetOperandAt(rows["maxx"]).Value)
    worst_key = max(ratios, key=lambda k: ratios[k])
    worst = ratios[worst_key]
    if not all(math.isfinite(v) for v in list(ratios.values()) + [maxx, merit]):
        bad = [plan["labels"][k] for k, v in ratios.items() if not math.isfinite(v)]
        raise _tc.ToleranceError(
            f"the contrast merit reads a non-finite value at nominal (merit {merit!r}, MAXX {maxx!r}, ratio rows "
            f"{bad or 'finite'}); nothing was run", family="tolerancing_run", reason="contrast_merit_readback")
    scale = max(1.0, abs(worst))
    if abs(maxx - worst) > _MAXX_REL * scale or abs(merit - worst) > _MERIT_REL * scale:
        raise _tc.ToleranceError(
            f"the contrast merit does not read as the worst ratio at nominal: merit {merit!r}, MAXX {maxx!r}, "
            f"largest ratio row {worst!r} ({plan['labels'][worst_key]}); nothing was run",
            family="tolerancing_run", reason="contrast_merit_readback")
    return {"worst_ratio": worst, "worst_key": worst_key, "label": plan["labels"][worst_key], "ratios": ratios}


def restore(session, system, saved):
    """Put the user's merit and field table back, merit first (its rows name the added fields), and PROVE it: row
    count and operand types for the merit, field count and coordinates for the fields. Never raises.
    ``restored`` is True only when both proofs hold."""
    steps = []
    merit = {"n_rows_before": len(saved["merit_types"]), "n_rows_after": None, "types_equal": None, "rows_equal": None}
    fields = {"n_before": len(saved["fields"]), "n_after": None, "coordinates_equal": None}
    try:
        system.MFE.LoadMeritFunction(saved["path"].replace("\\", "/"))
        merit["n_rows_after"] = int(system.MFE.NumberOfOperands)
        merit["types_equal"] = _merit_types(system) == saved["merit_types"]
        merit["rows_equal"] = rows_equal(merit_rows(system), saved["merit_rows"])
    except Exception as exc:  # noqa: BLE001 -- the proof says it, the step is named
        steps.append(f"merit: {type(exc).__name__}")
    try:
        sf = system.SystemData.Fields
        for _ in range(max(0, int(sf.NumberOfFields) - len(saved["fields"]))):     # bounded: one delete per added field
            before = int(sf.NumberOfFields)
            sf.DeleteFieldAt(before)
            if int(sf.NumberOfFields) >= before:
                steps.append("fields: DeleteFieldAt(%d) did not remove the field" % before)
                break
        got = _read_field_rows(system)
        fields["n_after"] = len(got)
        fields["coordinates_equal"] = (len(got) == len(saved["fields"]) and all(
            abs(a - c) <= 1e-9 and abs(b - d) <= 1e-9 for (a, b, _w), (c, d, _v) in zip(got, saved["fields"])))
    except Exception as exc:  # noqa: BLE001
        steps.append(f"fields: {type(exc).__name__}")
    boundary = saved["boundary"]
    try:
        if boundary is _ABSENT:
            if hasattr(session, "_merit_wizard_boundary"):
                delattr(session, "_merit_wizard_boundary")
        else:
            session._merit_wizard_boundary = boundary
    except Exception:  # noqa: BLE001 -- a session without the attribute slot: nothing to restore
        pass
    ok = (merit["n_rows_after"] == merit["n_rows_before"] and merit["types_equal"] is True and merit["rows_equal"] is True
          and fields["n_after"] == fields["n_before"] and fields["coordinates_equal"] is True and not steps)
    if ok:
        _unlink(saved["path"])
    out = {"restored": bool(ok), "merit": merit, "fields": fields, "failed_steps": steps}
    if not ok:
        out["backup_path"] = saved["path"]       # the user's merit as a native .MF: kept, never deleted, when not proven back
    return out


# =========================================================================================== the run
def _focus_block(text, back_surface, nominal, travel, n):
    """``(focus_compensator, at_travel flags or None, warning or None)`` from the per-trial back-gap lines."""
    series = _tc.mc_trial_series(text, {("T", int(back_surface))}, n_expected=n) if text else None
    if series is None:
        return ({"min": None, "max": None, "std": None, "n": 0, "reason": "unpaired"}, None,
                "contrast_focus_unpaired: the per-trial back-gap values could not be paired with the trials, so the "
                "focus compensator is not reported" + ("; the focus travel is not judged and the yield is null"
                                                        if travel is not None else ""))
    values = [None if t is None else t[("T", int(back_surface))] for t in series]
    block = spread(values)
    block["nominal_lde"] = nominal
    flags = None
    if travel is not None:
        tb = _tc.airgap_trial_bounds(text, back_surface, nominal, travel, n_expected=n)
        if tb is None or tb.get("at_bound") is None:
            return block, None, (f"contrast_travel_undecidable: the back-gap values could not be judged against "
                                 f"+-{travel:g} ({(tb or {}).get('reason') or 'unpaired'}); the yield is null")
        flags = tb["at_bound"]
    return block, flags, None


def run(session, params, tolerance, cap_s=None):
    """The contrast route. ``tolerance`` is the (never-raise wrapped) handler, called with ``criterion='merit'``.
    ``cap_s`` is the caller's keyword wall cap; it goes to the inner call unchanged (the handler's own precedence).
    A caller's ``cap_s`` (keyword or param) always wins. With none, Monte Carlo gets ``trials * _CAP_S_PER_TRIAL +
    _CAP_SETUP_S`` seconds, sent as ``inner["cap_s"]``."""
    from . import tolerance_run as _tr
    mode = dict.get(params, "mode")
    spec = validate_params(params, mode)
    caller_full = _tr._bool_param(params, "full", False)      # the handler's own door, before ``full`` is forced below
    system = session.system
    info = check_system(system, spec)
    pts, floors = mirror_fields(info["fields"], info["floors"])
    n_user = len(info["fields"])
    image_surf = _tc._image_surface_index(system)
    back_surface = None if image_surf is None else image_surf - 1
    try:
        back_nominal = float(system.LDE.GetSurfaceAt(back_surface).Thickness) if back_surface and back_surface >= 1 else None
    except Exception:  # noqa: BLE001
        back_nominal = None
    plan = merit_plan(pts, floors, info["prim_wave"], image_surf, spec["frequency"], spec["distortion_max_pct"],
                      info["field_type"] or "object")
    if spec["focus_travel_mm"] is not None and (back_surface is None or back_nominal is None):
        raise _refuse("contrast.focus_travel_mm needs the back gap's thickness, which could not be read",
                      "contrast_travel_compensator")

    travel_lens = lens_unit = None
    if spec["focus_travel_mm"] is not None:
        # The back-gap values (LDE and report) are in LENS units; the travel is asked in mm. The tool's own unit
        # helper gives the lens unit's micrometre factor (``_analysis_common._lens_unit_and_um_factor``).
        lens_unit, _label, um = _ac._lens_unit_and_um_factor(system)
        if um is None:
            raise _refuse(f"contrast.focus_travel_mm is in mm and the lens unit {lens_unit!r} has no known size, so it "
                          "cannot be compared with the back-gap values", "contrast_travel_units")
        travel_lens = spec["focus_travel_mm"] * 1000.0 / um

    saved = save_state(session, system)
    made_report = not dict.__contains__(params, "output_file") or dict.get(params, "output_file") is None
    report_path = None
    env = None
    nominal = None
    proof = None
    busy = False
    failure = None
    default_cap = None
    try:
        add_mirror_fields(system, saved, pts[n_user:])
        rows = write_merit(system, plan["specs"])
        nominal = read_back(system, rows, plan)

        inner = dict(params)
        inner.pop("contrast", None)
        inner["criterion"] = "merit"
        if mode == "monte_carlo":
            inner["full"] = True
            if cap_s is None and not dict.__contains__(params, "cap_s"):
                try:
                    default_cap = float(_tr._resolve_trials(params) * _CAP_S_PER_TRIAL + _CAP_SETUP_S)
                except _tc.ToleranceError:
                    default_cap = None      # bad trials: the inner call refuses it as it always did
                if default_cap is not None:
                    # The inner handler labels a cap "caller" (keyword) or "param" (params) and cannot say "contrast
                    # default", so run_summary.cap_source reads "param" here; the contrast block carries the honest
                    # default_cap_s and cap_source ("contrast_default").
                    inner["cap_s"] = default_cap
        if made_report:
            fd, report_path = tempfile.mkstemp(suffix=".txt", prefix="optivibe_tol_")
            os.close(fd)
            inner["output_file"] = report_path
        env = tolerance(session, inner, **({} if cap_s is None else {"cap_s": cap_s}))
        busy = isinstance(env, dict) and env.get("reason") == "cap_stop_failed"
    except Exception as exc:  # noqa: BLE001 -- the restore below runs first; the envelope carries its proof
        failure = exc
    finally:
        if busy:
            proof = {"restored": False, "merit": None, "fields": None, "failed_steps": ["engine_still_running"]}
        else:
            proof = restore(session, system, saved)
    if report_path is not None and failure is not None:
        _unlink(report_path)
    if failure is not None:
        loss = transport_loss(failure)
        if loss is not None:
            raise loss
        return _failure_envelope(failure, proof)
    text = None
    if isinstance(env, dict):
        path = env.get("report_path") or report_path
        raw = _tc.read_report_bytes(path) if path else None
        try:
            text = _tc.decode_tol_report(raw) if raw else None
        except Exception:  # noqa: BLE001 -- the inner run already parsed it; a re-decode miss only drops the focus block
            text = None
    if report_path is not None:
        _unlink(report_path)
    return _finish(env, proof, spec, nominal, pts, floors, n_user, mode, text, back_surface, back_nominal,
                   caller_full=caller_full, travel_lens=travel_lens, lens_unit=lens_unit, default_cap=default_cap)


def _failure_envelope(exc, proof):
    """A refusal or throw after the merit / fields were touched: the structured family and reason, plus the restore proof."""
    family = safe_call(lambda: getattr(exc, "family", None), None)
    reason = safe_call(lambda: getattr(exc, "reason", None), None)
    if not isinstance(exc, _tc.ToleranceError):
        family, reason = "tolerancing_run", None
    extra = {} if reason is None else {"reason": reason}
    return _ac.error_envelope("tolerance", family or "tolerancing_run", safe_exc(exc), restored=proof["restored"],
                              contrast={"restored": proof}, **extra)


def _finish(env, proof, spec, nominal, pts, floors, n_user, mode, text, back_surface, back_nominal, *, caller_full, travel_lens=None,
            lens_unit=None, default_cap=None):
    block = {"rule": {"frequency_lp_mm": spec["frequency"],
                      "fields": [{"field": i, "x": x, "y": y, "floor": f, "mirror": i > n_user}
                                 for i, ((x, y), f) in enumerate(zip(pts, floors), start=1)],
                      "threshold": _THRESHOLD, "distortion_max_pct": spec["distortion_max_pct"],
                      "focus_travel_mm": spec["focus_travel_mm"], "focus_travel_lens_units": travel_lens,
                      "lens_unit": lens_unit},
             "restored": proof}
    if default_cap is not None:
        block["default_cap_s"] = default_cap
        block["cap_source"] = _CAP_SOURCE
    if nominal is not None:
        block["nominal_worst_ratio"] = nominal["worst_ratio"]
        block["nominal_worst_row"] = nominal["label"]
    if not isinstance(env, dict):
        env = {"ok": False, "error_family": "tolerancing_run", "error": "the contrast run returned no result",
               "tool": "tolerance"}
    warnings = list(env.get("warnings") or [])
    if env.get("ok") is True and mode == "monte_carlo":
        values = env.get("per_trial")
        if isinstance(values, list) and values:
            n = len(values)
            focus, flags, warn = (_focus_block(text, back_surface, back_nominal, travel_lens, n)
                                  if (text and back_surface is not None) else
                                  ({"min": None, "max": None, "std": None, "n": 0, "reason": "no_report"}, None, None))
            have_travel = spec["focus_travel_mm"] is not None
            all_untraced = all(v is None or not math.isfinite(v) for v in values)
            if warn and not (have_travel and all_untraced):
                warnings.append(warn)
            summ = summarize(values, floors, flags if have_travel and flags is not None else None)
            # every trial untraceable: no back-gap readings exist, and the pass count is 0 whatever the travel
            yield_ok = not have_travel or flags is not None or all_untraced
            block.update({k: summ[k] for k in ("n_fail_ratio", "n_fail_travel", "n_untraceable",
                                               "n_mtf_zero_signature", "worst_ratio_percentiles")})
            block["yield"] = ({"threshold": _THRESHOLD, "n_trials": summ["n_trials"], "n_pass": summ["n_pass"],
                               "yield": summ["yield"], "yield_interval": summ.get("yield_interval"),
                               "failure_rule": ("ratio_above_1_or_untraceable" + ("_or_focus_travel" if have_travel else ""))}
                              if yield_ok else {"threshold": _THRESHOLD, "yield": None, "reason": "travel_undecidable"})
            block["focus_compensator"] = focus
            if summ["n_mtf_zero_signature"]:
                warnings.append(f"contrast_mtf_zero_signature: {summ['n_mtf_zero_signature']} trial(s) read a worst "
                                "ratio of exactly 1/(1 - floor), the signature of an MTF operand that read 0 (a "
                                "numerical failure, not optics); read them as failures, not as optics")
            if not caller_full:
                env.pop("per_trial", None)
    if nominal is not None:
        n0 = nominal["worst_ratio"]
        for z in zero_signatures(floors):
            if abs(n0 - z) <= _ZERO_SIG_REL * z:
                warnings.append("contrast_nominal_zero_signature: the NOMINAL worst ratio is 1/(1 - floor): an MTF "
                                "operand read 0 on the unperturbed lens; compare the nominal MTF with get_mtf before "
                                "believing any ratio")
                break
    if warnings:
        env["warnings"] = warnings
    env["contrast"] = block
    if proof["restored"] is not True and env.get("ok") is True:
        return {"ok": False, "error_family": "tolerancing_run", "reason": "contrast_not_restored", "tool": "tolerance",
                "error": "the user's merit function or field table could not be proven restored after the contrast "
                         "run; reload the design with load_design", "restored": False, "contrast": block,
                "warnings": warnings}
    if proof["restored"] is not True:
        env["restored"] = False
    return env
