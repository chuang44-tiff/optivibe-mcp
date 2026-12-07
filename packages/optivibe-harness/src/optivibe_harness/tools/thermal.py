"""tools/thermal.py -- ``thermal(mode='analyze')``: the loaded lens over a temperature range, read on a copy.

``mode='optimize'`` is a second mode: ``_call`` hands it to ``_thermal_merit.run``, which builds the same
thermal configurations on the LIVE lens through ``_write_thermal`` (the one build path) and restores them. The
rest of this docstring describes ``analyze``.

The design is never changed. The tool copies the system (``CopySystem``), turns on the index
adjustment to the environment on the copy, writes a housing expansion coefficient on every air
surface of the copy, lets ``RunTool_MakeThermal`` build the temperature configurations there, reads
EFL, the paraxial focus offset and the RMS wavefront per configuration, closes the copy without
saving, and then PROVES the design equals what it was (``design_untouched``): the widened lens state
plus the surface TCE column, the environment, the configuration shape and the system file.

Order (spec 5.1): params, gate, as-found record, nominal read, copy run, proof (in ``finally``),
table (pure), envelope. A table is never returned beside a failed proof or an unclosed copy.
A transport loss is never swallowed: the close and the proof are still attempted and it is re-raised.
"""
import math

from .._io import safe_exc
from ..errors import SessionClosedError, map_dotnet_exception
from ..server import ToolSpec
from . import _analysis_common as _ac
from . import _layout_geometry as _geom
from . import _lens_state as _ls
from . import _measurement_common as _mc
from . import _optimize_common as _oc
from . import _solve_cells as _sc
from . import analysis_measure as _am

_TOOL = "thermal"

# error families (spec 4)
_PARAM = "thermal_param"
_MULTI = "thermal_multi_config"
_UNSUPPORTED = "thermal_unsupported"
_SURFACE_TYPE = "thermal_surface_type"
_GLASS_DATA = "thermal_glass_data"
_UNREADABLE = "thermal_unreadable"
_INCOMPLETE = "thermal_incomplete"
_PRESSURE = "thermal_pressure"
_FAILED = "thermal_failed"
_CHANGED = "thermal_design_changed"

_MODES = ("analyze", "optimize")
_KEYS = {"analyze": ("mode", "t_min", "t_max", "steps", "housing_tce", "tce_override", "refocus"),
         "optimize": ("mode", "t_min", "t_max", "steps", "housing_tce", "tce_override", "merit", "rows",
                      "optimize", "refocus")}
_REFOCUS = ("none", "paraxial", "best_rms", "per_temperature")
_REFOCUS_BY_MODE = {"analyze": ("none", "paraxial", "best_rms"), "optimize": ("none", "per_temperature")}
_REFOCUS_METRIC = "field-weighted mean RMS wavefront (RWCE, to centroid)"
_GS_HALF = 0.5                   # mm: the best_rms search window half-width about the paraxial plane
_GS_TOL = 1e-4                   # mm: the golden-section stop width
_MM_PER_UNIT = {"mm": 1.0, "cm": 10.0, "in": 25.4, "m": 1000.0}   # by ``ctx["units"]`` (``_lens_units_string``)
_CELL_TOL = 1e-9                 # mm: an MCE cell reads back at 15 significant digits; the freeze and the write agree to this
_DEFAULT_STEPS = {"analyze": 3, "optimize": 2}
_MISSING = object()
_DEFAULT_T = (-20.0, 60.0)
_DEFAULT_TCE = 23.6
_UNIT = "1e-6/K"
_TD_MIN_DT = 1.0                 # K: the smallest excitation the glass_td_missing response test accepts
_TD_REL = 1e-12
_RING = 6
_TEMP_TOL = 1e-9
_ABS_ZERO_C = -273.15            # C: t_min must be above it 
_MIN_SPAN_K = _TD_MIN_DT         # K: t_max - t_min at least this (the same 1 K floor)
_SPAN_TOL = 1e-9                 # K: a 1 K span typed in decimals (0.4 / 1.4) computes under 1.0 by float rounding
_MAX_STEP_COUNT = 6              # the largest steps - 1 (_whole admits 2 to 7): the grid is k * span for k up to this
_ALLOWED_TYPES = ("Standard", "EvenAspheric")
_REFUSE_SURFACES = "every air surface from 1 to the image"
_RMS_CONVENTION = (
    "RWCE: RMS wavefront to the centroid, Wave 0 (all wavelengths), ring density 6, at the "
    "housing-carried image plane with no refocus; fields meridional (Hx 0, Hy = Y / max|Y|). "
    "Not the Quick Yield metric.")
_RAY = {"Surf": 2, "Wave": 3, "Hx": 4, "Hy": 5, "Px": 6, "Py": 7}

_DESCRIPTION = (
    "mode='analyze' reads the loaded lens over a temperature range on a "
    'copy; the design is left as found, and the result proves it (design_untouched). t_min, '
    't_max in C (default -20, 60, a common commercial range); steps 2..7 (default 3) thermal configs plus the nominal. '
    'housing_tce in 1e-6/K (-5 to 250, default 23.6, aluminium; pass 23.6, not 23.6e-6) expands every '
    'air gap from surface 1 to the image; tce_override {"<surface>": tce}, air surfaces '
    'only, -500 to 250 (negative for a re-entrant mount): an effective TCE on the rim length of this gap (displacement per K / rim gap); a value for another length does not transfer; a small rim gap is ill-conditioned; polymers creep, their CTE varies with grade and temperature, and PTFE has a phase transition near 19 C. Every gap is held at its rim. The model puts the detector on the same housing; for a separate detector mount, set tce_override on the image gap. Per temperature: efl, defocus '
    '(paraxial focus minus image plane, + = behind it), focus_shift (defocus minus the '
    "nominal row's), rms_wavefront per field (waves, polychromatic, to centroid, at the "
    'fixed plane; not the Quick Yield metric). worst covers the sampled temperatures only. '
    'nominal_check compares the flag-on nominal with the lens as found. glass_td_missing '
    'lists glasses with no thermal index data (air index only). thermal_incomplete: a '
    'sample is missing, give no verdict. Refuses multi-config, non-sequential or afocal '
    'systems, mirrors, coordinate breaks, an object in glass, surfaces other than Standard and Even Asphere, '
    'model glass, material solves other than Substitute, fields off the Y axis and unknown '
    'params.'
    " refocus='paraxial' or 'best_rms' (analyze only) adds refocused reads and refocus.travel_mm (mm; the per-row refocus_gap_delta stays in units.length); best_rms minimises the field-weighted mean RWCE within +/-0.5 mm of paraxial, not worst-field."
    " refocus='per_temperature' (optimize only) frees the image gap of every config but the first; those planes "
    "exist only in focus_table."
    " mode='optimize' rests the lens over the range in one call (steps default 2): builds the configs on it "
    "with its radius, thickness and Even Asphere term variables in config 1, runs build_merit(span_configs=true, **merit), "
    "add_operand(config=1, **r) per rows item and DLS optimize(**optimize: cycles default 10, max_passes default 1, "
    "time_budget_s; algorithm, run_id, auto_normalize, recover_thin refuse), then restores one config, the "
    "variables, TCE, flag and merit, proven (restored). Its trail files hold the thermal lens. A focus solve "
    "on the image gap ends Fixed. Leaves a grid point at the nominal out (config 1 is the nominal; rows' config numbers count temperatures_c after it), and refuses "
    "other solves, other variables and a multi-configuration editor with more than one row.")


