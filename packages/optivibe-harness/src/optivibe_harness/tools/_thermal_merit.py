"""tools/_thermal_merit.py -- ``thermal(mode='optimize')``: one transaction on the loaded lens.

PRIVATE: no ``TOOL_SPEC``; ``thermal._call`` reaches ``run`` for ``mode == 'optimize'``.

    1. gate, by reads only (``thermal._gate`` plus the grid, solve and variable checks);
    2. record the lens as found and save its merit to a native ``.MF`` (before the build: a save on a
       multi-config model inserts a configuration);
    3. build the thermal configurations on the live lens (``thermal._write_thermal``), then delete the column of any grid
       point at the as-found temperature (step 8b: configuration 1 already serves the nominal);
    4. put the radius, thickness and Even Asphere term variables on the config-1 MCE cells (route B);
    5. ``build_merit(span_configs=true)``, the caller's rows, one ``optimize`` (DLS);
    6. in a ``finally``: the teardown (``_teardown``), then the proof.

The forward half is steps 1 to 13; ``_teardown`` is T0 to T9, ``_prove`` and ``_classify`` the proof,
``_outcome`` / ``_result`` / ``_failure`` the envelopes. ``ok: true`` is returned only when the teardown
reports ``restored`` True with a proof, no failed step, no busy engine and no forward failure.

The hand-off ``st`` (the dict ``_teardown`` receives) holds, once ``run`` reaches the ``finally``:

    ``path``            the ``.MF`` path saved at step 7 (never unlinked by the forward half)
    ``boundary``        ``session._merit_wizard_boundary`` as step 6 found it, or ``_ABSENT``
    ``variables``       the as-found ``[(surface, cell)]`` (step 5), ``cell`` in ``radius`` / ``thickness`` /
                        ``asphere:<physical order>`` (an Even Asphere term, e.g. ``asphere:4`` is Par2)
    ``gap``             the image-gap surface index (``img - 1``) and ``gap_solve`` its thickness solve type (step 4)
    ``grid``            the expected ``[T0] + grid`` temperatures (step 3), less any grid point at T0
    ``drops``           the indexes, in the full ``steps``-point grid, of the points left out (step 3); config ``2 + index``
    ``nom_off``         the flag-off nominal read (step 6)
    ``write_started``   True once step 8 was entered (a flag or TCE may be written even if MakeThermal threw)
    ``temperatures_c``  per config, config 1 first (step 9), else absent
    ``nominal_check``   ``{ok, efl_as_found, efl_cfg1, rms_max_abs_diff}`` (step 10), else absent
    ``route``           ``{(surface, cell): mce_row}`` (step 11), else absent
    ``rows_added``      count of ``add_operand`` rows landed (step 12)
    ``optimize_entered`` True BEFORE the ``optimize`` handler is called (T0's stop-message match is tied to it)
    ``optimize``        ``optimize``'s WHOLE result, unfiltered (step 13), else absent
    ``run_id``          the ``thermal_<12 hex>`` id passed to ``optimize``
    ``fail``            the ``_Refuse`` that ended steps 8 to 13, else ``None`` (``fail.extra`` holds the inner
                        ``inner_family`` / ``inner_error`` when a handler refused)
    ``air``             the air surfaces the TCE column was written on (T3)
    ``raised``          a non-``_Refuse`` exception that ended steps 8 to 13, else ``None`` (a transport loss
                        is in ``lost`` and is re-raised after the teardown)

A transport loss is never swallowed: the teardown is attempted and the loss is re-raised.
"""
import math
import os
import re
import tempfile
import uuid

from .._io import safe_exc
from . import _asphere_cells as _ac
from . import _solve_cells as _sc
from . import _lens_state as _ls
from . import asphere_surface, mce_config, mce_reset, optimize_merit, optimize_merit_io, optimize_run, optimize_variable
from . import thermal as T
from . import variable_lifecycle

_GAP_POLICY = "variable"          # "fixed" is the other option
_MERIT_TOL = 1e-11                # .MF text round trip, 13 significant digits (C1 measured 4.85e-14)
_OTHER_TOL = 1e-12                # lines at about 1e-15 were seen
_RUN_PREFIX = "thermal_"
_ABSENT = object()
_ROUTE_KIND = {"radius": "CRVT", "thickness": "THIC"}     # the MCE row type each LDE variable cell moves to
_ASPH = "asphere:"                # the cell token of an Even Asphere term variable: "asphere:<physical order>"
_ASPH_VALUE_KEY = re.compile(r"^s(\d+)\.asphere\.a(\d+)$")     # ``_lens_state.read_state``'s key for a Par cell's value
_MERIT_NOTE = ("spanning merit over every config; not comparable with a nominal merit; "
               "judge with thermal(mode='analyze')")
_STOP_MARKERS = ("the run passed its time budget and did not stop",
                 "the run passed its time budget and the stop could not be confirmed")
#: The inner optimize envelope's structured unconfirmed-stop keys. Carried in a refusal's
#: ``extra`` for T0 only; ``_refusal`` drops them from the served envelope.
_STOP_KEYS = ("stop_confirmed", "stop_unconfirmed_reason")
_RECOVERY = "reload your saved candidate with load_design"
_RECOVERY_BUSY = "the optimiser may still be running: call release_engine, then reload your saved candidate with load_design"
_RECOVERY_BUSY_PRE = "the engine's tool slot is occupied: call release_engine, then call again"
_MERIT_KEY = re.compile(r"^m\d+\.")
_SURFACE_KEY = re.compile(r"^s(\d+)\.(Radius|Thickness|SemiDiameter)$")
_SEMI_SOLVE_KEY = re.compile(r"^s(\d+)\.semi_diameter\.solve$")
_MECH_SOLVE_KEY = re.compile(r"^x\.s(\d+)\.mech_semi\.solve$")
_MECH_VALUE_KEY = re.compile(r"^x\.s(\d+)\.mech_semi\.value$")
_WARNING = ("optimize's trail files under optimize.artifacts_dir are the multi-config thermal lens; "
            "keep this result with save_candidate")


# --------------------------------------------------------------------------- #
# the one seam every handler is reached through
# --------------------------------------------------------------------------- #
def _tool(fn, session, params, step):
    """Call a production handler. A raise or a result that is not ``ok: true`` is ``_Refuse(_FAILED, step, ...)``
    carrying the inner family and error (``inner_family`` / ``inner_error``). A transport loss travels."""
    name = getattr(fn, "__name__", "handler")
    try:
        res = fn(session, params)
    except Exception as exc:  # noqa: BLE001 -- set_variable and set_solve RAISE on refusal; a loss travels
        T._check(exc)
        text = safe_exc(exc, repr_form=True)
        raise T._Refuse(T._FAILED, step, "%s failed: %s" % (name, text),
                        {"inner_family": type(exc).__name__, "inner_error": text}) from exc
    if not isinstance(res, dict) or res.get("ok") is not True:
        family = res.get("error_family") if isinstance(res, dict) else None
        error = res.get("error") if isinstance(res, dict) else repr(res)
        extra = {"inner_family": family, "inner_error": error}
        if isinstance(res, dict):                      # the structured unconfirmed stop
            extra.update({k: res[k] for k in _STOP_KEYS if k in res})
        raise T._Refuse(T._FAILED, step, "%s refused: %s" % (name, error), extra)
    return res


# --------------------------------------------------------------------------- #
# Even Asphere term variables: a variable's cell token is "asphere:<physical order>", e.g. "asphere:4"
# --------------------------------------------------------------------------- #
def _asph_cell(term):
    return "%s%d" % (_ASPH, term)


def _asph_term(cell):
    """The physical order of an ``asphere:<n>`` cell token, else ``None`` (a radius or thickness cell)."""
    return int(cell[len(_ASPH):]) if isinstance(cell, str) and cell.startswith(_ASPH) else None


def _par_number(term):
    """The Par column number of an Even Asphere order: order 2 is Par1, 4 is Par2, 6 is Par3 (as probed)."""
    return term // 2


def _par_col(term):
    return "Par%d" % _par_number(term)


