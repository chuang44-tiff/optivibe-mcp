"""glass_thermal.py -- dn/dT and the thermo-optic coefficient gamma from a catalog TD line.

Pure stdlib, no engine. The TD line carries ``(D0, D1, D2, E0, E1, lam_tk, T_ref)``: the Schott absolute dn/dT model
plus the glass's reference temperature. The catalog index ``n`` is relative to air at ``T_ref`` and 1 atm.

``n_rel(..., t_c)`` is the index relative to air when the glass AND the surrounding air sit at ``t_c`` (1 atm). It
follows the engine's relative-index procedure:
  1. the wavelength in air at ``t_c`` -> vacuum -> air at ``T_ref``;
  2. the catalog (relative) index there, made absolute with the air index at ``T_ref``;
  3. the absolute change from ``T_ref`` to ``t_c``:
     ``dn_abs = (n^2 - 1) / (2 n) * (D0 dT + D1 dT^2 + D2 dT^3 + (E0 dT + E1 dT^2) / (lam^2 - s * lam_tk^2))``,
     with ``s`` the sign of ``lam_tk``;
  4. divided by the air index at ``t_c``.
The air index is the Kohlrausch form. This procedure was checked against the
engine's INDX on a held-out glass and temperature: 4e-6 relative for N-BK7 and N-SF5, 2e-10 for germanium at 10 um.

``dndt`` is the derivative of ``n_rel`` at 20 C, by a central difference of +-0.5 K. It is RELATIVE to air (the
lens and its air warm together), in 1e-6 /K. ``gamma = dndt / (n - 1) - tce``, with ``n`` the relative index at
20 C and ``tce`` the catalog expansion coefficient in 1e-6 /K. A thin lens's focal length changes by
``-f * gamma * dT``.

None rules (never 0): no TD line, an empty or short one, or D0..E1 all zero -> ``dndt`` None; then ``gamma`` None.
``tce`` missing -> ``gamma`` None. The wavelength outside the glass's ``[min_wave, max_wave]``, or an index that does
not compute -> both None. An arithmetic failure (for example the air formula's pole near 0.156 um, inside some UV
bands) or a non-finite value counts as "does not compute": this module never raises on a parsed row.
"""
import math

from .glass_dispersion import index_at

T_NOMINAL = 20.0      # C: the temperature dndt and gamma are stated at
_HALF_STEP = 0.5      # K: central-difference half step


def n_air(lam_um, t_c, p_atm=1.0):
    """Index of air (Kohlrausch form): ``lam_um`` in micrometres, ``t_c`` in C, ``p_atm`` relative (1 = sea level)."""
    l2 = lam_um * lam_um
    n_ref = 1.0 + (6432.8 + 2949810.0 * l2 / (146.0 * l2 - 1.0) + 25540.0 * l2 / (41.0 * l2 - 1.0)) * 1e-8
    return 1.0 + (n_ref - 1.0) * p_atm / (1.0 + (t_c - 15.0) * 3.4785e-3)


def usable_td(td):
    """The TD tuple as 7 floats, or None when it is absent, short, unparsed, or D0..E1 are all zero."""
    if not td or len(td) < 7 or any(v is None for v in td[:7]):
        return None
    td = tuple(float(v) for v in td[:7])
    if all(v == 0.0 for v in td[:5]):
        return None
    return td


def n_rel(formula, cd, td, lam_um, t_c):
    """Index relative to air with glass and air at ``t_c`` (1 atm), or None. ``td`` must pass ``usable_td``."""
    d0, d1, d2, e0, e1, ltk, tref = td
    n_air_t = n_air(lam_um, t_c)
    lam_ref = lam_um * n_air_t / n_air(lam_um, tref)
    nr = index_at(formula, cd, lam_ref)
    if nr is None or nr <= 0.0:
        return None
    n_abs_ref = nr * n_air(lam_ref, tref)
    dt = t_c - tref
    disp = 0.0
    if e0 or e1:
        s = 1.0 if ltk >= 0 else -1.0
        denom = lam_ref * lam_ref - s * ltk * ltk
        if denom == 0.0:
            return None
        disp = (e0 * dt + e1 * dt * dt) / denom
    dn_abs = (nr * nr - 1.0) / (2.0 * nr) * (d0 * dt + d1 * dt * dt + d2 * dt ** 3 + disp)
    return (n_abs_ref + dn_abs) / n_air_t


def thermal_columns(formula, cd, td, tce, min_wave, max_wave, lam_um):
    """``(dndt, gamma)`` in 1e-6 /K at ``lam_um`` and 20 C, either one None by the module's None rules."""
    try:
        dndt, gamma = _thermal_columns(formula, cd, td, tce, min_wave, max_wave, lam_um)
    except (ArithmeticError, ValueError, TypeError):
        return None, None
    if dndt is None or not math.isfinite(dndt):
        return None, None
    return dndt, (gamma if gamma is not None and math.isfinite(gamma) else None)


def _thermal_columns(formula, cd, td, tce, min_wave, max_wave, lam_um):
    td = usable_td(td)
    if td is None or min_wave is None or max_wave is None or not min_wave <= lam_um <= max_wave:
        return None, None
    lo = n_rel(formula, cd, td, lam_um, T_NOMINAL - _HALF_STEP)
    hi = n_rel(formula, cd, td, lam_um, T_NOMINAL + _HALF_STEP)
    n20 = n_rel(formula, cd, td, lam_um, T_NOMINAL)
    if lo is None or hi is None or n20 is None or n20 <= 1.0:
        return None, None
    dndt = (hi - lo) / (2.0 * _HALF_STEP) * 1e6
    gamma = None if not tce else dndt / (n20 - 1.0) - float(tce)
    return dndt, gamma