class _Refuse(Exception):
    """An expected refusal: an error envelope with this family / reason / message."""

    def __init__(self, family, reason, message, extra=None):
        super().__init__(message)
        self.family, self.reason, self.message = family, reason, message
        self.extra = dict(extra or {})


# --------------------------------------------------------------------------- #
# transport loss (spec 4)
# --------------------------------------------------------------------------- #
def _loss(exc):
    """The transport-loss exception in ``exc``'s ``__cause__`` chain (``exc`` itself first), else ``None``."""
    seen = 0
    while exc is not None and seen < 8:
        if isinstance(exc, SessionClosedError) or isinstance(map_dotnet_exception(exc), SessionClosedError):
            return exc
        exc, seen = exc.__cause__, seen + 1
    return None


def _check(exc):
    """Re-raise a transport loss (the loss itself, so dispatch maps it); any other fault returns."""
    loss = _loss(exc)
    if loss is not None:
        raise loss


def _loss_of(exc, system):
    """The transport loss behind ``exc``, including the one a cause-less StateUnreadable hides."""
    loss = _loss(exc)
    if loss is None and isinstance(exc, _ls.StateUnreadable) and exc.__cause__ is None:
        try:
            int(system.LDE.NumberOfSurfaces)
        except Exception as live:  # noqa: BLE001 -- a loss on the liveness read is a loss
            return _loss(live)
    return loss


# --------------------------------------------------------------------------- #
# step 0: params (pure)
# --------------------------------------------------------------------------- #
def _real(value):
    """A finite real as a float, else ``None`` (a bool, a non-number, nan, inf and an int too big for a float)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        x = float(value)
    except OverflowError:
        return None
    return x if math.isfinite(x) else None


_HOUSING_TCE_RANGE = (-5.0, 250.0)       # raised from 100 to 250 (acetal, PTFE, UHMW-PE housings)
_OVERRIDE_TCE_RANGE = (-500.0, 250.0)    # wide enough for a re-entrant (compensating) mount


def _tce_class(value, bounds):
    """The one classifier: ``"unit"`` for a non-number, a bool, nan, inf or 0 < |x| < 0.01 (a per-kelvin value typed
    as 23.6e-6); ``"range"`` for a finite real outside ``bounds``; ``None`` when valid (exactly 0 is valid)."""
    x = _real(value)
    if x is None or 0.0 < abs(x) < 0.01:
        return "unit"
    return None if bounds[0] <= x <= bounds[1] else "range"


def _tce_in(value, bounds):
    """True when ``_tce_class`` finds nothing wrong."""
    return _tce_class(value, bounds) is None


def _tce_ok(value):
    """housing_tce: [-5, 250]."""
    return _tce_in(value, _HOUSING_TCE_RANGE)


def _override_ok(value):
    """tce_override values: [-500, 250]."""
    return _tce_in(value, _OVERRIDE_TCE_RANGE)


def _tce_refusal(name, value, bounds, hint):
    """The ``_Refuse`` for a bad TCE (``tce_unit`` or ``tce_range``), else ``None``."""
    kind = _tce_class(value, bounds)
    if kind == "unit":
        return _Refuse(_PARAM, "tce_unit", "%s is in 1e-6/K%s; got %r" % (name, hint, value))
    if kind == "range":
        return _Refuse(_PARAM, "tce_range", "%s must be from %g to %g (1e-6/K); got %r"
                       % (name, bounds[0], bounds[1], value))
    return None


def _whole(value):
    """A whole number from 2 to 7 as an int (3 and 3.0 both read 3), else ``None``."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    x = _real(value)
    if x is None or x != int(x):
        return None
    return int(x) if 2 <= int(x) <= 7 else None


def _params(params):
    if not isinstance(params, dict):
        params = {}
    mode = params.get("mode")
    if not (isinstance(mode, str) and mode in _MODES):
        raise _Refuse(_PARAM, "mode", "mode must be one of %r" % (list(_MODES),))
    names = [_oc._base_token(k) for k in params]
    unknown = sorted(n for n in names if n not in _KEYS[mode])
    if unknown:
        raise _Refuse(_PARAM, "unknown_key", "unknown param(s) %s; valid keys: %s" % (unknown, list(_KEYS[mode])))
    t_min, t_max = params.get("t_min", _MISSING), params.get("t_max", _MISSING)
    t_min = _DEFAULT_T[0] if t_min is _MISSING else t_min
    t_max = _DEFAULT_T[1] if t_max is _MISSING else t_max
    lo, hi = _real(t_min), _real(t_max)
    if (lo is None or hi is None or lo <= _ABS_ZERO_C or not math.isfinite((hi - lo) * _MAX_STEP_COUNT)
            or hi - lo < _MIN_SPAN_K - _SPAN_TOL):
        raise _Refuse(_PARAM, "range", "t_min and t_max must be finite numbers (C), t_min above %g C, with t_max - "
                      "t_min at least %g K" % (_ABS_ZERO_C, _MIN_SPAN_K))
    steps = params.get("steps", _MISSING)
    steps = _DEFAULT_STEPS[mode] if steps is _MISSING else steps
    if _whole(steps) is None:
        raise _Refuse(_PARAM, "steps", "steps must be a whole number from 2 to 7")
    tce, source = params.get("housing_tce", _MISSING), "given"
    if tce is _MISSING:
        tce, source = _DEFAULT_TCE, "default (aluminium)"
    bad = _tce_refusal("housing_tce", tce, _HOUSING_TCE_RANGE, " (aluminium is 23.6, not 23.6e-6)")
    if bad is not None:
        raise bad
    raw = params.get("tce_override", _MISSING)
    overrides = {}
    if raw is not _MISSING and raw != {}:
        if not isinstance(raw, dict):
            raise _Refuse(_PARAM, "override_key", "tce_override must be an object {\"<surface>\": tce}")
        for key, value in raw.items():
            if not (isinstance(key, str) and key.isdigit()):
                raise _Refuse(_PARAM, "override_key", "tce_override key %r is not a surface number" % (key,))
            try:
                surface = int(key)
            except ValueError:
                raise _Refuse(_PARAM, "override_key", "tce_override key %r is not a surface number" % (key,))
            if "%d" % surface != key:
                raise _Refuse(_PARAM, "override_key", "tce_override key %r is not a canonical surface number" % (key,))
            bad = _tce_refusal("tce_override[%r]" % (key,), value, _OVERRIDE_TCE_RANGE, "")
            if bad is not None:
                raise bad
            overrides[surface] = _real(value)
    refocus = params.get("refocus", _MISSING)
    refocus = "none" if refocus is _MISSING else refocus
    if not (isinstance(refocus, str) and refocus in _REFOCUS):
        raise _Refuse(_PARAM, "refocus", "refocus must be one of %r; got %r" % (list(_REFOCUS), refocus))
    if refocus not in _REFOCUS_BY_MODE[mode]:
        raise _Refuse(_PARAM, "refocus_mode", "refocus=%r is not available in mode=%r; this mode accepts %r"
                      % (refocus, mode, list(_REFOCUS_BY_MODE[mode])))
    out = {"mode": mode, "t_min": _real(t_min), "t_max": _real(t_max), "steps": _whole(steps),
           "tce": _real(tce), "source": source, "overrides": overrides, "refocus": refocus}
    if mode == "optimize":
        out["merit"] = _merit_param(params.get("merit", _MISSING))
        out["rows"] = _rows_param(params.get("rows", _MISSING), out["steps"])
        out["optimize"] = _optimize_param(params.get("optimize", _MISSING))
    return out