def _asphere_scan(system, lde, s):
    """The Variable Even Asphere terms of interior surface ``s`` as ``[(s, "asphere:<order>")]``, each Par cell's solve
    type read directly (the walk ``list_variables`` uses is not reused: the census is checked against THIS read). A
    surface that is not Even Asphere reads nothing. An unreadable Par solve refuses ``thermal_unreadable``; a Par cell
    under any solve but Fixed or Variable refuses ``thermal_unsupported`` / ``solve`` (the model cannot carry it)."""
    row = lde.GetSurfaceAt(s)
    if _ac.asphere_type_of(row) != "EvenAspheric":
        return []
    found = []
    for term in sorted(_ac.ORDER_TO_PARAM):
        kind = _sc.read_solve_type(_ac._cell_by_col(system, row, _par_col(term)))
        if kind is None:
            raise T._Refuse(T._UNREADABLE, "solve_scan", "surface %d's %s asphere term solve type could not be read"
                            % (s, _par_col(term)))
        if kind == "Variable":
            found.append((s, _asph_cell(term)))
        elif kind != "Fixed":                      # a pickup or other driving solve on a Par cell: the model cannot carry it
            raise T._Refuse(T._UNSUPPORTED, "solve", "surface %d's %s asphere term is under a %s solve; the thermal model "
                            "cannot carry it" % (s, _par_col(term), kind))
    return found


# --------------------------------------------------------------------------- #
# steps 3 to 5: reads only
# --------------------------------------------------------------------------- #
def _grid_points(p, steps):
    return [p["t_min"] + k * (p["t_max"] - p["t_min"]) / (steps - 1) for k in range(steps)]


def _grid_drops(p, ctx):
    """The indexes, in the full ``steps``-point grid, of every point at the as-found temperature. MakeThermal builds
    config ``2 + index`` for each; configuration 1 already serves the nominal, and a spanning merit over both would
    weight that temperature twice, so ``_forward`` deletes those columns."""
    nominal = ctx["env0"]["temperature"]
    return [i for i, point in enumerate(_grid_points(p, p["steps"])) if abs(point - nominal) <= T._TEMP_TOL]


def _grid_check(p, ctx):
    """The expected grid after config 1 (config 2 onward): ``steps`` points less any at the as-found temperature.
    Never refuses."""
    drops = set(_grid_drops(p, ctx))
    return [pt for i, pt in enumerate(_grid_points(p, p["steps"])) if i not in drops]


def _solve_scan(system, ctx):
    """``(variables, gap_solve)``. Reads the solve type of radius, thickness, conic and semi-diameter on every
    surface. A driving solve refuses ``thermal_unsupported`` / ``solve``, except ``MarginalRayHeight`` on the
    thickness of the surface before the image (the focus solve). An unreadable type refuses
    ``thermal_unreadable``. ``variables`` are the interior radius / thickness / conic cells and the Even Asphere
    Par cells that read Variable (``_variable_census`` checks them against ``list_variables``); ``gap_solve`` is the
    gap thickness's type."""
    gap = ctx["img"] - 1
    variables, gap_solve = [], None
    try:
        lde = system.LDE
        for s in range(ctx["n"]):
            for token in ("radius", "thickness", "conic", "semi_diameter"):
                kind = _sc.read_solve_type(_sc.solve_cell(system, lde, s, token))
                if kind is None:
                    raise T._Refuse(T._UNREADABLE, "solve_scan", "surface %d's %s solve type could not be read"
                                    % (s, token))
                focus = token == "thickness" and s == gap and kind == "MarginalRayHeight"
                if token == "thickness" and s == gap:
                    gap_solve = kind
                if _sc.is_driving(kind) and not focus:
                    raise T._Refuse(T._UNSUPPORTED, "solve", "surface %d's %s is under a %s solve; the thermal model "
                                    "cannot carry it" % (s, token, kind))
                if kind == "Variable" and token in ("radius", "thickness", "conic") and 1 <= s <= ctx["n"] - 2:
                    variables.append((s, token))
            if 1 <= s <= ctx["n"] - 2:
                variables.extend(_asphere_scan(system, lde, s))
    except T._Refuse:
        raise
    except Exception as exc:  # noqa: BLE001 -- a solve read that throws; a loss travels
        T._check(exc)
        raise T._Refuse(T._UNREADABLE, "solve_scan", "a solve type could not be read (%s)"
                        % safe_exc(exc, repr_form=True))
    return variables, gap_solve


def _even_term(item):
    """True for a ``list_variables`` asphere item that is an Even Asphere term: ``term`` an even order the Even
    Asphere carries and ``par`` the column that order lives in (order 4 is Par2). An Odd or Extended Asphere item
    never agrees (an Odd order n is Par n; an Extended term starts at Par15)."""
    term = item.get("term")
    return (isinstance(term, int) and not isinstance(term, bool) and term in _ac.ORDER_TO_PARAM
            and item.get("par") == _par_col(term))


def _variable_census(session, scan):
    """The optimiser variables of the lens as ``[(surface, cell)]`` (sorted). Zero refuses ``variable_none``;
    any that is not an LDE radius or thickness cell or an Even Asphere term (``cell`` ``asphere:<order>``) refuses
    ``variable_cell``; a census that disagrees with the solve scan (which reads the Par cells itself), or an
    incomplete enumeration, refuses ``thermal_unreadable``."""
    res = _tool(variable_lifecycle.list_variables, session, {}, "variables")
    items = res.get("variables")
    if not isinstance(items, list):
        raise T._Refuse(T._UNREADABLE, "variables", "list_variables returned no inventory")
    if res.get("enumeration_complete") is False:
        raise T._Refuse(T._UNREADABLE, "variables", "the variable inventory is incomplete (%s)"
                        % (res.get("enumeration_faults"),))
    if not items:
        raise T._Refuse(T._UNSUPPORTED, "variable_none", "the lens has no optimiser variable; there is nothing "
                        "to rest over the range")
    found = []
    for item in items:
        source, cell = item.get("source"), item.get("cell")
        if source == "asphere" and cell == "asphere" and _even_term(item):
            found.append((int(item["surface"]), _asph_cell(item["term"])))
            continue
        if source != "lde" or cell not in _ROUTE_KIND:
            raise T._Refuse(T._UNSUPPORTED, "variable_cell",
                            "a %s variable on %s is not an LDE radius or thickness cell or an Even Asphere term; "
                            "only those are carried"
                            % (source, item.get("surface") if source != "mce" else "row %s" % item.get("row")))
        found.append((int(item["surface"]), cell))
    if sorted(found) != sorted(scan):
        raise T._Refuse(T._UNREADABLE, "variables", "the variable inventory %s does not match the solve scan %s"
                        % (sorted(found), sorted(scan)))
    return sorted(found)


# --------------------------------------------------------------------------- #
# steps 9 to 11: reads on the live model, and route B
# --------------------------------------------------------------------------- #
def _drop_nominal_points(system, st):
    """Step 8b: delete the MakeThermal column of every grid point left out (``st["drops"]``, indexes in the full grid;
    config ``2 + index``), highest first so the lower numbers stay valid. Each delete is proven by
    ``NumberOfConfigurations`` falling by exactly 1: the return value lies (gotcha 204). Operand rows survive and later
    columns shift left (gotcha 206). A failed or unproven delete is ``thermal_failed`` / ``grid``."""
    for k in sorted((2 + i for i in st["drops"]), reverse=True):
        try:
            mce = system.MCE
            before = int(mce.NumberOfConfigurations)
            mce.DeleteConfiguration(int(k))
            after = int(mce.NumberOfConfigurations)
        except Exception as exc:  # noqa: BLE001 -- a delete that throws; a loss travels
            T._check(exc)
            raise T._Refuse(T._FAILED, "grid", "configuration %d (the grid point at the nominal) could not be deleted "
                            "(%s)" % (k, safe_exc(exc, repr_form=True)))
        if after != before - 1:
            raise T._Refuse(T._FAILED, "grid", "deleting configuration %d (the grid point at the nominal) left %d "
                            "configurations; %d were expected" % (k, after, before - 1))


def _grid_readback(system, p, ctx, want):
    """Temperatures per config (config 1 first). ``NumberOfConfigurations == len(want)``, each temperature equal
    to ``want`` (the step-3 grid ``[T0] + the points not at T0``) within ``_TEMP_TOL`` (else ``thermal_failed`` /
    ``grid``), each pressure equal to the as-found value (else ``thermal_pressure``). Ends on config 1, read back."""
    try:
        mce = system.MCE
        n = int(mce.NumberOfConfigurations)
        if n != len(want):
            raise T._Refuse(T._FAILED, "grid", "the engine built %d configurations; %d were expected" % (n, len(want)))
        temps, pressures = [], []
        for c in range(1, n + 1):
            mce.SetCurrentConfiguration(c)
            system.UpdateStatus()
            env = system.SystemData.Environment
            temps.append(float(env.Temperature))
            pressures.append(float(env.Pressure))
        mce.SetCurrentConfiguration(1)
        system.UpdateStatus()
        if int(mce.CurrentConfiguration) != 1:
            raise T._Refuse(T._FAILED, "grid", "configuration 1 did not come back current")
    except T._Refuse:
        raise
    except Exception as exc:  # noqa: BLE001 -- a read that throws; a loss travels
        T._check(exc)
        raise T._Refuse(T._FAILED, "grid", "the configurations could not be read (%s)" % safe_exc(exc, repr_form=True))
    for c, (got, expect) in enumerate(zip(temps, want), 1):
        if not abs(got - expect) <= T._TEMP_TOL:
            raise T._Refuse(T._FAILED, "grid", "configuration %d reads %r C; the expected grid has %r" % (c, got, expect))
    for c, got in enumerate(pressures, 1):
        if got != ctx["env0"]["pressure"]:
            raise T._Refuse(T._PRESSURE, None, "configuration %d reads pressure %r; the lens as found is %r"
                            % (c, got, ctx["env0"]["pressure"]))
    return temps


def _nominal_check(off, on):
    """The ``analyze`` rule (EFL 1e-12 relative, RMS 1e-9): flag-on config 1 against the flag-off lens as found."""
    diff = max(abs(a - b) for a, b in zip(on["rms"], off["rms"]))
    close = abs(on["efl"] - off["efl"]) <= 1e-12 * abs(off["efl"]) and diff <= 1e-9
    return {"ok": close, "efl_as_found": off["efl"], "efl_cfg1": on["efl"], "rms_max_abs_diff": diff}


def _route_b(session, system, variables, refocus=None):
    """Put every variable on its config-1 MCE row. Rows are found by type and surface parameter (an Even Asphere term
    by its PRAM row's surface and Par number), never by row arithmetic. The proof is the EXACT ``(row, config)`` set over ``list_variables`` (a count alone passes a
    variable on the right row in a thermal config), every ``source == 'mce'``, and
    ``inventory_matches_optimizer is True``. Returns ``{(surface, cell): row}``.

    ``refocus`` (refocus increment) is ``None`` or a callable run AFTER the config-1 variables are set and BEFORE the
    one ``list_variables`` proof: it frees the image-gap cell of every config >= 2 and returns those ``(row, config)``
    cells, which the proof then expects on top of the config-1 set. Run here and not before ``_route_b``, so the probed
    order (config-1 variables, then freeze, then Variable, then one inventory read) is the order the engine sees."""
    try:
        mce = system.MCE
        rows = {}
        for r in range(1, int(mce.NumberOfOperands) + 1):
            op = mce.GetOperandAt(r)
            kind = T._mce_type(op)
            if kind in ("CRVT", "THIC"):
                key = (kind, int(op.Param1))
                if key in rows:
                    raise T._Refuse(T._FAILED, "variables", "the MCE has two %s rows on surface %d" % (kind, key[1]))
                rows[key] = r
            elif kind == "PRAM":                         # an Even Asphere term: Param1 the surface, Param2 the Par number
                key = (kind, int(op.Param1), int(op.Param2))
                if key in rows:
                    raise T._Refuse(T._FAILED, "variables", "the MCE has two PRAM rows on surface %d, Par%d"
                                    % (key[1], key[2]))
                rows[key] = r
    except T._Refuse:
        raise
    except Exception as exc:  # noqa: BLE001 -- an MCE read that throws; a loss travels
        T._check(exc)
        raise T._Refuse(T._FAILED, "variables", "the MCE rows could not be read (%s)" % safe_exc(exc, repr_form=True))
    route = {}
    for surface, cell in variables:
        term = _asph_term(cell)
        if term is not None:
            row = rows.get(("PRAM", surface, _par_number(term)))
            if row is None:
                raise T._Refuse(T._FAILED, "variables", "the build left no PRAM row for surface %d, Par%d; the variable "
                                "on its order-%d asphere term cannot be carried" % (surface, _par_number(term), term))
        else:
            row = rows.get((_ROUTE_KIND[cell], surface))
            if row is None:
                raise T._Refuse(T._FAILED, "variables", "the build left no %s row for surface %d; the variable on its "
                                "%s cannot be carried" % (_ROUTE_KIND[cell], surface, cell))
        route[(surface, cell)] = row
    for row in route.values():
        _tool(mce_config.set_config_variable, session, {"row": row, "config": 1}, "variables")
    extra = refocus(route) if refocus is not None else set()
    res = _tool(variable_lifecycle.list_variables, session, {}, "variables")
    items = res.get("variables")
    got = {(i.get("row"), i.get("config")) for i in items} if isinstance(items, list) else None
    want = {(r, 1) for r in route.values()} | set(extra)
    if (got != want or not isinstance(items, list) or len(items) != len(want)
            or any(i.get("source") != "mce" for i in items) or res.get("inventory_matches_optimizer") is not True):
        raise T._Refuse(T._FAILED, "variables", "the live variables are %s; expected exactly the %s %s "
                        "(inventory_matches_optimizer %r)" % (sorted(got or ()), "cells" if extra else "config-1 cells",
                                                              sorted(want),
                                                              res.get("inventory_matches_optimizer")))
    return route


# --------------------------------------------------------------------------- #
# refocus='per_temperature'
# --------------------------------------------------------------------------- #
_HOUSING_REFERENCE = "fresh thermal build of the returned lens"
_MERIT_NOTE_REFOCUS = ("spanning merit over every config, each at its own refocused plane; not comparable with a "
                       "nominal merit; judge with thermal(mode='analyze', refocus='best_rms') (best_rms minimises the "
                       "field-weighted mean; for a worst-field spec read worst.rms_wavefront_refocused and compare "
                       "with refocus='paraxial')")
_TABLE_ZERO_TOL_MM = 1e-9         # mm: config 1's refocus_gap_delta, a difference of two engine reads, must be this small


def _refocus_refuse(reason, message):
    return T._Refuse(T._FAILED, reason, message)


def _refocus_prepare(system, ctx, st):
    """Step 11, refocus half: free the gap of every config >= 2 (freeze it, then MakeSolveVariable, each read back).
    Returns the ``(row, config)`` cells that are now Variable. The housing reference is NOT read here: a ratio taken
    at build time is wrong after the optimise (the pickup follows the last surface's sag at the mount radius), so
    it comes from a fresh build of the returned lens (``_complete_table``)."""
    try:
        gap = T._gap_row(system, ctx)
    except Exception as exc:  # noqa: BLE001 -- an MCE read that throws; a loss travels
        T._check(exc)
        raise _refocus_refuse("refocus_gap_row", "the multi-configuration editor could not be read for the image gap "
                              "(%s)" % safe_exc(exc, repr_form=True))
    if gap is None:
        raise _refocus_refuse("refocus_gap_row", "the multi-configuration editor has no THIC row on the image gap "
                              "(surface %d)" % (ctx["img"] - 1))
    try:
        n = int(system.MCE.NumberOfConfigurations)
    except Exception as exc:  # noqa: BLE001 -- a read that throws; a loss travels
        T._check(exc)
        raise _refocus_refuse("refocus_freeze", "the configuration count could not be read before the freeze (%s)"
                              % safe_exc(exc, repr_form=True))
    if n != len(st["temperatures_c"]):
        raise _refocus_refuse("refocus_freeze", "the engine holds %d configurations; %d temperatures were read"
                              % (n, len(st["temperatures_c"])))
    st["refocus"] = {"row": gap, "n": n}
    try:
        T._freeze(system, gap, n)
    except T._Refuse as r:                                  # _freeze answers thermal_incomplete; here it is a failure
        raise _refocus_refuse(r.reason, r.message)
    cells = set()
    for c in range(2, n + 1):
        try:
            before = float(T._gap_cell(system, gap, c).DoubleValue)
            T._gap_cell(system, gap, c).MakeSolveVariable()
            system.UpdateStatus()
            cell = T._gap_cell(system, gap, c)
            after, solve = float(cell.DoubleValue), T._tail(cell.Solve)
        except Exception as exc:  # noqa: BLE001 -- a Variable that throws; a loss travels
            T._check(exc)
            raise _refocus_refuse("refocus_freeze", "the image-gap cell of configuration %d could not be made "
                                  "Variable (%s)" % (c, safe_exc(exc, repr_form=True)))
        if solve != "Variable" or not abs(after - before) <= T._CELL_TOL:
            raise _refocus_refuse("refocus_freeze", "the image-gap cell of configuration %d reads %s, %r after "
                                  "MakeSolveVariable (was %r)" % (c, solve, after, before))
        cells.add((gap, c))
    return cells