def _merit_param(raw):
    """``merit`` as a fresh dict (default ``{}``). ``preserve_custom`` truthy, or ``span_configs`` present and not
    ``True``, refuses ``merit_key``; the call forces ``span_configs`` to ``True``."""
    if raw is _MISSING:
        return {}
    if not isinstance(raw, dict):
        raise _Refuse(_PARAM, "merit_key", "merit must be an object of build_merit params")
    for key, value in raw.items():
        name = _oc._base_token(key)
        if name == "preserve_custom" and value:
            raise _Refuse(_PARAM, "merit_key", "merit.preserve_custom is refused: the call builds a spanning merit "
                          "and restores the merit as found")
        if name == "span_configs" and value is not True:
            raise _Refuse(_PARAM, "merit_key", "merit.span_configs is forced true in this mode; got %r" % (value,))
    return dict(raw)


def _rows_param(raw, steps):
    """``rows`` as a list of fresh dicts, each with ``config`` set: 1 when the key is absent, else a whole number
    from 1 to ``steps + 1`` (``null``, a bool or anything else refuses: ``add_operand`` reads ``config: None`` as
    the unscoped path, which evaluates in the last configuration)."""
    if raw is _MISSING:
        return []
    if not isinstance(raw, list) or not all(isinstance(r, dict) for r in raw):
        raise _Refuse(_PARAM, "rows", "rows must be a list of objects (add_operand params)")
    out = []
    for i, row in enumerate(raw):
        item = dict(row)
        config = 1
        for key in list(item):
            if _oc._base_token(key) == "config":
                config = item.pop(key)
        x = None if isinstance(config, bool) or not isinstance(config, (int, float)) else _real(config)
        if x is None or x != int(x) or not 1 <= int(x) <= steps + 1:
            raise _Refuse(_PARAM, "rows", "rows[%d].config must be a whole number from 1 to %d; got %r"
                          % (i, steps + 1, config))
        item["config"] = int(x)
        out.append(item)
    return out


def _optimize_param(raw):
    """``optimize`` as a fresh dict (default ``{}``). ``algorithm`` and ``run_id`` refuse ``optimize_key``: the
    call runs DLS and sets its own ``run_id``. So do ``auto_normalize`` and ``recover_thin``: the first can insert a
    surface and the second writes MCE THIC cells, and either moves the indices the teardown holds."""
    if raw is _MISSING:
        return {}
    if not isinstance(raw, dict):
        raise _Refuse(_PARAM, "optimize_key", "optimize must be an object of optimize params")
    for key in raw:
        if _oc._base_token(key) in ("algorithm", "run_id", "auto_normalize", "recover_thin"):
            raise _Refuse(_PARAM, "optimize_key", "optimize.%s cannot be passed in this mode: the call sets "
                          "algorithm and run_id itself, and auto_normalize and recover_thin can insert a surface or "
                          "write the configuration table under the thermal model" % _oc._base_token(key))
    return dict(raw)


def _housing(p, ctx=None, refocused=False):
    """The ``housing`` block; the write set is known only once the gate has placed it. ``refocused`` is the optimize
    mode's refocus='per_temperature' SUCCESS (a focus_table is in the result); a failure envelope never sets it."""
    air = ctx.get("air") if ctx else None
    overrides = {str(k): v for k, v in sorted(p["overrides"].items())}
    out = {"tce": p["tce"], "unit": _UNIT, "source": p["source"], "overrides": overrides}
    surfaces = _REFUSE_SURFACES if air is None else air
    over = "; overrides %s" % (overrides,) if overrides else ""
    glass_gap = air is not None and ctx["img"] - 1 not in air          # the image gap is a glass surface: not in the write set
    plane = ("the image plane is refocused per temperature and given in focus_table" if refocused
             else ("the image gap (surface %d) is glass, so its thickness follows that glass's own TCE and its index the "
                   "glass's dn/dT, not the housing: the image plane stays on the glass's back face (no refocus)"
                   % (ctx["img"] - 1)) if glass_gap
             else "the image plane rides on the housing (no refocus) (each gap at its rim; detector on the same housing)")
    out["statement"] = ("Housing TCE %se-6 /K (%s) on air surfaces %s%s; %s; stated for this read only, not stored "
                        "in the design." % (repr(p["tce"]), p["source"], surfaces, over, plane))
    if air is not None:
        out["surfaces"] = list(air)
        out["tce_as_found_nonzero"] = [{"surface": i, "tce": ctx["tce_found"][i]}
                                       for i in air if ctx["tce_found"][i] != 0.0]
    return out


# --------------------------------------------------------------------------- #
# step 1: the gate (reads only, on the design)
# --------------------------------------------------------------------------- #
def _tok(value):
    return _oc._base_token("" if value is None else value).strip()


def _unreadable(what, exc):
    return _Refuse(_UNREADABLE, "gate", "the %s could not be read (%s)" % (what, safe_exc(exc, repr_form=True)))


def _gate(system, p, ctx):
    """Fill ``ctx`` read by read; the first refusal raises. A transport loss is re-raised."""
    try:
        _gate_reads(system, p, ctx)
    except _Refuse:
        raise
    except Exception as exc:  # noqa: BLE001 -- a gate read that throws is unreadable; a loss travels
        _check(exc)
        raise _unreadable("lens", exc)