def _focus_table(system, ctx, st):
    """Straight after the optimise (the configurations are gone after T2): per config the temperature and the gap
    cell, in lens units (increment 1's ``refocus_gap_delta`` is in lens units too). ``housing_gap`` and
    ``refocus_gap_delta`` are added by ``_complete_table`` once the lens is restored. Ends on configuration 1, read
    back. Cell reads and configuration switches only. An engine whose tool slot is not free is not touched: T0 reads
    it busy and the teardown makes no write."""
    if not _tools_slot_free(system):
        st["slot_busy"] = True
        return
    ref = st["refocus"]
    gap, n = ref["row"], ref["n"]
    gaps = []
    try:
        mce = system.MCE
        if int(mce.NumberOfConfigurations) != n:
            raise _refocus_refuse("refocus_table", "the engine holds %d configurations after the optimise; %d were "
                                  "built" % (int(mce.NumberOfConfigurations), n))
        for c in list(range(1, n + 1)) + [1]:
            mce.SetCurrentConfiguration(c)
            system.UpdateStatus()
            if int(mce.CurrentConfiguration) != c:
                raise _refocus_refuse("refocus_table", "configuration %d was not selected" % c)
            if len(gaps) < n:
                gaps.append(float(T._gap_cell(system, gap, c).DoubleValue))
    except T._Refuse:
        raise
    except Exception as exc:  # noqa: BLE001 -- a read that throws; a loss travels
        T._check(exc)
        raise _refocus_refuse("refocus_table", "the focus table could not be read (%s)" % safe_exc(exc, repr_form=True))
    if not all(math.isfinite(g) for g in gaps):
        raise _refocus_refuse("refocus_table", "the image-gap cells read %r after the optimise" % (gaps,))
    st["focus_table"] = [{"config": c, "temperature_c": st["temperatures_c"][c - 1], "gap": gaps[c - 1]}
                         for c in range(1, n + 1)]


def _complete_table(session, p, ctx, st):
    """After a restored teardown with a free tool slot: the housing reference, from a fresh thermal build on a COPY of
    the returned lens (analyze's copy path: ``_run_on_copy`` with ``run["gap_pickup"]``; ``refocus`` forced to none,
    since any other value makes ``_on_copy`` write gap cells). Requires ``design_untouched`` (a fresh read of the lens
    against one taken now), the copy's temperatures equal to the table's, and config 1's delta within 1e-9 mm (a
    read-back of two engine values, not zero by construction). Fills ``housing_gap`` and ``refocus_gap_delta`` in
    ``st["focus_table"]``. Returns ``None`` or the ``_Refuse`` (reason ``refocus_table``): ``thermal_failed`` while
    the post-copy proof is clean (the lens is as the teardown left it, restored), ``thermal_design_changed`` when it
    is not (false, or unprovable), and then ``st["post_copy"]`` carries the proof's lines so ``_failure`` reports
    ``restored`` False, not the earlier teardown proof. A transport loss is raised."""
    def refuse(message):
        return T._Refuse(T._FAILED, "refocus_table", message)

    table = st["focus_table"]
    try:
        system = session.system
        if not _tools_slot_free(system):
            return refuse("the engine's tool slot is not free after the teardown; the housing reference was not read")
        before = T._as_found(system)
    except T._Refuse as r:
        return refuse("the returned lens could not be recorded for the housing reference (%s)" % r.message)
    except Exception as exc:  # noqa: BLE001 -- a loss travels
        T._check(exc)
        return refuse("the returned lens could not be read for the housing reference (%s)" % safe_exc(exc, repr_form=True))
    run = {"rows": None, "td": (None, None), "close_failed": False, "lost": None, "refocus_fail": None,
           "gap_pickup": True}
    fail = None
    try:
        T._run_on_copy(system, dict(p, mode="analyze", refocus="none"), ctx, run)
    except T._Refuse as r:
        fail = r
    except Exception as exc:  # noqa: BLE001 -- any other fault; a loss travels
        T._check(exc)
        fail = refuse("the fresh thermal build failed (%s)" % safe_exc(exc, repr_form=True))
    untouched, diffs, proof_lost = T._prove(session, before)
    lost = run["lost"] or proof_lost
    if lost is not None:
        raise lost
    if untouched is not True:
        # The teardown's proof said restored; this later proof says the fresh build changed the lens (or cannot be
        # read). The envelope reports THIS state: `_failure` reads st["post_copy"].
        st["post_copy"] = {"differences": [list(d) for d in diffs[:5]]}
        if untouched is None:
            message = ("the returned lens could not be re-read after the fresh build (unprovable); it cannot be "
                       "proven unchanged%s" % ("; first differences %s" % ([list(d) for d in diffs[:3]],) if diffs else ""))
        else:
            message = ("the fresh build changed the returned lens after the teardown restored it "
                       "(design_untouched is false); first differences %s" % ([list(d) for d in diffs[:3]],))
        return T._Refuse(T._CHANGED, "refocus_table", message)
    if fail is not None:
        return refuse("the fresh thermal build failed (%s: %s)" % (fail.reason, fail.message))
    if run["close_failed"]:
        return refuse("the working copy of the fresh build did not close; call release_engine to clear it")
    rows, pickups = run["rows"] or [], run.get("pickups") or []
    gone = {1 + i for i in st.get("drops", ())}    # the copy's full build has the nominal's duplicate column; the table does not
    if gone:
        rows = [r for j, r in enumerate(rows) if j not in gone]
        pickups = [g for j, g in enumerate(pickups) if j not in gone]
    if len(rows) != len(table) or len(pickups) != len(table):
        return refuse("the fresh build holds %d configurations and %d gap cells; the table has %d"
                      % (len(rows), len(pickups), len(table)))
    for entry, row in zip(table, rows):
        if row["unread"] or row["t_c"] is None or not abs(row["t_c"] - entry["temperature_c"]) <= T._TEMP_TOL:
            return refuse("configuration %d of the fresh build reads %r C; the table has %r C"
                          % (entry["config"], row["t_c"], entry["temperature_c"]))
    deltas = [entry["gap"] - housing for entry, housing in zip(table, pickups)]
    if not abs(deltas[0]) * T._MM_PER_UNIT[ctx["units"]] <= _TABLE_ZERO_TOL_MM:
        return refuse("configuration 1's refocus_gap_delta reads %r %s; the fresh build's gap does not match the "
                      "returned lens" % (deltas[0], ctx["units"]))
    for entry, housing, delta in zip(table, pickups, deltas):
        entry["housing_gap"], entry["refocus_gap_delta"] = housing, delta
    return None


def _refocus_result(ctx, st):
    deltas = [row["refocus_gap_delta"] for row in st["focus_table"]]
    return {"focus_table": st["focus_table"],
            "refocus": {"method": "per_temperature",
                        "travel_mm": (max(deltas) - min(deltas)) * T._MM_PER_UNIT[ctx["units"]],
                        "housing_reference": _HOUSING_REFERENCE}}


# --------------------------------------------------------------------------- #
# the result pieces that come from steps 10 and 13 (pure)
# --------------------------------------------------------------------------- #
def _warning(nominal_check, optimize):
    """The ``warning`` text of a success: always the trail-file notice; plus the flag-on nominal when
    ``nominal_check.ok`` is false; plus the merit-pair notice when ``optimize`` flagged a desync or a read-back
    disagreement (it reports both on an ``ok: true`` result and does not refuse; neither does this mode)."""
    text = _WARNING
    if nominal_check is not None and nominal_check.get("ok") is False:
        text += "; the optimised nominal is the flag-on lens (the flag-on nominal differs from the lens as found)"
    if optimize and (optimize.get("merit_desync") is True or optimize.get("merit_readback_disagreement") is True):
        text += ("; merit_before and merit_after are the optimiser's own pair: the editor's read disagreed "
                 "(merit_desync or merit_readback_disagreement)")
    return text


# --------------------------------------------------------------------------- #
# the teardown and the proof
# --------------------------------------------------------------------------- #
def _tools_slot_free(system):
    """True only when the engine's one tool slot reads ``None``. An object, or a throw that is not a transport loss,
    is False (T0); a transport loss is re-raised."""
    try:
        return system.Tools.CurrentTool is None
    except Exception as exc:  # noqa: BLE001 -- a read that throws proves nothing about the slot, unless it is a loss
        loss = T._loss_of(exc, system)
        if loss is not None:
            raise loss
        return False


def _stop_unconfirmed(error, extra=None):
    """True when the inner run's stop could not be confirmed (T0's second trigger; it can only add a refusal): the
    structured ``stop_confirmed is False`` in ``extra`` OR the text of either
    ``_run_budget`` message (kept for an envelope from before the field)."""
    if isinstance(extra, dict) and extra.get("stop_confirmed") is False:
        return True
    text = error if isinstance(error, str) else ""
    return any(marker in text for marker in _STOP_MARKERS)


def _isnum(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _rel(a, b):
    """Relative difference of two numbers: 0.0 when equal (inf == inf, nan with nan), inf when unequal and either
    is not finite."""
    if a == b or (a != a and b != b):
        return 0.0
    if not (math.isfinite(a) and math.isfinite(b)):
        return math.inf
    return abs(a - b) / max(abs(a), abs(b))


def _struct_rel(a, b):
    """The largest relative difference over two values of the SAME shape, or ``None`` when the shape (a length, a
    type, a string, an absent side) differs."""
    if _isnum(a) and _isnum(b):
        return _rel(float(a), float(b))
    if isinstance(a, (tuple, list)) and isinstance(b, (tuple, list)):
        if len(a) != len(b):
            return None
        worst = 0.0
        for x, y in zip(a, b):
            r = _struct_rel(x, y)
            if r is None:
                return None
            worst = max(worst, r)
        return worst
    return 0.0 if (type(a) is type(b) and a == b) else None


def _in_trail(path, run_id):
    """True when ``path`` has parent directory ``<run_id>`` inside a directory named ``trail`` (normalised,
    casefolded)."""
    if not isinstance(path, str) or not isinstance(run_id, str) or not run_id:
        return False
    parts = [x.casefold() for x in path.replace("\\", "/").split("/") if x not in ("", ".")]
    return ".." not in parts and len(parts) >= 3 and parts[-2] == run_id.casefold() and parts[-3] == "trail"


def _classify(diffs, rec, st):
    """``(unexplained, counts)`` from ``_ls.diff`` lines, each put in one class. ``counts`` holds the four
    classes and ``merit_max_rel``. ``st`` carries the call's facts (variables, gap, whether step 13 was entered)."""
    variables = set(st["variables"])
    gap, entered = st["gap"], bool(st["optimize_entered"])
    gap_var = (gap, "thickness") in variables
    gap_fixed_var = _GAP_POLICY == "fixed" and gap_var
    gap_class = st["gap_solve"] == "MarginalRayHeight" or gap_fixed_var
    counts = {"roundoff": 0, "geometric": 0, "gap_policy": 0, "file": 0}
    merit_max = 0.0
    unexplained = []
    for key, a, b in diffs:
        cls = None
        if key == "x.file":
            cls = "file" if entered and _in_trail(b, st.get("run_id")) else None
        elif key == "mfe.n" or _MERIT_KEY.match(key):
            r = _struct_rel(a, b)
            if r is not None and math.isfinite(r):
                merit_max = max(merit_max, r)
            if key != "mfe.n" and r is not None and r <= _MERIT_TOL:
                continue                                   # admitted by tolerance; it is not a class
            unexplained.append((key, a, b))
            continue
        else:
            m = _SURFACE_KEY.match(key)
            if m and entered:
                k, what = int(m.group(1)), m.group(2)
                if what in ("Radius", "Thickness") and (k, what.lower()) in variables:
                    cls = "geometric"
                elif what == "SemiDiameter" and rec.get("s%d.semi_diameter.solve" % k) == "Automatic":
                    cls = "geometric"
            ma = _ASPH_VALUE_KEY.match(key)
            if cls is None and ma and entered and (int(ma.group(1)), _asph_cell(int(ma.group(2)))) in variables:
                cls = "geometric"          # an Even Asphere variable's value moves only when the optimiser was entered
            if cls is None:
                for (k, cell) in variables:
                    term = _asph_term(cell)
                    if term is not None:
                        # an asphere variable's flag is proven by leg C; a fingerprint line with an absent side is a lost
                        # flag (or a new one) and is never explained by the optimiser having run
                        if (entered and key == "fingerprint %r" % (("asphere", k, _par_col(term)),)
                                and "<absent>" not in (a, b)):
                            cls = "geometric"
                    elif key == "fingerprint %r" % (("lde", k, cell),):
                        if k == gap and cell == "thickness" and gap_fixed_var:
                            cls = "gap_policy"
                        elif entered:
                            cls = "geometric"
            mv = _MECH_VALUE_KEY.match(key)
            if cls is None and mv and entered and rec.get("x.s%d.mech_semi.solve" % int(mv.group(1))) == "Automatic":
                cls = "geometric"          # an Automatic mechanical semi-diameter follows the optimised lens (mirrors the clear one)
            if cls is None and gap_class and key.startswith("s%d.thickness." % gap):
                cls = "gap_policy"
            if cls is None:
                r = _struct_rel(a, b)
                if r is not None and r <= _OTHER_TOL:
                    cls = "roundoff"
        if cls is None:
            unexplained.append((key, a, b))
        else:
            counts[cls] += 1
    counts["merit_max_rel"] = merit_max
    return unexplained, counts


def _restore_mech_semi(system, rec):
    """Put each mechanical semi-diameter solve back to its as-found TYPE (Automatic or Fixed) and, where it was Fixed,
    its VALUE. A cell that already reads as found is neither written nor re-read for a write. The read-back uses the
    same reader as the record and the proof (``T._mech_read``). Returns the list of failures, each naming its surface;
    a transport loss travels."""
    from ..enums import _resolve_enum
    bad = []
    for key in sorted(rec, key=str):
        m = _MECH_SOLVE_KEY.match(key) if isinstance(key, str) else None
        if not m:
            continue
        k, want = int(m.group(1)), rec[key]
        want_value = rec.get("x.s%d.mech_semi.value" % k)
        try:
            kind, value = T._mech_read(system, k)
            if kind == want and (want != "Fixed" or _rel(want_value, value) <= _OTHER_TOL):
                continue
            if want not in ("Automatic", "Fixed"):
                bad.append("%d: the mechanical semi-diameter solve was %s as found and is %s now; only Automatic and "
                           "Fixed can be put back" % (k, want, kind))
                continue
            cell = T._mech_cell(system, k)
            if kind != want:
                created = cell.CreateSolveType(_resolve_enum(_sc.solve_type_enum(system), want))
                if created is None:        # SetSolveData(None) takes a native access violation
                    raise RuntimeError("CreateSolveType(%s) returned None; nothing was written" % want)
                cell.SetSolveData(created)
            if want == "Fixed":
                T._mech_cell(system, k).DoubleValue = float(want_value)
            kind, value = T._mech_read(system, k)
        except Exception as exc:  # noqa: BLE001 -- one surface's failure never stops the rest; a loss travels
            T._check(exc)
            if exc.__context__ is not None:
                T._check(exc.__context__)
            bad.append("%d: the mechanical semi-diameter could not be put back (%s)" % (k, safe_exc(exc, repr_form=True)))
            continue
        if kind != want:
            bad.append("%d: the mechanical semi-diameter solve did not read back %s (reads %s)" % (k, want, kind))
        elif want == "Fixed" and _rel(want_value, value) > _OTHER_TOL:
            bad.append("%d: the Fixed mechanical semi-diameter reads %r after the write; it was %r as found"
                       % (k, value, want_value))
    return bad


def _read_geometry(system):
    lde = system.LDE
    out = {}
    for i in range(int(lde.NumberOfSurfaces)):
        row = lde.GetSurfaceAt(i)
        out[(i, "Radius")], out[(i, "Thickness")] = float(row.Radius), float(row.Thickness)
        if _ac.is_even_asphere(row):            # the Par values too: a collapse that bakes a thermal config's scaled term
            for name in _ac._PARAM_NAMES:
                out[(i, name)] = float(_ac.read_asphere_cell(system, row, name))
    return out


def _leg_b(system, geo_pre):
    """``(ok, max_rel)``: radius, thickness and Even Asphere terms of every surface against ``geo_pre`` at 1e-12
    relative."""
    now = _read_geometry(system)
    if set(now) != set(geo_pre):
        return False, math.inf
    worst = max([_rel(geo_pre[k], now[k]) for k in now] or [0.0])
    return worst <= _OTHER_TOL, worst


def _gap_final(system, gap):
    return _sc.read_solve_type(_sc.solve_cell(system, system.LDE, gap, "thickness"))


def _gap_expected(st):
    """The final solve types the image gap may read (leg C), as a tuple. A gap that carried a focus solve reads
    ``Fixed`` or its as-found ``MarginalRayHeight`` (step 8 may have stopped before MakeThermal fixed it)."""
    gap_var = (st["gap"], "thickness") in set(st["variables"])
    if st["gap_solve"] == "MarginalRayHeight":
        return ("Fixed", "MarginalRayHeight")
    if _GAP_POLICY == "fixed" and gap_var:
        return ("Fixed",)
    return ("Variable",) if gap_var else (st["gap_solve"],)


def _leg_c(session, system, st):
    """``(ok, why, gap_final)``: one configuration, the variable set equal to the target exactly (all LDE), and the
    gap's final solve type exact."""
    target = set(st["variables"])
    if _GAP_POLICY == "fixed":
        target.discard((st["gap"], "thickness"))
    final = None
    try:
        if int(system.MCE.NumberOfConfigurations) != 1:
            return False, "the lens still has %s configurations" % system.MCE.NumberOfConfigurations, None
        final = _gap_final(system, st["gap"])
        res = _tool(variable_lifecycle.list_variables, session, {}, "teardown")
    except T._Refuse as r:
        return False, r.message, final
    except Exception as exc:  # noqa: BLE001 -- a read that throws; a loss travels to the caller
        T._check(exc)
        return False, "the variables could not be read (%s)" % safe_exc(exc, repr_form=True), final
    items = res.get("variables")
    if not isinstance(items, list) or any(i.get("source") not in ("lde", "asphere") for i in items):
        return False, "the live variables are not all LDE or Even Asphere cells", final
    got = [(int(i["surface"]), (_asph_cell(i["term"]) if _even_term(i) else "asphere:?") if i["source"] == "asphere"
            else i["cell"]) for i in items]
    if len(got) != len(set(got)) or set(got) != target:
        return False, "the live variables %s differ from the target %s" % (sorted(got), sorted(target)), final
    if final not in _gap_expected(st):
        return False, "the image gap reads %r; expected %s" % (final, " or ".join(map(repr, _gap_expected(st)))), final
    return True, None, final


def _prove(session, system, rec, st, td):
    """T8: a fresh read of the lens against ``rec``, classified line by line, plus legs B and C. Never raises an
    ``Exception``; a transport loss is returned in ``lost``."""
    out = {"readable": False, "lost": None, "error": None, "after": None, "unexplained": [], "counts": None,
           "leg_b": None, "geometry_max_rel": 0.0, "leg_c": False, "leg_c_why": None, "gap_after": None,
           "merit_ok": False}
    fresh = None
    try:
        fresh = session.system
        after = T._record(fresh)
        diffs = _ls.diff(rec, after)
    except Exception as exc:  # noqa: BLE001 -- unprovable, or a loss for the caller to re-raise
        loss = T._loss_of(exc, fresh) if fresh is not None else T._loss(exc)
        out["lost"] = loss
        out["error"] = safe_exc(exc, repr_form=True)
        return out
    out["after"] = after
    out["unexplained"], out["counts"] = _classify(diffs, rec, st)
    try:
        if td.get("geo_pre") is not None:
            out["leg_b"], out["geometry_max_rel"] = _leg_b(fresh, td["geo_pre"])
        if td.get("busy"):                 # T0 read the slot busy: leg C's list_variables would open a tool on it
            out["leg_c"], out["leg_c_why"] = False, "engine busy"
        else:
            out["leg_c"], out["leg_c_why"], out["gap_after"] = _leg_c(session, fresh, st)
            if not _tools_slot_free(fresh):    # leg C's list_variables opens the local optimiser
                td["busy"] = True
                out["leg_c"] = False
                out["leg_c_why"] = "the engine's tool slot is not free after leg C's variable read"
    except Exception as exc:  # noqa: BLE001 -- a leg that cannot be read is a failed leg; a loss travels
        out["lost"] = T._loss_of(exc, fresh)
        out["leg_b"] = False if td.get("geo_pre") is not None else None
        out["leg_c"], out["leg_c_why"] = False, "a leg could not be read (%s)" % safe_exc(exc, repr_form=True)
    out["readable"] = True
    out["merit_ok"] = not any(k == "mfe.n" or _MERIT_KEY.match(k) for k, _a, _b in out["unexplained"])
    return out


def _teardown(session, system, rec, st):
    """T0 to T9. Never raises an ``Exception``; a transport loss is returned in ``lost``. Returns
    ``{restored, busy, stage_failed, steps_run, steps_skipped, failed_step, failed_error, proof, ...}``."""
    td = {"steps_run": [], "steps_skipped": [], "failed_step": None, "failed_error": None, "failed": [],
          "lost": None, "busy": False, "stage_failed": False, "geo_pre": None, "prove": None, "proof": None,
          "differences": [], "restored": False, "prescription_changed": False, "mf_kept": True, "unexplained": 0}

    def fail(name, message):
        td["failed"].append(name)
        if td["failed_step"] is None:
            td["failed_step"], td["failed_error"] = name, message

    def run_step(name, fn):
        td["steps_run"].append(name)
        try:
            fn()
            return True
        except T._Refuse as r:
            fail(name, r.message)
        except Exception as exc:  # noqa: BLE001 -- one step's failure never stops the rest
            td["lost"] = td["lost"] or T._loss(exc)
            fail(name, safe_exc(exc, repr_form=True))
        return False

    def skip(*names):
        td["steps_skipped"].extend(names)

    try:
        _teardown_steps(session, system, rec, st, td, run_step, skip)
    except Exception as exc:  # noqa: BLE001 -- the body itself must never raise past here
        td["lost"] = td["lost"] or T._loss(exc)
        fail("teardown", safe_exc(exc, repr_form=True))
    return td


def _teardown_steps(session, system, rec, st, td, run_step, skip):
    path = st["path"]
    if st["write_started"]:                                                           # T0
        td["steps_run"].append("T0")
        error = " ".join(str(x) for x in (st["fail"].message if st["fail"] else "",
                                          st["fail"].extra.get("inner_error") if st["fail"] else ""))
        try:
            free = _tools_slot_free(system)
        except Exception as exc:  # noqa: BLE001 -- a loss on the T0 read: no write is made; ``run`` re-raises it
            td["lost"], free = T._loss(exc), False
        if st.get("slot_busy") or not free or (st["optimize_entered"] and _stop_unconfirmed(
                error, st["fail"].extra if st["fail"] else None)):
            td["busy"] = True
    if td["busy"]:
        skip("T1", "T2", "T3", "T4", "T5", "T6", "T7", "T7b", "T9")
    else:
        def t1():
            mce = system.MCE
            if int(mce.NumberOfConfigurations) > 1:
                _tool(mce_config.set_current_configuration, session, {"config": 1}, "teardown")
                if int(mce.CurrentConfiguration) != 1:
                    raise T._Refuse(T._FAILED, "teardown", "configuration 1 did not come back current")
                td["geo_pre"] = _read_geometry(system)

        def t2():
            mce = system.MCE
            res = _tool(mce_reset.reset_to_single_config, session, {}, "teardown")
            if int(mce.NumberOfConfigurations) != 1 or res.get("surviving_config") != 1:
                raise T._Refuse(T._FAILED, "teardown", "the collapse did not leave one configuration with "
                                "configuration 1 surviving")

        stage_ok = run_step("T1", t1)
        if stage_ok:
            stage_ok = run_step("T2", t2)
        else:
            skip("T2")
        td["stage_failed"] = not stage_ok
        if not stage_ok:
            skip("T3", "T4", "T5", "T6", "T7", "T7b")
        else:
            def t3():
                bad = []
                for s in st["air"]:
                    row, want = system.LDE.GetSurfaceAt(s), rec["x.s%d.TCE" % s]
                    row.TCE = want
                    if float(row.TCE) != want:
                        bad.append(s)
                if bad:
                    raise T._Refuse(T._FAILED, "teardown", "the TCE on surfaces %s did not read back as found" % bad)

            def t4():
                env = system.SystemData.Environment
                env.AdjustIndexToEnvironment = rec["x.env"][0]
                if bool(env.AdjustIndexToEnvironment) is not rec["x.env"][0]:
                    raise T._Refuse(T._FAILED, "teardown", "the index adjustment flag did not read back as found")

            def t5():
                res = _tool(optimize_merit_io.load_merit, session, {"path": path}, "teardown")
                if res.get("number_of_operands") != rec["mfe.n"]:
                    raise T._Refuse(T._FAILED, "teardown", "the merit reloaded with %r rows; the lens had %r"
                                    % (res.get("number_of_operands"), rec["mfe.n"]))

            def t6():
                if st["boundary"] is _ABSENT:
                    if hasattr(session, "_merit_wizard_boundary"):
                        delattr(session, "_merit_wizard_boundary")
                else:
                    session._merit_wizard_boundary = st["boundary"]

            def t7():
                bad = []
                for (s, cell) in st["variables"]:
                    if _GAP_POLICY == "fixed" and (s, cell) == (st["gap"], "thickness"):
                        continue
                    term = _asph_term(cell)
                    if term is not None:
                        kind = _sc.read_solve_type(_ac._cell_by_col(system, system.LDE.GetSurfaceAt(s), _par_col(term)))
                    else:
                        kind = _sc.read_solve_type(_sc.solve_cell(system, system.LDE, s, cell))
                    if kind == "Variable":
                        continue
                    try:
                        if term is not None:
                            _tool(asphere_surface.set_asphere_variable, session, {"surface": s, "term": term}, "teardown")
                        else:
                            _tool(optimize_variable.set_variable, session, {"surface": s, "cell": cell}, "teardown")
                    except T._Refuse as r:
                        bad.append("%d %s: %s" % (s, cell, r.message))
                if bad:
                    raise T._Refuse(T._FAILED, "teardown", "variables not restored: %s" % "; ".join(bad))

            run_step("T3", t3)
            run_step("T4", t4)
            if run_step("T5", t5):
                run_step("T6", t6)
            else:
                skip("T6")
            def t7b():
                # The build or the collapse leaves an Automatic semi-diameter as Fixed (D3a leg 2): put each back.
                # A surface that was not Automatic as found is never read for a write and never written.
                from . import freeze_semi as _fs
                bad = []
                for key in sorted(rec, key=str):
                    m = _SEMI_SOLVE_KEY.match(key) if isinstance(key, str) else None
                    if not m or rec[key] != "Automatic":
                        continue
                    k = int(m.group(1))
                    if _fs._semi_solve_name(system, k) == "Automatic":
                        continue
                    try:
                        _fs._write_auto_semi(system, k)
                    except Exception as exc:  # noqa: BLE001 -- the helper wraps a transport loss; a loss travels
                        T._check(exc)
                        if exc.__context__ is not None:
                            T._check(exc.__context__)
                        bad.append("%d: %s" % (k, safe_exc(exc, repr_form=True)))
                        continue
                    if _fs._semi_solve_name(system, k) != "Automatic":
                        bad.append("%d: the semi-diameter solve did not read back Automatic" % k)
                bad_mech = _restore_mech_semi(system, rec)
                if bad or bad_mech:
                    raise T._Refuse(T._FAILED, "teardown", "semi-diameter solves not restored: %s"
                                    % "; ".join(bad + ["mechanical " + b for b in bad_mech]))

            run_step("T7", t7)
            run_step("T7b", t7b)
    t0_busy = td["busy"]                       # no teardown write was made (T0 or step 11b), unlike leg C's read
    td["steps_run"].append("T8")                                                       # T8: always
    pr = td["prove"] = _prove(session, system, rec, st, td)
    td["lost"] = td["lost"] or pr["lost"]
    ran_to_end = not td["busy"] and not td["stage_failed"]
    if pr["readable"]:
        counts = pr["counts"]
        td["proof"] = {"merit_max_rel": counts["merit_max_rel"], "geometry_max_rel": pr["geometry_max_rel"],
                       "classes": {k: counts[k] for k in ("roundoff", "geometric", "gap_policy", "file")}}
        td["differences"] = [list(d) for d in pr["unexplained"][:5]]
        td["unexplained"] = len(pr["unexplained"])
        td["prescription_changed"] = counts["geometric"] > 0
    td["restored"] = bool(ran_to_end and pr["readable"] and not pr["unexplained"] and pr["leg_b"] is not False
                          and pr["leg_c"] is True and not td["failed"])
    if t0_busy:
        td["prescription_changed"] = True
    if td["restored"] or (not td["busy"] and not td["stage_failed"] and pr["readable"] and pr["merit_ok"]
                          and "T5" not in td["failed"]):
        skip_t9 = False
    else:
        skip_t9 = True
    if skip_t9:
        if "T9" not in td["steps_skipped"]:
            skip("T9")
    else:
        td["steps_run"].append("T9")
        try:
            os.unlink(path)
            td["mf_kept"] = False
        except OSError:
            pass


# --------------------------------------------------------------------------- #
# the driver
# --------------------------------------------------------------------------- #
def _refusal(r, p, ctx, **extra):
    # the inner stop keys fed T0 above; they are never served.
    if any(k in r.extra for k in _STOP_KEYS):
        r = T._Refuse(r.family, r.reason, r.message, {k: v for k, v in r.extra.items() if k not in _STOP_KEYS})
    env = T._failure(r, p, ctx, **extra)
    env["mode"] = "optimize"
    return env


# --------------------------------------------------------------------------- #
# the envelopes
# --------------------------------------------------------------------------- #
def _failure(r, p, ctx, rec, st, td, path):
    """The failure envelope once a write has happened. The family ladder: a busy engine, then a
    stopped T1 or T2, then an unreadable lens, then any other unrestored lens, then the forward failure's own
    family (the lens was restored), unless the housing build's post-copy proof (``st["post_copy"]``) was not clean:
    then ``restored`` is False and the differences are that proof's."""
    post_copy = st.get("post_copy")          # the post-copy proof of the housing build was not clean (_complete_table)
    restored = td.get("restored") is True and not td.get("busy") and post_copy is None
    extra = {"restored": restored, "state_mutated": not restored,
             "prescription_changed": bool(td.get("prescription_changed")),
             "teardown": {"steps_run": list(td.get("steps_run", [])), "steps_skipped": list(td.get("steps_skipped", [])),
                          "failed_step": td.get("failed_step"), "failed_error": td.get("failed_error")},
             "differences": list(post_copy["differences"] if post_copy is not None else td.get("differences", []))}
    if td.get("mf_kept", True):
        extra["mf_path"] = path
    if not restored:
        extra["recovery"] = _RECOVERY_BUSY if td.get("busy") else _RECOVERY
    return _refusal(r, p, ctx, **extra)


def _outcome(p, ctx, rec, st, td, path):
    """The ladder, in order. Returns the envelope."""
    prove = td.get("prove") or {}
    if td.get("busy"):
        r = T._Refuse(T._FAILED, "engine_busy", "the engine's tool slot is not read as free, or the optimiser "
                      "did not confirm its stop")
    elif td.get("stage_failed"):
        r = T._Refuse(T._FAILED, "teardown", "the teardown stopped at %s (%s); the lens may still be multi-config"
                      % (td.get("failed_step"), td.get("failed_error")))
    elif prove and not prove.get("readable"):
        r = T._Refuse(T._CHANGED, "unprovable", "the lens could not be re-read after the teardown (%s); it cannot "
                      "be proven restored" % prove.get("error"))
    elif td.get("restored") is not True:
        r = T._Refuse(T._CHANGED, "teardown", "the lens is not proven restored after the teardown (%s)"
                      % _why_not(td, prove))
    elif st["fail"] is not None:
        r = st["fail"]
    elif not prove or not prove.get("counts") or st.get("optimize") is None or st.get("nominal_check") is None:
        r = T._Refuse(T._CHANGED, "unprovable", "the teardown returned no proof; the call is not reported as restored")
    else:
        return None
    fail = st["fail"]
    if fail is not None and r is not fail:                 # a teardown failure outranks it; the inner family stays named
        r.extra.update(fail.extra)
    return _failure(r, p, ctx, rec, st, td, path)


def _why_not(td, prove):
    bits = []
    if td.get("failed"):
        bits.append("steps failed: %s" % td["failed"])
    if prove.get("unexplained"):
        bits.append("%d unexplained line(s)" % len(prove["unexplained"]))
    if prove.get("leg_b") is False:
        bits.append("leg B (geometry of config 1) failed")
    if prove.get("leg_c") is not True:
        bits.append("leg C failed: %s" % prove.get("leg_c_why"))
    return "; ".join(bits) or "no proof was returned"


def _result(p, ctx, rec, st, td):
    out = _result_base(p, ctx, rec, st, td)
    if p["refocus"] == "per_temperature":
        out["merit_note"] = _MERIT_NOTE_REFOCUS
        out["housing"] = T._housing(p, ctx, refocused=True)
        out.update(_refocus_result(ctx, st))
    return out


def _variable_item(s, c, rec, after, names):
    """One ``variables`` entry. An Even Asphere term reads ``cell: 'asphere'`` and ``term`` (the physical order), its values
    from the record's ``s<i>.asphere.a<order>`` keys (``_lens_state.read_state`` already holds them)."""
    term = _asph_term(c)
    if term is not None:
        key = "s%d.asphere.a%d" % (s, term)
        return {"surface": s, "cell": "asphere", "term": term, "as_found": rec[key], "after": after[key]}
    return {"surface": s, "cell": c, "as_found": rec["s%d.%s" % (s, names[c])], "after": after["s%d.%s" % (s, names[c])]}


def _result_base(p, ctx, rec, st, td):
    prove, after = td["prove"], td["prove"]["after"]
    opt = st["optimize"]
    names = {"radius": "Radius", "thickness": "Thickness"}
    out = {"ok": True, "tool": "thermal", "mode": "optimize", "housing": T._housing(p, ctx),
            "units": {"length": ctx["units"], "temperature": "C"},
            "nominal_c": ctx["env0"]["temperature"], "range_c": [p["t_min"], p["t_max"]], "steps": p["steps"],
            "temperatures_c": st["temperatures_c"], "restored": True,
            "prescription_changed": bool(td["prescription_changed"]),
            "variables": [_variable_item(s, c, rec, after, names) for (s, c) in st["variables"]],
            "image_gap": {"surface": st["gap"], "as_found": st["gap_solve"], "after": prove["gap_after"]},
            "merit_before": opt.get("merit_before"), "merit_after": opt.get("merit_after"),
            "merit_note": _MERIT_NOTE, "optimize": opt, "rows_added": st["rows_added"],
            "nominal_check": st["nominal_check"],
            "system_file": {"as_found": rec["x.file"], "now": after["x.file"]},
            "proof": td["proof"], "warning": _warning(st["nominal_check"], opt)}
    if st.get("drops"):
        full = _grid_points(p, p["steps"])
        left = ", ".join("%r C" % full[i] for i in st["drops"])
        out["grid_note"] = ("the grid point %s equals the nominal (configuration 1) and was left out; each temperature "
                            "is weighted once" % left)
    return out


def _session_system(session):
    try:
        return session.system
    except Exception as exc:  # noqa: BLE001 -- an acquisition fault is unreadable; a loss travels
        T._check(exc)
        raise T._unreadable("session's lens", exc)


def _forward(session, system, p, ctx, st):
    """Steps 8 to 13. ``st`` is filled as each step completes; any ``_Refuse`` or exception goes to the caller."""
    st["write_started"] = True
    T._write_thermal(system, p, ctx)                                                       # 8
    _drop_nominal_points(system, st)                                                       # 8b
    st["temperatures_c"] = _grid_readback(system, p, ctx, st["grid"])                      # 9
    st["nominal_check"] = _nominal_check(st["nom_off"], T._nominal(system, ctx))           # 10
    on = p["refocus"] == "per_temperature"
    st["route"] = _route_b(session, system, st["variables"],                               # 11
                           (lambda route: _refocus_prepare(system, ctx, st)) if on else None)
    if not _tools_slot_free(system):                                                       # 11b: final for the call
        st["slot_busy"] = True
        return
    _tool(optimize_merit.build_merit, session, dict(p["merit"], span_configs=True), "build_merit")   # 12
    for row in p["rows"]:
        _tool(optimize_merit.add_operand, session, dict(row), "rows")
        st["rows_added"] += 1
    st["run_id"] = _RUN_PREFIX + uuid.uuid4().hex[:12]                                     # 13
    st["optimize_entered"] = True
    st["optimize"] = _tool(optimize_run.optimize, session, dict(p["optimize"], run_id=st["run_id"]), "optimize")
    if on:
        _focus_table(system, ctx, st)                                                      # 13b


def run(session, p):
    """The ``optimize`` transaction. Never raises an expected failure; a transport loss is re-raised after the
    teardown has been tried."""
    ctx, st = {}, {"write_started": False, "optimize_entered": False, "rows_added": 0, "fail": None, "raised": None}
    path = None
    try:
        system = _session_system(session)
        T._gate(system, p, ctx)                                                            # 2
        if p["refocus"] == "per_temperature" and T._MM_PER_UNIT.get(ctx["units"]) is None:
            raise T._incomplete("refocus_units", "the lens unit %r has no known size in mm; the focus table cannot "
                                "be stated" % (ctx["units"],))
        st["drops"] = _grid_drops(p, ctx)                                                  # 3
        st["grid"] = [ctx["env0"]["temperature"]] + _grid_check(p, ctx)
        for i, row in enumerate(p["rows"]):
            if row["config"] > len(st["grid"]):
                raise T._Refuse(T._PARAM, "rows", "rows[%d].config is %d; the grid holds %d configurations after the "
                                "nominal point was left out" % (i, row["config"], len(st["grid"])))
        scan, st["gap_solve"] = _solve_scan(system, ctx)                                   # 4
        st["gap"] = ctx["img"] - 1
        st["variables"] = _variable_census(session, scan)                                  # 5
        rec = T._as_found(system)                                                          # 6
        st["nom_off"] = T._nominal(system, ctx)
        st["boundary"] = getattr(session, "_merit_wizard_boundary", _ABSENT)
        fd, path = tempfile.mkstemp(suffix=".MF", prefix="optivibe_ckpt_")                 # 7
        os.close(fd)
        try:
            _tool(optimize_merit_io.save_merit, session, {"path": path}, "merit_save")
        except T._Refuse as r:
            _unlink(path)
            return _refusal(r, p, ctx)
        if not _tools_slot_free(system):                                                   # 7b
            _unlink(path)
            untouched, diffs, lost = T._prove(session, rec)      # reads only: no tool is opened on the busy slot
            if lost is not None:
                raise lost
            return _refusal(T._Refuse(T._FAILED, "engine_busy", "the engine's tool slot is not read as free before the "
                                      "build; no lens write was made"), p, ctx, restored=untouched,
                            state_mutated=None if untouched is None else not untouched,
                            prescription_changed=False if untouched is True else None,
                            differences=[list(d) for d in diffs[:5]], recovery=_RECOVERY_BUSY_PRE)
    except T._Refuse as r:
        _unlink(path)
        return _refusal(r, p, ctx)
    except Exception as exc:  # noqa: BLE001 -- before any write; a loss travels
        _unlink(path)
        T._check(exc)
        return _refusal(T._Refuse(T._FAILED, "fault", "thermal failed (%s)" % safe_exc(exc, repr_form=True)), p, ctx)
    st["path"] = path
    st["air"] = list(ctx["air"])
    lost = None
    try:
        try:
            _forward(session, system, p, ctx, st)
        except T._Refuse as r:
            st["fail"] = r
        except Exception as exc:  # noqa: BLE001 -- any other fault; a loss travels after the teardown
            lost = T._loss(exc)
            if lost is None:
                st["raised"] = exc
                st["fail"] = T._Refuse(T._FAILED, "fault", "thermal failed (%s)" % safe_exc(exc, repr_form=True))
    finally:
        td = _teardown(session, system, rec, st)
    lost = lost or td.get("lost")
    if lost is not None:
        raise lost
    env = _outcome(p, ctx, rec, st, td, path)
    if env is None and p["refocus"] == "per_temperature":      # only after a restored teardown: the lens is the returned one
        st["fail"] = _complete_table(session, p, ctx, st)
        if st["fail"] is not None:
            env = _outcome(p, ctx, rec, st, td, path)
    return env if env is not None else _result(p, ctx, rec, st, td)


def _unlink(path):
    if path:
        try:
            os.unlink(path)
        except OSError:
            pass