def _gate_reads(system, p, ctx):
    if _tok(system.Mode).lower() != "sequential":
        raise _Refuse(_UNSUPPORTED, "non_sequential", "the system is not in sequential mode")
    mce = system.MCE
    configs = int(mce.NumberOfConfigurations)
    if configs != 1:
        raise _Refuse(_MULTI, "configs", "the lens has %d configurations; thermal reads one" % configs)
    for r in range(1, int(mce.NumberOfOperands) + 1):
        kind = _mce_type(mce.GetOperandAt(r))
        if kind != "MOFF":
            raise _Refuse(_MULTI, "mce_row", "multi-configuration row %d is %s; only MOFF rows are admitted" % (r, kind))
    rows = int(mce.NumberOfOperands)
    if p["mode"] == "optimize" and rows > 1:          # the teardown collapses the editor to one row, so extra rows would be lost
        raise _Refuse(_MULTI, "mce_rows", "the multi-configuration editor has %d rows; optimize needs one (delete the "
                      "blank rows first)" % rows)
    afocal = system.SystemData.Aperture.AFocalImageSpace
    if not isinstance(afocal, bool):
        raise _Refuse(_UNREADABLE, "gate", "AFocalImageSpace did not read as a boolean (%r)" % (afocal,))
    if afocal:
        raise _Refuse(_UNSUPPORTED, "afocal", "the image space is afocal")
    lde = system.LDE
    n = int(lde.NumberOfSurfaces)
    if n < 3:
        raise _Refuse(_UNREADABLE, "gate", "the lens has %d surfaces; an air gap needs at least 3" % n)
    for s in range(0, n):
        kind = _tok(lde.GetSurfaceAt(s).Type)
        if kind == "CoordinateBreak":
            raise _Refuse(_UNSUPPORTED, "coordinate_break", "surface %d is a coordinate break" % s)
        if kind not in _ALLOWED_TYPES:
            raise _Refuse(_SURFACE_TYPE, None, "surface %d is %s; only Standard and Even Asphere are read" % (s, kind))
    if _tok(lde.GetSurfaceAt(0).Material):
        raise _Refuse(_UNSUPPORTED, "object_medium", "the object surface (surface 0) carries a material; an object in "
                      "glass is not read")
    air, glass = [], []
    for s in range(1, n - 1):
        row = lde.GetSurfaceAt(s)
        material = _tok(row.Material)
        if not material:
            air.append(s)
            continue
        if _geom._is_mirror(material):
            raise _Refuse(_UNSUPPORTED, "mirror", "surface %d is a mirror" % s)
        solve = _oc._base_token(row.MaterialCell.GetSolveData().Type)
        if solve == "MaterialModel":
            raise _Refuse(_GLASS_DATA, "model_glass", "surface %d is a model glass; it has no thermal data" % s)
        if solve not in ("Fixed", "MaterialSubstitute"):
            raise _Refuse(_GLASS_DATA, "material_solve", "surface %d's glass is under a %s solve" % (s, solve))
        glass.append((s, material))
    found = {}
    for s in air:
        found[s] = float(lde.GetSurfaceAt(s).TCE)
        if not math.isfinite(found[s]):
            raise _Refuse(_UNREADABLE, "gate", "surface %d's TCE reads %r" % (s, found[s]))
    fields = system.SystemData.Fields
    count = int(fields.NumberOfFields)
    if count < 1:
        raise _Refuse(_UNREADABLE, "gate", "the lens has no field")
    ys = []
    for k in range(1, count + 1):
        point = fields.GetField(k)
        x, y = float(point.X), float(point.Y)
        if not (math.isfinite(x) and math.isfinite(y)):
            raise _Refuse(_UNREADABLE, "gate", "field %d reads (%r, %r)" % (k, x, y))
        if x != 0.0:
            raise _Refuse(_UNSUPPORTED, "field_x", "field %d has X = %r; only fields on the Y axis are read" % (k, x))
        ys.append(y)
    top = max(abs(y) for y in ys)
    waves = system.SystemData.Wavelengths
    primary = [i for i in range(1, int(waves.NumberOfWavelengths) + 1) if bool(waves.GetWavelength(i).IsPrimary)]
    if len(primary) != 1:
        raise _Refuse(_UNREADABLE, "gate", "the wavelength table has %d primary rows; exactly one is needed" % len(primary))
    env = system.SystemData.Environment
    env0 = {"adjust": bool(env.AdjustIndexToEnvironment), "temperature": float(env.Temperature),
            "pressure": float(env.Pressure)}
    if not (math.isfinite(env0["temperature"]) and math.isfinite(env0["pressure"])):
        raise _Refuse(_UNREADABLE, "gate", "the environment reads %r" % (env0,))
    ctx.update({"n": n, "img": n - 1, "air": air, "glass": glass, "prim": primary[0],
                "fields": [(k + 1, y, (y / top) if top > 0.0 else 0.0) for k, y in enumerate(ys)],
                "env0": env0, "units": _ac._lens_units_string(system), "tce_found": found})
    for surface in sorted(p["overrides"]):
        if surface not in air:
            raise _Refuse(_PARAM, "override_surface",
                          "tce_override names surface %d, which is not an air surface of this lens (air: %s)"
                          % (surface, air))


def _mce_type(row):
    return _tail(row.Type)


# --------------------------------------------------------------------------- #
# step 2 and 5: the as-found record and the proof
# --------------------------------------------------------------------------- #
_MECH_COLUMN = "MechanicalSemiDiameter"


def _mech_cell(system, surface):
    """The mechanical semi-diameter cell of ``surface`` (the ``SurfaceColumn.MechanicalSemiDiameter`` column).
    Re-fetches row and cell; raises on an absent column."""
    from ..enums import _resolve_enum
    col = _resolve_enum(_sc.surface_column_enum(system), _MECH_COLUMN)
    return system.LDE.GetSurfaceAt(surface).GetSurfaceCell(col)


def _mech_read(system, surface):
    """``(solve type name, value)`` of the mechanical semi-diameter cell. ONE reader for the as-found record, the
    teardown's read-back and the proof. An unreadable type RAISES (a ``None`` before and after would read as unchanged)."""
    cell = _mech_cell(system, surface)
    kind = _sc.read_solve_type(cell)
    if kind is None:
        raise RuntimeError("surface %d: the mechanical semi-diameter solve type is unreadable" % surface)
    return kind, float(cell.DoubleValue)


def _extras(system):
    out = {}
    lde = system.LDE
    for i in range(int(lde.NumberOfSurfaces)):
        out["x.s%d.TCE" % i] = float(lde.GetSurfaceAt(i).TCE)
        out["x.s%d.mech_semi.solve" % i], out["x.s%d.mech_semi.value" % i] = _mech_read(system, i)
    env = system.SystemData.Environment
    out["x.env"] = (bool(env.AdjustIndexToEnvironment), float(env.Temperature), float(env.Pressure))
    mce = system.MCE
    out["x.mce"] = (int(mce.NumberOfConfigurations), int(mce.CurrentConfiguration),
                    tuple(_mce_type(mce.GetOperandAt(r)) for r in range(1, int(mce.NumberOfOperands) + 1)))
    out["x.file"] = str(system.SystemFile)
    return out


def _record(system):
    state = _ls.read_state(system, allow_no_variables=True)
    state.update(_extras(system))
    return state


def _as_found(system):
    try:
        return _record(system)
    except Exception as exc:  # noqa: BLE001 -- the as-found record failed; a loss travels
        loss = _loss_of(exc, system)
        if loss is not None:
            raise loss
        raise _Refuse(_UNREADABLE, "record", "the lens as found could not be recorded (%s)" % safe_exc(exc, repr_form=True))


def _prove(session, before):
    """``(untouched, differences, lost_exception)`` from a FRESH read of ``session.system``. Never raises an Exception."""
    system = None
    try:
        system = session.system
        diffs = _ls.diff(before, _record(system))
        return (not diffs), diffs, None
    except Exception as exc:  # noqa: BLE001 -- unprovable, or a transport loss for the caller to re-raise
        loss = _loss_of(exc, system) if system is not None else _loss(exc)
        if loss is not None:
            return None, [], loss
        return None, [("proof", "<as found>", safe_exc(exc, repr_form=True))], None


# --------------------------------------------------------------------------- #
# reads (shared by the design nominal read and the copy)
# --------------------------------------------------------------------------- #
def _read(system, code, slots):
    raw, suspicious = _mc.read_operand_slots(system, code, slots)
    if suspicious:
        return None
    return float(raw)


def _efl(system, prim):
    return _read(system, "EFFL", {3: ("Wave", prim)})


def _ray(system, surface, prim):
    return _read(system, "PARY", {2: ("Surf", surface), 3: ("Wave", prim), 4: ("Hx", 0), 5: ("Hy", 0),
                                  6: ("Px", 0), 7: ("Py", 1)})


def _rms(system, hy):
    return _read(system, "RWCE", _am._rwce_slots(_RING, 0, 0.0, hy))


def _nominal(system, ctx):
    try:
        efl = _efl(system, ctx["prim"])
        rms = [_rms(system, hy) for (_k, _y, hy) in ctx["fields"]]
    except Exception as exc:  # noqa: BLE001 -- a nominal read that throws; a loss travels
        _check(exc)
        raise _Refuse(_UNREADABLE, "nominal", "the nominal EFL and RMS could not be read (%s)" % safe_exc(exc, repr_form=True))
    if efl is None or any(v is None for v in rms):
        raise _Refuse(_UNREADABLE, "nominal", "the nominal EFL or RMS read a missing or non-finite value")
    return {"efl": efl, "rms": rms}


# --------------------------------------------------------------------------- #
# step 4: the copy run
# --------------------------------------------------------------------------- #
def _sample(fn):
    """One sample: ``(value or None, hole_reason or None)``. A transport loss is re-raised."""
    try:
        value = fn()
    except Exception as exc:  # noqa: BLE001 -- a sample that throws is a recorded hole
        _check(exc)
        return None, "read fault (%s)" % safe_exc(exc, repr_form=True)
    return (value, None) if value is not None else (None, "non-finite or suspicious read")


def _defocus(copy, ctx):
    """``(defocus, None)`` or ``(None, reason)``; + is the focus behind the plane."""
    img = ctx["img"]
    try:
        y = _ray(copy, img, ctx["prim"])
        y0 = _ray(copy, img - 1, ctx["prim"])
        gap = float(copy.LDE.GetSurfaceAt(img - 1).Thickness)
    except Exception as exc:  # noqa: BLE001 -- a focus that cannot be read says so; a loss travels
        _check(exc)
        return None, "unreadable"
    if y is None or y0 is None or not math.isfinite(gap):
        return None, "unreadable"
    if gap == 0.0:
        return None, "zero_gap"
    if y == y0:
        return None, "collimated"
    return -y * gap / (y - y0), None


def _row(copy, c, ctx):
    env = copy.SystemData.Environment
    row = {"config": c, "unread": False, "holes": []}
    for key, fn in (("t_c", lambda: float(env.Temperature)), ("pressure_atm", lambda: float(env.Pressure)),
                    ("flag", lambda: bool(env.AdjustIndexToEnvironment))):
        row[key] = _sample(fn)[0]
    row["efl"], why = _sample(lambda: _efl(copy, ctx["prim"]))
    if why:
        row["holes"].append({"config": c, "field": None, "sample": "efl"})
    row["defocus"], row["focus_reason"] = _defocus(copy, ctx)
    row["rms_wavefront"] = []
    for (k, _y, hy) in ctx["fields"]:
        value, why = _sample(lambda hy=hy: _rms(copy, hy))
        row["rms_wavefront"].append(value)
        if why:
            row["holes"].append({"config": c, "field": k, "sample": "rms_wavefront"})
    return row


def _unread_row(c, ctx):
    holes = [{"config": c, "field": None, "sample": "efl"}]
    holes += [{"config": c, "field": k, "sample": "rms_wavefront"} for (k, _y, _hy) in ctx["fields"]]
    return {"config": c, "unread": True, "t_c": None, "pressure_atm": None, "flag": None, "efl": None,
            "defocus": None, "focus_reason": "unreadable", "rms_wavefront": [None] * len(ctx["fields"]),
            "holes": holes}


def _td_missing(copy, ctx, rows):
    """``(listed or None, reason or None)``: a vacuum-index response test on the copy (spec 5.7)."""
    try:
        nominal = ctx["env0"]["temperature"]
        temps = [r["t_c"] for r in rows]
        if len(temps) < 2 or any(t is None for t in temps):
            return None, "read_fault"
        far = max(range(len(temps)), key=lambda i: (abs(temps[i] - nominal), -i)) + 1
        if abs(temps[far - 1] - nominal) < _TD_MIN_DT:
            return None, "range_too_narrow"
        mce = copy.MCE
        pres = None
        for r in range(1, int(mce.NumberOfOperands) + 1):
            if _mce_type(mce.GetOperandAt(r)) == "PRES":
                pres = mce.GetOperandAt(r)
                break
        if pres is None:
            return None, "pres_row_missing"
        for c in (1, far):
            pres.GetOperandCell(c).DoubleValue = 0.0
            if float(pres.GetOperandCell(c).DoubleValue) != 0.0:
                return None, "pressure_not_zero"
        values = {}
        for c in (1, far):
            mce.SetCurrentConfiguration(c)
            copy.UpdateStatus()
            if int(mce.CurrentConfiguration) != c:
                return None, "switch_unverified"
            if not abs(float(copy.SystemData.Environment.Temperature) - temps[c - 1]) <= _TEMP_TOL:
                return None, "switch_unverified"
            for (s, _name) in ctx["glass"]:
                v = _read(copy, "INDX", {2: ("Surf", s), 3: ("Wave", ctx["prim"])})
                if v is None:
                    return None, "read_fault"
                values.setdefault(s, []).append(v)
        return [{"surface": s, "glass": name} for (s, name) in ctx["glass"]
                if abs(values[s][0] - values[s][1]) <= _TD_REL * abs(values[s][0])], None
    except Exception as exc:  # noqa: BLE001 -- never fails the call; a loss travels
        _check(exc)
        return None, "read_fault"


def _tail(value):
    return _oc._base_token(value).split(".")[-1]


def _gap_row(copy, ctx):
    """The MCE row number of the THIC row on the image gap (surface img - 1), else ``None``."""
    mce = copy.MCE
    for r in range(1, int(mce.NumberOfOperands) + 1):
        row = mce.GetOperandAt(r)
        if _mce_type(row) == "THIC" and int(row.Param1) == ctx["img"] - 1:
            return r
    return None


def _gap_cell(copy, r, c):
    """A fresh handle on config ``c``'s image-gap cell: never held across a write."""
    return copy.MCE.GetOperandAt(r).GetOperandCell(c)


def _write_gap(copy, r, c, value):
    """Write config ``c``'s MCE gap cell (never the LDE), update, read it back; the read-back value."""
    try:
        _gap_cell(copy, r, c).DoubleValue = float(value)
        copy.UpdateStatus()
        back = float(_gap_cell(copy, r, c).DoubleValue)
    except Exception as exc:  # noqa: BLE001 -- a write that throws; a loss travels
        _check(exc)
        raise _incomplete("refocus_write", "the image-gap cell of configuration %d could not be written (%s)"
                          % (c, safe_exc(exc, repr_form=True)))
    if not abs(back - float(value)) <= _CELL_TOL:
        raise _incomplete("refocus_write", "the image-gap cell of configuration %d reads %r after writing %r"
                          % (c, back, value))
    return back


def _freeze(copy, r, n):
    """Configs 2..n: the gap cell holds a ThermalPickup after the build, so make it Fixed at its own value."""
    for c in range(2, n + 1):
        try:
            before = float(_gap_cell(copy, r, c).DoubleValue)
            _gap_cell(copy, r, c).MakeSolveFixed()
            copy.UpdateStatus()
            cell = _gap_cell(copy, r, c)
            after, solve = float(cell.DoubleValue), _tail(cell.Solve)
        except Exception as exc:  # noqa: BLE001 -- a freeze that throws; a loss travels
            _check(exc)
            raise _incomplete("refocus_freeze", "the image-gap cell of configuration %d could not be made Fixed (%s)"
                              % (c, safe_exc(exc, repr_form=True)))
        if solve != "Fixed" or not abs(after - before) <= _CELL_TOL:
            raise _incomplete("refocus_freeze", "the image-gap cell of configuration %d reads %s, %r after the "
                              "freeze (was %r)" % (c, solve, after, before))


def _field_weights(copy, ctx):
    try:
        w = [float(copy.SystemData.Fields.GetField(k).Weight) for (k, _y, _hy) in ctx["fields"]]
    except Exception as exc:  # noqa: BLE001 -- a weight that cannot be read; a loss travels
        _check(exc)
        raise _incomplete("refocus_weights", "the field weights could not be read (%s)" % safe_exc(exc, repr_form=True))
    if not all(math.isfinite(x) and x >= 0.0 for x in w) or not sum(w) > 0.0:
        raise _incomplete("refocus_weights", "the field weights read %r; a positive sum is needed" % (w,))
    return w


class _SearchFault(Exception):
    """A read or a write inside the best_rms search failed: the configuration's search is a hole."""


def _golden(f, lo, hi, tol):
    """Golden-section minimum of ``f`` on ``[lo, hi]``: the abscissa."""
    gr = (math.sqrt(5.0) - 1.0) / 2.0
    a, b = lo, hi
    c, d = b - gr * (b - a), a + gr * (b - a)
    fc, fd = f(c), f(d)
    while (b - a) > tol:
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - gr * (b - a)
            fc = f(c)
        else:
            a, c, fc = c, d, fd
            d = a + gr * (b - a)
            fd = f(d)
    return 0.5 * (a + b)


def _refocus(copy, p, ctx, run, rows):
    """Step 4b: the image gap moved on the copy, config by config. Outcomes are RECORDED (``row["refocus"]``, holes,
    ``run["refocus_fail"]``), never raised, so every fixed-plane refusal in ``_table`` still comes first."""
    run["refocus_fail"] = None
    if any(r["unread"] or r["holes"] for r in rows):
        return                                        # the table refuses these before anything else
    if any(r["defocus"] is None for r in rows):
        run["refocus_fail"] = _incomplete("refocus_defocus", "a fixed-plane defocus did not read; the refocus has no "
                                          "paraxial plane")
        return
    try:
        _refocus_run(copy, p, ctx, rows)
    except _Refuse as r:
        run["refocus_fail"] = r


def _refocus_run(copy, p, ctx, rows):
    n = len(rows)
    if n != int(copy.MCE.NumberOfConfigurations):
        raise _incomplete("configs", "the engine holds %d configurations; %d were read" % (
            int(copy.MCE.NumberOfConfigurations), n))
    gap = _gap_row(copy, ctx)
    if gap is None:
        raise _incomplete("refocus_gap_row", "the multi-configuration editor has no THIC row on the image gap "
                          "(surface %d)" % (ctx["img"] - 1))
    half, tol = _GS_HALF, _GS_TOL
    if p["refocus"] == "best_rms":                    # the window and the tolerance are mm; the cell is in lens units
        mm = _MM_PER_UNIT.get(ctx["units"])
        if mm is None:
            raise _incomplete("refocus_units", "the lens unit %r has no known size in mm; the best_rms window and "
                              "tolerance cannot be set" % (ctx["units"],))
        half, tol = _GS_HALF / mm, _GS_TOL / mm
    weights = _field_weights(copy, ctx)
    _freeze(copy, gap, n)
    try:
        housing = [float(_gap_cell(copy, gap, c).DoubleValue) for c in range(1, n + 1)]
    except Exception as exc:  # noqa: BLE001 -- a housing gap that cannot be read; a loss travels
        _check(exc)
        raise _incomplete("refocus_write", "the housing image gaps could not be read (%s)" % safe_exc(exc, repr_form=True))
    base = rows[0]["defocus"]
    for c in range(1, n + 1):
        row = rows[c - 1]
        try:
            copy.MCE.SetCurrentConfiguration(c)
            copy.UpdateStatus()
            switched = int(copy.MCE.CurrentConfiguration) == c
        except Exception as exc:  # noqa: BLE001 -- a switch that throws; a loss travels
            _check(exc)
            raise _incomplete("refocus_config", "configuration %d could not be selected (%s)" % (
                c, safe_exc(exc, repr_form=True)))
        if not switched:
            raise _incomplete("refocus_config", "configuration %d was not selected" % c)
        paraxial = housing[c - 1] + (row["defocus"] - base)
        edge = None
        if p["refocus"] == "paraxial":
            plane = paraxial
        else:
            lo, hi = paraxial - half, paraxial + half

            def merit(g, c=c):
                try:
                    _write_gap(copy, gap, c, g)
                    vals = [_rms(copy, hy) for (_k, _y, hy) in ctx["fields"]]
                except _Refuse as r:
                    raise _SearchFault(r.message)
                except Exception as exc:  # noqa: BLE001 -- a read inside the search that throws; a loss travels
                    _check(exc)
                    raise _SearchFault(safe_exc(exc, repr_form=True))
                if any(v is None for v in vals):
                    raise _SearchFault("a non-finite or suspicious read")
                return sum(w * v for w, v in zip(weights, vals)) / sum(weights)

            try:
                plane = _golden(merit, lo, hi, tol)
            except _SearchFault:
                row["holes"].append({"config": c, "field": None, "sample": "refocus_search"})
                row["refocus"] = {"gap_delta": None, "defocus": None, "rms": [None] * len(ctx["fields"]), "edge": None}
                continue
            edge = min(plane - lo, hi - plane) <= 10.0 * tol
        back = _write_gap(copy, gap, c, plane)
        defocus, _why = _defocus(copy, ctx)
        got = {"gap_delta": back - housing[c - 1], "defocus": defocus, "rms": [], "edge": edge}
        if defocus is None:
            row["holes"].append({"config": c, "field": None, "sample": "defocus_refocused"})
        for (k, _y, hy) in ctx["fields"]:
            value, why = _sample(lambda hy=hy: _rms(copy, hy))
            got["rms"].append(value)
            if why:
                row["holes"].append({"config": c, "field": k, "sample": "rms_wavefront_refocused"})
        row["refocus"] = got


def _close(copy, run):
    """Close the copy without saving; a throw or a falsy return is recorded, never retried."""
    try:
        closed = copy.Close(False)
    except Exception as exc:  # noqa: BLE001 -- a close that throws leaves the copy open; a loss is re-raised later
        run["close_failed"] = True
        run["lost"] = _loss(exc)
        return
    if not closed:
        run["close_failed"] = True


def _run_on_copy(system, p, ctx, run):
    try:
        copy = system.CopySystem()
    except Exception as exc:  # noqa: BLE001 -- no copy exists; a loss travels
        _check(exc)
        raise _Refuse(_FAILED, "copy_failed", "CopySystem failed (%s)" % safe_exc(exc, repr_form=True))
    if copy is None:
        raise _Refuse(_FAILED, "copy_failed", "CopySystem returned no system")
    try:
        _on_copy(copy, p, ctx, run)
    finally:
        _close(copy, run)


def _write_thermal(system, p, ctx):
    """The flag, the TCE writes with read-back, and ``RunTool_MakeThermal(1, steps, t_min, t_max, False)`` on
    ``system``: a copy for ``analyze`` (``_on_copy``), the live lens for ``optimize``. One build path."""
    try:
        system.SystemData.Environment.AdjustIndexToEnvironment = True
        for i in ctx["air"]:
            wanted = p["overrides"].get(i, p["tce"])
            row = system.LDE.GetSurfaceAt(i)
            row.TCE = wanted
            if float(row.TCE) != wanted:
                raise _Refuse(_FAILED, "write_failed", "surface %d's TCE did not read back as written" % i)
    except _Refuse:
        raise
    except Exception as exc:  # noqa: BLE001 -- a write that throws; a loss travels
        _check(exc)
        raise _Refuse(_FAILED, "write_failed", "a flag or TCE write failed (%s)" % safe_exc(exc, repr_form=True))
    try:
        system.MCE.RunTool_MakeThermal(1, int(p["steps"]), float(p["t_min"]), float(p["t_max"]), False)
    except Exception as exc:  # noqa: BLE001 -- the thermal build threw; a loss travels
        _check(exc)
        raise _Refuse(_FAILED, "make_thermal_failed", "RunTool_MakeThermal failed (%s)" % safe_exc(exc, repr_form=True))


def _gap_pickups(copy, ctx):
    """The image-gap MCE cell of every configuration of the fresh build, config 1 first (``run["gap_pickup"]`` asks
    for it: the optimize mode's refocus='per_temperature' housing reference). A fault is ``thermal_failed`` /
    ``refocus_table``; a transport loss travels."""
    try:
        r = _gap_row(copy, ctx)
        if r is None:
            raise _Refuse(_FAILED, "refocus_table", "the fresh build has no THIC row on the image gap (surface %d)"
                          % (ctx["img"] - 1))
        n = int(copy.MCE.NumberOfConfigurations)
        values = [float(_gap_cell(copy, r, c).DoubleValue) for c in range(1, n + 1)]
    except _Refuse:
        raise
    except Exception as exc:  # noqa: BLE001 -- a read that throws; a loss travels
        _check(exc)
        raise _Refuse(_FAILED, "refocus_table", "the fresh build's image-gap cells could not be read (%s)"
                      % safe_exc(exc, repr_form=True))
    if not all(math.isfinite(v) for v in values):
        raise _Refuse(_FAILED, "refocus_table", "the fresh build's image-gap cells read %r" % (values,))
    return values


def _on_copy(copy, p, ctx, run):
    _write_thermal(copy, p, ctx)
    if run.get("gap_pickup"):
        run["pickups"] = _gap_pickups(copy, ctx)
    rows = run["rows"] = []
    for c in range(1, int(copy.MCE.NumberOfConfigurations) + 1):
        try:
            copy.MCE.SetCurrentConfiguration(c)
            copy.UpdateStatus()
            rows.append(_row(copy, c, ctx))
        except Exception as exc:  # noqa: BLE001 -- every sample of this configuration is a hole; a loss travels
            _check(exc)
            rows.append(_unread_row(c, ctx))
    if p["refocus"] != "none":
        _refocus(copy, p, ctx, run, rows)             # before _td_missing: that zeroes the pressure cells
    run["td"] = _td_missing(copy, ctx, rows)


# --------------------------------------------------------------------------- #
# step 6: the table (pure)
# --------------------------------------------------------------------------- #
def _incomplete(reason, message, **extra):
    return _Refuse(_INCOMPLETE, reason, message, extra)


def _table(rows, ctx, p, nominal):
    steps = p["steps"]
    if len(rows) != steps + 1:
        raise _incomplete("configs", "the engine built %d configurations; %d were expected" % (len(rows), steps + 1))
    grid = [ctx["env0"]["temperature"]] + [
        p["t_min"] + k * (p["t_max"] - p["t_min"]) / (steps - 1) for k in range(steps)]
    for row, want in zip(rows, grid):
        if not row["unread"] and not (row["t_c"] is not None and abs(row["t_c"] - want) <= _TEMP_TOL):
            raise _incomplete("temperature", "configuration %d reads %r C; the expected grid has %r" % (
                row["config"], row["t_c"], want))
    for row in rows:
        if not row["unread"] and row["flag"] is not True:
            raise _incomplete("flag", "configuration %d does not carry the index adjustment to the environment" % row["config"])
    missing = [h for row in rows for h in row["holes"]]
    if missing:
        first = missing[0]
        where = "configuration %d" % first["config"] + ("" if first["field"] is None else ", field %d" % first["field"])
        raise _incomplete("sample", "a %s sample is missing at %s (%d missing in all); no verdict is given" % (
            first["sample"], where, len(missing)), missing=missing)
    for row in rows:
        if row["pressure_atm"] is None:                   # a read that faulted is a missing sample, not a measured mismatch
            raise _incomplete("pressure", "configuration %d: the pressure could not be read" % row["config"])
        if row["pressure_atm"] != ctx["env0"]["pressure"]:
            raise _Refuse(_PRESSURE, None, "configuration %d reads pressure %r; the lens as found is %r" % (
                row["config"], row["pressure_atm"], ctx["env0"]["pressure"]))
    base = rows[0]["defocus"]
    out_rows, reason = [], None
    for row in rows:
        shift = None if base is None or row["defocus"] is None else row["defocus"] - base
        entry = {"config": row["config"], "t_c": row["t_c"], "pressure_atm": row["pressure_atm"],
                 "efl": row["efl"], "defocus": row["defocus"], "focus_shift": shift,
                 "rms_wavefront": list(row["rms_wavefront"]), "worst_rms": max(row["rms_wavefront"])}
        if row["defocus"] is None:
            entry["focus_unreadable"] = row["focus_reason"]
        if shift is None and reason is None:
            reason = row["focus_reason"] if row["defocus"] is None else rows[0]["focus_reason"]
        out_rows.append(entry)
    best = None
    for row in out_rows:
        for k, v in enumerate(row["rms_wavefront"], 1):
            if best is None or v > best[0]:
                best = (v, row["t_c"], k)
    worst = {"t_c": best[1], "field": best[2], "rms_wavefront": best[0]}
    shifts = [r["focus_shift"] for r in out_rows]
    if any(s is None for s in shifts):
        worst["focus_shift_abs_max"], worst["focus_shift_reason"] = None, reason
    else:
        worst["focus_shift_abs_max"] = max(abs(s) for s in shifts)
    diff = max(abs(a - b) for a, b in zip(out_rows[0]["rms_wavefront"], nominal["rms"]))
    close = abs(rows[0]["efl"] - nominal["efl"]) <= 1e-12 * abs(nominal["efl"]) and diff <= 1e-9
    table = {"rows": out_rows, "worst": worst,
             "nominal_check": {"ok": close, "efl_as_found": nominal["efl"], "efl_cfg1": rows[0]["efl"],
                               "rms_max_abs_diff": diff}}
    method = p.get("refocus", "none")
    if method != "none" and all("refocus" in row for row in rows):
        for entry, row in zip(out_rows, rows):
            got = row["refocus"]
            entry["refocus_gap_delta"] = got["gap_delta"]
            entry["defocus_refocused"] = got["defocus"]
            entry["rms_wavefront_refocused"] = list(got["rms"])
            if method == "best_rms":
                entry["refocus_at_window_edge"] = got["edge"]
        worst["rms_wavefront_refocused"] = max(v for row in rows for v in row["refocus"]["rms"])
        deltas = [row["refocus"]["gap_delta"] for row in rows]
        mm = _MM_PER_UNIT.get(ctx["units"])
        table["refocus"] = {"method": method, "metric": _REFOCUS_METRIC,
                            "travel_mm": None if mm is None else (max(deltas) - min(deltas)) * mm}
        if mm is None:
            table["refocus"]["travel_note"] = ("the lens unit %r has no known size in mm; the travel could not be "
                                               "stated in mm" % (ctx["units"],))
    return table


# --------------------------------------------------------------------------- #
# step 7: the envelope
# --------------------------------------------------------------------------- #
def _failure(r, p, ctx, untouched=None, with_proof=False, **extra):
    message = r.message
    if extra.get("close_failed"):
        message += "; the working copy did not close: call release_engine to clear it"
    env = _ac.error_envelope(_TOOL, r.family, message, **r.extra)
    if r.reason is not None:
        env["reason"] = r.reason
    if p is not None:
        env["housing"] = _housing(p, ctx)
    if with_proof:
        env["design_untouched"] = untouched
    env.update(extra)
    return env


def _call(session, params):
    try:
        p = _params(params)
    except _Refuse as r:
        env = _failure(r, None, None)
        if isinstance(params, dict) and params.get("mode") == "optimize":
            env["mode"] = "optimize"          # spec 4.2: a failure of the optimize mode always names it
        return env
    if p["mode"] == "optimize":
        from . import _thermal_merit      # imported here: _thermal_merit imports this module
        return _thermal_merit.run(session, p)
    ctx = {}
    try:
        try:
            system = session.system
        except Exception as exc:  # noqa: BLE001 -- an acquisition fault is unreadable; a loss travels
            _check(exc)
            raise _unreadable("session's lens", exc)
        _gate(system, p, ctx)
        before = _as_found(system)
    except _Refuse as r:
        return _failure(r, p, ctx)
    run = {"rows": None, "td": (None, None), "close_failed": False, "lost": None, "refocus_fail": None}
    fail, lost, nominal = None, None, None
    try:
        try:
            nominal = _nominal(system, ctx)
            _run_on_copy(system, p, ctx, run)
        except _Refuse as r:
            fail = r
        except Exception as exc:  # noqa: BLE001 -- any other fault; a loss travels after the proof
            lost = _loss(exc)
            if lost is None:
                fail = _Refuse(_FAILED, "fault", "thermal failed (%s)" % safe_exc(exc, repr_form=True))
    finally:
        untouched, diffs, proof_lost = _prove(session, before)
    lost = lost or run["lost"] or proof_lost
    if lost is not None:
        raise lost
    late = {"close_failed": True} if run["close_failed"] else {}
    if untouched is not True:
        if untouched is None:
            r = _Refuse(_CHANGED, "unprovable", "the design could not be re-read after the copy; it cannot be proven unchanged")
        else:
            r = _Refuse(_CHANGED, "changed", "the design differs from the lens as found after the copy run")
        return _failure(r, p, ctx, untouched, True, differences=[list(d) for d in diffs[:5]], **late)
    if fail is not None:
        return _failure(fail, p, ctx, True, True, **late)
    try:
        table = _table(run["rows"], ctx, p, nominal)
    except _Refuse as r:
        return _failure(r, p, ctx, True, True, **late)
    if run["refocus_fail"] is not None:
        return _failure(run["refocus_fail"], p, ctx, True, True, **late)
    if run["close_failed"]:
        return _failure(_Refuse(_FAILED, "copy_not_closed",
                                "the working copy did not close; call release_engine to clear it"), p, ctx, True, True)
    listed, why = run["td"]
    env = {"ok": True, "tool": _TOOL, "housing": _housing(p, ctx),
           "units": {"length": ctx["units"], "temperature": "C", "rms_wavefront": "waves",
                     "rms_convention": _RMS_CONVENTION},
           "nominal_c": ctx["env0"]["temperature"], "range_c": [p["t_min"], p["t_max"]], "steps": p["steps"]}
    env.update(table)
    env["glass_td_missing"] = listed
    if why is not None:
        env["glass_td_reason"] = why
    env["design_untouched"] = True
    return env


def thermal(session, params):
    """Analyse the loaded lens over a temperature range on a copy; leaves the design as found; NEVER raises
    an expected failure (a transport loss is re-raised for dispatch)."""
    try:
        return _call(session, params)
    except Exception as exc:  # noqa: BLE001 -- never-raise backstop; a loss travels
        _check(exc)
        env = _ac.error_envelope(_TOOL, _FAILED, "thermal failed (%s)" % safe_exc(exc, repr_form=True),
                                 reason="fault")
        if isinstance(params, dict) and params.get("mode") == "optimize":
            env.update(mode="optimize", restored=None, state_mutated=None,
                       recovery="the lens state is unproven: reload your saved candidate with load_design")
        elif isinstance(params, dict) and params.get("mode") == "analyze":
            env["design_untouched"] = None
        return env


TOOL_SPEC = ToolSpec(
    name="thermal",
    handler=thermal,
    required_params=("mode",),
    param_types={"mode": "string", "t_min": "number", "t_max": "number", "steps": "number",
                 "housing_tce": "number", "tce_override": "object", "merit": "object", "rows": "array",
                 "optimize": "object", "refocus": "string"},
    description=_DESCRIPTION,
)
