"""tools/_wfd_gauge.py -- the vector tolerancing gauge's numeric core. Pure numpy; NO engine import.

CONTRACT FOR THE CALLERS (``_wfd_acquire`` builds the pack, ``_wfd_run`` serves the result)
------------------------------------------------------------------------------------------
Every public function returns a refusal dict ``{"ok": False, "error_family", "message"}`` instead of raising; test
``isinstance(x, dict) and x.get("ok") is False``. ``load_pack(doc)`` returns a ``Pack`` or a refusal.

Pack (``wfd_pack v1``, amended; only what the core reads is validated, extra metadata is ignored):
  ``zernike {terms: T}``, ``fields [{hx, hy, weight}]``, ``waves [{um, weight, primary}]``, ``z0 [F][W][T]``,
  ``native {nominal_criterion}``, ``lens {sha256, topology_digest}``, ``budget {rule_id, digest}``,
  ``composition {variant_id}``, ``bfl0``, ``symmetry {partners, mirror_sign, rot_sign}``,
  ``rows [{key, code, lo, hi, mode: edit|fold, width, z_lo?, z_hi?, bfl_lo?, bfl_hi?, native {w_lo, w_hi}}]``,
  ``columns {focus {h, z_lo, z_hi}, push_x? {r, z_lo, z_hi}, push_y?, tilt_x? {r, ...}, tilt_y?}`` (the pre-amendment
  top-level ``refocus`` is read as ``columns.focus``; any other column name refuses ``gauge_input``; ``COMP_LABELS`` is the
  one table), ``limits {focus: [lo, hi], push: r, tilt: r}`` (``evaluate`` only; ``push`` is read for the push labels and
  ``tilt`` for the tilt labels, ``airgap`` for the gap column, each present when its columns are).
  An air-gap call adds ``columns.airgap {r, z_lo, z_hi, nonlinearity}`` (the gap carrier at nominal -/+ r), ``limits.airgap = r``,
  ``airgap {surface, travel_mm, nominal_lde, carrier}`` and per row ``gap_move`` (+1 when the row's own thickness cell is the gap
  carrier, -1 when its adjust cell is; absent = 0). The gap's bound is judged on the ABSOLUTE offset ``e = d + X @ gap_move``
  (the native rule); ``result["push_flags"]`` / ``result["gap_flags"]`` are two of the four flag sets whose OR is ``result["at_bound"]`` (the third, ``result["straddle_flags"]``, is a failed straddle; the fourth, ``result["certified_flags"]``, a draw the certificate proves at a fail limit).
  Row arrays are ``[F][W][T]`` lists (``null`` on an absent side). Fold rows carry ``native`` readings (criterion in
  waves at lo / hi); their quadratic is built here (``fold_rms2``).

``evaluate(...)`` returns a dict with, beside the served keys, ``_arrays`` (numpy: ``worst`` (n,), ``field_rms``
(n,F) of the user fields, ``image_rms`` (n,Ni) of their -y and +-x images (0.2.8 commit 2: ``stacked_quad``, ONE compensator set over the
user fields and the images; Ni is 3 per off-axis user field, in ``image_fields`` order), ``at_bound`` (n,)) which the caller MUST pop before serving; ``store_put(result)`` keeps those arrays under
``result["gauge"]["id"]`` (``"gauge-"`` prefix, ``STORE_MAX = 16`` slots) and ``paired(res_a, res_b)`` reads two
results that still carry ``_arrays`` (use ``store_get``); they pair only on one ``gauge.field_table`` (the user fields' ``[hx, hy]``), else
``reason: "fields"``. ``result["values"]`` / ``result["at_bound"]`` are the
per-trial worst-field values and push- or tilt-bound flags (``FAIL_LABELS``; a focus bound does not fail) as lists, for ``tolerance_run._mc_yield_block`` (not imported
here). ``result["yield_stats"]`` is the ``_tolerance_pick.stats`` dict, ``result["per_field"]`` the served block.
The ``nominal`` is the worst-field RMS at d = 0.

``result["gauge"]["compensators"]`` is the sorted ``[label, lo, hi]`` rows of the solved columns, focus included: two results
with different sets (or a set missing on either side) never pair; ``paired`` reports ``reason: "compensator"`` and serves no
verdict or diff block. A pack with a push also carries ``result["gauge"]["push_group"]`` (the ``cb_group`` key the push moves;
a refocus-only result has no such key): two pushes on different groups never pair, whatever their limits.
"""
import hashlib
import json
import math
import zlib
from collections import OrderedDict

import numpy as np

from . import _tolerance_common as _tc
from . import _tolerance_pick as _pick

SCHEMA = "wfd_pack v1"
SEED = 20261107
MODEL_ORDER = 1                          # 2 only when a rung record admits it, in the same commit
MODEL_REV = 3                            # 1 = clip, +y fields (every number recorded up to 0.2.7); 2 = box solve; 3 = box + images
REFOCUS_OBJECTIVE = "worst_field"        # or "composite"; reported as gauge.refocus_objective
OBJECTIVES = ("worst_field", "composite")
STORE_MAX = 16
STORE_PREFIX = "gauge-"
SAT_REL = _tc.SAT_REL
GAP_TOL = 1e-7                           # waves^2, duality gap of the minimax solve
MAX_ITER = 200
STRAGGLER_ITER = 5000                    # extra iterations for the draws still over tolerance after MAX_ITER (E6)
NEG_EPS = 1e-12                          # total RMS^2 below -NEG_EPS waves^2 is an invalid model
FOLD_WARN, FOLD_REFUSE = 0.05, 0.10
DELTA0_WARN, DELTA0_REFUSE = 0.003, 0.05
# DELTA0_FLOOR_RMS2 admits a gap at ANY relative error (D45): a fit over DELTA0_REFUSE is still admitted when its
# absolute gap is at or under the floor; acquire then warns ``composite_floor_admitted``. The rule itself is unchanged.
DELTA0_FLOOR_RMS2 = 2e-4                 # waves^2; a composite gap this small is admitted at any rel
DELTA0_THRESHOLD_FRAC = 0.1              # evaluate refuses an admitted |delta0_rms2| above this share of threshold^2 (item 1)
# the way-forward both gauge_composite_off refusals end with (one string so the two cannot drift)
SENSITIVITY_WAY_FORWARD = "this lens's nominal is outside the gauge's model: use mode=\"sensitivity\" for its nominal reading."
MAX_TRIALS = 200000
N_SIGMA = 2.0
COMPOSITION = "own_drop"
P1B_HELDOUT_REL = 0.0205
# the ONE bias note (D47), signed per cause; _wfd_run serves this very string
BIAS_NOTE = ("own_drop was graded on the 10x start only (held-out error 2.05 % relative). Per cause: the Zernike norm runs "
             "above the polychromatic RWCE on tilted states, so that term makes the yield read low; the fold is charged "
             "uniformly across fields, which makes the worst-field yield read high by about 1-2 points on the measured 10x. "
             "The net direction is not measured.")
PUSH_LABELS = ("push_x", "push_y")
TILT_LABELS = ("tilt_x", "tilt_y")
AIRGAP_LABEL = "airgap"
COMP_LABELS = ("focus",) + PUSH_LABELS + TILT_LABELS + (AIRGAP_LABEL,)      # the one table of compensator columns, in pack order
COMP_LIMIT = {"focus": "focus", "push_x": "push", "push_y": "push", "tilt_x": "tilt", "tilt_y": "tilt",
              AIRGAP_LABEL: "airgap"}                    # label -> limits key
PUSH_FAIL_LABELS = PUSH_LABELS + TILT_LABELS             # the labels of the push flag set
FAIL_LABELS = PUSH_FAIL_LABELS + (AIRGAP_LABEL,)         # a draw at a push, tilt or gap bound fails; a focus bound does not

AIRGAP_NEAR_FOCUS = 0.05                                 # sin of the gap-focus angle below which the gap adds < 5 % beyond refocus
AIRGAP_NONLINEAR = 0.05                                  # the gap column's nonlinearity above which the model warns
PAR_LABEL = {1: "push_x", 2: "push_y", 3: "tilt_x", 4: "tilt_y"}   # coordinate-break Par# -> column label
FAMILY_INPUT, FAMILY_PARAM, FAMILY_SCOPE = "gauge_input", "gauge_param", "gauge_scope"
FAMILY_FOLD, FAMILY_SYM, FAMILY_COMPOSITE = "gauge_fold_too_large", "gauge_not_symmetric", "gauge_composite_off"
FAMILY_SOLVE, FAMILY_MODEL = "gauge_solve", "gauge_model_invalid"


def refuse(family, message, reason=None):
    out = {"ok": False, "error_family": family, "message": message}
    if reason is not None:
        out["reason"] = reason
    return out


def _safe(fn):
    """The module contract: a public function never raises; an unexpected error is a ``gauge_model_invalid`` refusal."""
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:                                       # noqa: BLE001 -- the contract
            return {"ok": False, "error_family": FAMILY_MODEL,
                    "message": "%s failed: %s: %s" % (fn.__name__, type(exc).__name__, exc)}
    wrapper.__name__, wrapper.__doc__ = fn.__name__, fn.__doc__
    return wrapper


def is_refusal(x):
    return isinstance(x, dict) and x.get("ok") is False


def _fin(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


# --------------------------------------------------------------------------- the report's percentile rule
def percentile_from_sorted(sorted_vals, p):
    """The report's percentile of an ascending array: ``(x_k + x_{k+1}) / 2`` at an integer ``k = p n / 100``."""
    n = len(sorted_vals)
    k = p / 100.0 * n
    k_int = int(round(k))
    if abs(k - k_int) < 1e-6:
        if k_int < 1:
            return float(sorted_vals[0])
        if k_int >= n:
            return float(sorted_vals[n - 1])
        return 0.5 * (float(sorted_vals[k_int - 1]) + float(sorted_vals[k_int]))
    return float(sorted_vals[min(n, max(1, math.ceil(k))) - 1])


# --------------------------------------------------------------------------- the Standard Zernike pieces (ported)
def noll_nm(j):
    if j < 1:
        raise ValueError("Noll index starts at 1")
    n = 0
    while j > (n + 1) * (n + 2) // 2:
        n += 1
    k = j - n * (n + 1) // 2 - 1
    ms = []
    for m in range(n % 2, n + 1, 2):
        ms += [m] if m == 0 else [m, m]
    return n, ms[k]


def radial(n, m, rho):
    out = np.zeros_like(rho, dtype=float)
    for s in range((n - m) // 2 + 1):
        coef = ((-1) ** s) * math.factorial(n - s) / (
            math.factorial(s) * math.factorial((n + m) // 2 - s) * math.factorial((n - m) // 2 - s))
        out = out + coef * rho ** (n - 2 * s)
    return out


def zernike_standard(j, rho, phi):
    rho, phi = np.asarray(rho, float), np.asarray(phi, float)
    n, m = noll_nm(j)
    if m == 0:
        return math.sqrt(n + 1) * radial(n, 0, rho)
    trig = np.cos(m * phi) if j % 2 == 0 else np.sin(m * phi)
    return math.sqrt(2 * (n + 1)) * radial(n, m, rho) * trig


def pupil_nodes(rings=6, arms=24):
    """Gauss-Legendre nodes in rho^2 x equispaced arms: ``(rho, phi, weight)``, weights summing to 1."""
    x, w = np.polynomial.legendre.leggauss(rings)
    u, wu = 0.5 * (x + 1.0), 0.5 * w
    return (np.repeat(np.sqrt(u), arms), np.tile(2.0 * np.pi * np.arange(arms) / arms, rings),
            np.repeat(wu, arms) / arms)


def zernike_matrix(terms, rho, phi):
    return np.stack([zernike_standard(j, rho, phi) for j in range(1, terms + 1)], axis=1)


def project_standard(opd, rho, phi, wt, terms):
    return (zernike_matrix(terms, rho, phi) * (np.asarray(wt)[:, None] * np.asarray(opd)[:, None])).sum(axis=0)


def rss_from(coefs, n_from=4, n_to=None):
    hi = len(coefs) if n_to is None else min(n_to, len(coefs))
    return math.sqrt(sum(float(c) * float(c) for c in coefs[n_from - 1:hi]))


# --------------------------------------------------------------------------- keys and widths
def row_key(identity):
    """'TYPE|s|s2|param': integers in original surface numbering, '-' for None; 13 and 13.0 give one string."""
    def part(v):
        if v is None:
            return "-"
        if isinstance(v, float) and v == int(v):
            return str(int(v))
        return str(v)
    t = list(identity) + [None] * (4 - len(identity))
    return "|".join(part(v) for v in t[:4])


def row_width_class(lo, hi):
    if not (_fin(lo) and _fin(hi)) or lo > hi:
        return "malformed"
    if lo == hi:
        return "zero" if lo == 0 else "fixed"
    if not (lo <= 0 <= hi):
        return "malformed"
    if lo == 0 or hi == 0:
        return "one_sided"
    return "two_sided"


def fit_term(lo, d_lo, hi, d_hi):
    """``(a, b, mode)`` of ``c(x) = a x + b x^2`` through (lo, d_lo), (0, 0), (hi, d_hi); one bound at 0 is linear."""
    if lo == 0.0 and hi == 0.0:
        return 0.0, 0.0, "zero_width"
    if lo == 0.0:
        return d_hi / hi, 0.0, "linear_one_sided"
    if hi == 0.0:
        return d_lo / lo, 0.0, "linear_one_sided"
    det = lo * hi * (hi - lo)
    return (d_lo * hi * hi - d_hi * lo * lo) / det, (lo * d_hi - hi * d_lo) / det, "quadratic"


# --------------------------------------------------------------------------- the pack
class Pack:
    """A validated pack: numpy arrays plus the row dicts. Built only by ``load_pack``."""


def _arr(x, shape, what):
    try:
        a = np.asarray(x, dtype=float)
    except (TypeError, ValueError):
        return refuse(FAMILY_INPUT, "%s is not a numeric array" % what)
    if a.shape != shape:
        return refuse(FAMILY_INPUT, "%s has shape %s, expected %s" % (what, a.shape, shape))
    if not np.isfinite(a).all():
        return refuse(FAMILY_INPUT, "%s holds a non-finite value" % what)
    return a


def _column(doc_col, shape, name, pr):
    if not isinstance(doc_col, dict):
        return refuse(FAMILY_INPUT, "columns.%s is not an object" % name)
    step = doc_col.get("h" if name == "focus" else "r")
    if not _fin(step) or step <= 0:
        return refuse(FAMILY_INPUT, "columns.%s step is missing or not positive" % name)
    zl, zh = _arr(doc_col.get("z_lo"), shape, name + ".z_lo"), _arr(doc_col.get("z_hi"), shape, name + ".z_hi")
    for z in (zl, zh):
        if is_refusal(z):
            return z
    return (zh - zl) / (2.0 * step)


def load_pack(doc, expect_lens_sha=None):
    """Validate ``doc`` (a ``wfd_pack v1`` dict) and return a ``Pack`` or a ``gauge_input`` refusal."""
    try:
        return _load_pack(doc, expect_lens_sha)
    except Exception as exc:                                               # the contract: never raise
        return refuse(FAMILY_INPUT, "the pack could not be read: %s: %s" % (type(exc).__name__, exc))


def _load_pack(doc, expect_lens_sha):
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        return refuse(FAMILY_INPUT, "the pack schema is not %r" % SCHEMA)
    terms = (doc.get("zernike") or {}).get("terms")
    fields, waves = doc.get("fields"), doc.get("waves")
    if not (isinstance(terms, int) and not isinstance(terms, bool) and terms >= 4):
        return refuse(FAMILY_INPUT, "zernike.terms is missing or below 4")
    if not (isinstance(fields, list) and fields and isinstance(waves, list) and waves):
        return refuse(FAMILY_INPUT, "fields and waves must be non-empty lists")
    F, W = len(fields), len(waves)
    shape = (F, W, terms)
    z0 = _arr(doc.get("z0"), shape, "z0")
    if is_refusal(z0):
        return z0
    for what, items, keys in (("fields", fields, ("hx", "hy", "weight")), ("waves", waves, ("um", "weight"))):
        for i, it in enumerate(items):
            if not (isinstance(it, dict) and all(_fin(it.get(k)) for k in keys)):
                return refuse(FAMILY_INPUT, "%s[%d] lacks finite %s" % (what, i, "/".join(keys)))
    wgt = np.array([float(w["weight"]) for w in waves])
    if (wgt < 0).any() or wgt.sum() <= 0:
        return refuse(FAMILY_INPUT, "wave weights must be non-negative with a positive sum")
    fw = np.array([float(f["weight"]) for f in fields])
    if (fw < 0).any() or fw.sum() <= 0:
        return refuse(FAMILY_INPUT, "field weights must be non-negative with a positive sum")
    lens = doc.get("lens") or {}
    if expect_lens_sha is not None and lens.get("sha256") != expect_lens_sha:
        return refuse(FAMILY_INPUT, "the pack lens digest does not match the loaded lens")
    nominal = (doc.get("native") or {}).get("nominal_criterion")
    if not (_fin(nominal) and nominal >= 0):
        return refuse(FAMILY_INPUT, "native.nominal_criterion is missing or not a finite non-negative number")
    rows = doc.get("rows")
    if not isinstance(rows, list):
        return refuse(FAMILY_INPUT, "rows is not a list")
    K = len(rows)
    zlo, zhi = np.full((K,) + shape, np.nan), np.full((K,) + shape, np.nan)
    fix_a, fix_b, fix_c = np.zeros(K), np.zeros(K), np.zeros(K)
    keys, seen, modes, pair_demoted = [], set(), [], []
    by_key = {r["key"]: r for r in rows if isinstance(r, dict) and isinstance(r.get("key"), str)}
    for i, r in enumerate(rows):
        if not isinstance(r, dict) or not isinstance(r.get("key"), str):
            return refuse(FAMILY_INPUT, "rows[%d] has no string key" % i)
        key, lo, hi = r["key"], r.get("lo"), r.get("hi")
        if key in seen:
            return refuse(FAMILY_INPUT, "row %s appears twice" % key)
        seen.add(key)
        keys.append(key)
        width = row_width_class(lo, hi)
        if width == "malformed":
            return refuse(FAMILY_INPUT, "row %s: malformed width (lo=%r, hi=%r; the bounds must be finite, ordered "
                                        "and bracket 0)" % (key, lo, hi))
        if r.get("width") != width or r.get("mode") not in ("edit", "fold"):
            return refuse(FAMILY_INPUT, "row %s: width %r / mode %r disagree with (lo, hi) = (%r, %r)"
                          % (key, r.get("width"), r.get("mode"), lo, hi))
        mode = r["mode"]
        if mode == "edit" and key.split("|")[0] in _IMAGE_ROW_CODES and (by_key.get(_row_partner(key)) or {}).get("mode") == "fold":
            mode = "fold"                  # a pair is rotated as a pair: one row folded charges both as fold (a scalar), never half a pair
            pair_demoted.append(key)
        modes.append(mode)
        if mode == "edit":
            need = {"two_sided": ("z_lo", "z_hi"), "one_sided": ("z_hi",) if lo == 0 else ("z_lo",),
                    "fixed": ("z_lo",), "zero": ()}[width]
            for side in ("z_lo", "z_hi"):
                if side in need:
                    a = _arr(r.get(side), shape, "row %s %s" % (key, side))
                    if is_refusal(a):
                        return a
                    (zlo if side == "z_lo" else zhi)[i] = a
            if width == "fixed":
                zhi[i] = zlo[i]
        else:
            nat = r.get("native") or {}
            need = {"two_sided": ("w_lo", "w_hi"), "one_sided": ("w_hi",) if lo == 0 else ("w_lo",),
                    "fixed": ("w_lo",), "zero": ()}[width]
            if not all(_fin(nat.get(k)) for k in need):
                return refuse(FAMILY_INPUT, "fold row %s lacks finite native readings %s%s" % (key, list(need), (
                    " (its partner %s is a fold row, so the pair is charged as fold together)" % _row_partner(key)) if key in pair_demoted else ""))
            d_lo = (nat["w_lo"] ** 2 - nominal ** 2) if "w_lo" in need else 0.0
            d_hi = (nat["w_hi"] ** 2 - nominal ** 2) if "w_hi" in need else 0.0
            if width == "fixed":
                fix_c[i] = d_lo
            elif width != "zero":
                fix_a[i], fix_b[i], _ = fit_term(float(lo), d_lo, float(hi), d_hi)
    p = Pack()
    p.doc, p.keys, p.rows = doc, keys, rows
    p.F, p.W, p.T, p.K = F, W, terms, K
    p.fields, p.waves = fields, waves
    p.wave_w = wgt / wgt.sum()
    p.field_w = fw / fw.sum()
    p.z0, p.zlo, p.zhi = z0, zlo, zhi
    p.lo = np.array([float(r["lo"]) for r in rows])
    p.hi = np.array([float(r["hi"]) for r in rows])
    p.width = [r["width"] for r in rows]
    p.mode = modes                                                       # the effective modes: a pair with one fold row is fold in both
    p.pair_demoted = pair_demoted
    p.fold_a, p.fold_b, p.fold_c = fix_a, fix_b, fix_c
    p.nominal = float(nominal)
    p.bfl0 = float(doc["bfl0"]) if _fin(doc.get("bfl0")) else 0.0
    p.bfl_lo = np.array([float(r["bfl_lo"]) if _fin(r.get("bfl_lo")) else np.nan for r in rows])
    p.bfl_hi = np.array([float(r["bfl_hi"]) if _fin(r.get("bfl_hi")) else np.nan for r in rows])
    p.gap_move = np.array([float(r["gap_move"]) if _fin(r.get("gap_move")) else 0.0 for r in rows])
    cols = dict(doc.get("columns") or {})
    if "focus" not in cols and isinstance(doc.get("refocus"), dict):
        cols["focus"] = doc["refocus"]
    unknown = sorted(repr(k) for k in cols if k not in COMP_LABELS)
    if unknown:
        return refuse(FAMILY_INPUT, "the pack carries unknown compensator column(s) %s; the gauge solves %s only"
                      % (unknown, list(COMP_LABELS)))
    labels, vecs = [], []
    for name in COMP_LABELS:
        if name in cols:
            c = _column(cols[name], shape, name, p)
            if is_refusal(c):
                return c
            labels.append(name)
            vecs.append(c)
    if not labels:
        return refuse(FAMILY_INPUT, "the pack has no compensator column (columns.focus is required)")
    p.comp_labels = labels
    p.C = np.stack(vecs, axis=-1)                                       # (F, W, T, p)
    p.limits = doc.get("limits") or {}
    p.topology_digest = lens.get("topology_digest")
    p.rule_id = (doc.get("budget") or {}).get("rule_id")
    p.variant_id = (doc.get("composition") or {}).get("variant_id")
    if p.variant_id not in (None, COMPOSITION):
        return refuse(FAMILY_INPUT, "the pack names composition %r; this gauge computes %r only" % (p.variant_id, COMPOSITION))
    sym = doc.get("symmetry") or {}
    p.partners = [list(x) for x in (sym.get("partners") or [])]
    p.mirror_sign = dict(sym.get("mirror_sign") or {})
    p.rot_sign = dict(sym.get("rot_sign") or {})
    p.sha = hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
    p.G = _quad_form(p.wave_w, terms)
    return p


def _quad_form(om, T):
    """G (W*T, W*T) with ``own_drop``: rms2 = sum_w om_w sum_{n>=4} c_wn^2 + sum_w om_w |tau_w - tau_bar|^2."""
    W = len(om)
    G = np.zeros((W * T, W * T))
    for w in range(W):
        for n in range(3, T):
            G[w * T + n, w * T + n] += om[w]
    M = np.diag(om) - np.outer(om, om)
    for c in (1, 2):                                                    # Z2, Z3 (0-based 1, 2)
        for w in range(W):
            for w2 in range(W):
                G[w * T + c, w2 * T + c] += M[w, w2]
    return G


# --------------------------------------------------------------------------- draws
def draw_units(keys, n, seed=SEED, n_sigma=N_SIGMA):
    """(n, K) units in [-1, 1]: one stream per key, ``default_rng([seed, crc32(key)])``, truncated normal at +-n_sigma."""
    out = np.empty((n, len(keys)))
    for j, key in enumerate(keys):
        rng = np.random.default_rng([int(seed), zlib.crc32(str(key).encode("utf-8"))])
        z = rng.standard_normal(n)
        bad = np.abs(z) > n_sigma
        while bad.any():
            z[bad] = rng.standard_normal(int(bad.sum()))
            bad = np.abs(z) > n_sigma
        out[:, j] = z / n_sigma
    return out


def offsets(rows, U):
    """(n, K) physical offsets: centre + half * u (sigma = (hi - lo) / 4); fixed rows the constant lo; zero rows 0."""
    lo = np.array([float(r["lo"]) for r in rows])
    hi = np.array([float(r["hi"]) for r in rows])
    X = 0.5 * (lo + hi) + 0.5 * (hi - lo) * U
    const = np.array([r["width"] in ("fixed", "zero") for r in rows])
    return np.where(const[None, :], lo[None, :], X)


# --------------------------------------------------------------------------- Jacobian, vectors, RMS^2
def jacobian(pack, order):
    """``(J (F,W,T,K), H (F,W,T,K) | None, k (K,), C (F,W,T,p))``; rows that are folded, fixed or zero have J = 0."""
    F, W, T, K = pack.F, pack.W, pack.T, pack.K
    J = np.zeros((F, W, T, K))
    H = np.zeros((F, W, T, K)) if order == 2 else None
    k = np.zeros(K)
    for i in range(K):
        if pack.mode[i] != "edit":
            continue
        lo, hi, wd = pack.lo[i], pack.hi[i], pack.width[i]
        if wd == "two_sided":
            dl, dh = pack.zlo[i] - pack.z0, pack.zhi[i] - pack.z0
            if order == 2:
                a, b, _ = fit_term(lo, dl, hi, dh)
                J[..., i], H[..., i] = a, 2.0 * b
            else:
                J[..., i] = (pack.zhi[i] - pack.zlo[i]) / (hi - lo)
            bl, bh = pack.bfl_lo[i], pack.bfl_hi[i]
            k[i] = (bh - bl) / (hi - lo) if math.isfinite(bh - bl) else 0.0
        elif wd == "one_sided":
            b, z, bf = (hi, pack.zhi[i], pack.bfl_hi[i]) if lo == 0 else (lo, pack.zlo[i], pack.bfl_lo[i])
            J[..., i] = (z - pack.z0) / b
            k[i] = (bf - pack.bfl0) / b if math.isfinite(bf) else 0.0
    return J, H, k, pack.C


def _fixed_dz(pack):
    dz = np.zeros((pack.F, pack.W, pack.T))
    for i in range(pack.K):
        if pack.mode[i] == "edit" and pack.width[i] == "fixed":
            dz += pack.zlo[i] - pack.z0
    return dz


def field_vectors(pack, X, *, order):
    """(n, F, W, T): z0 + sum over fixed rows of dz + X J [+ 1/2 H x^2]. No compensator, no fold."""
    J, H, _k, _C = jacobian(pack, order)
    Z = pack.z0[None] + _fixed_dz(pack)[None] + np.einsum("nk,fwtk->nfwt", X, J)
    if H is not None:
        Z = Z + 0.5 * np.einsum("nk,fwtk->nfwt", X * X, H)
    return Z


def refocus_vectors(pack, X, Z):
    """Z + (X.k) * C_focus: the paraxial refocus of the row-gate comparison (dt = X.k through the focus column). It is
    NOT used by ``evaluate``, which solves its compensators per draw."""
    if "focus" not in pack.comp_labels:
        return refuse(FAMILY_INPUT, "the pack has no focus column")
    k = jacobian(pack, 1)[2]
    dt = X @ k
    return Z + dt[:, None, None, None] * pack.C[..., pack.comp_labels.index("focus")][None]


def poly_rms2(pack, Z):
    """(n, F): the ``own_drop`` polychromatic RMS^2 of the vectors only. Pure in Z; no fold."""
    z = np.asarray(Z, float)
    flat = z.reshape(z.shape[0], z.shape[1], -1)
    return np.einsum("nfi,ij,nfj->nf", flat, pack.G, flat)


def fold_rms2(pack, X):
    """(n,): sum over the fold rows of c2_i(x_i) at the identity draw; the ONLY place the fold is computed."""
    m = np.array([md == "fold" for md in pack.mode])
    if not m.any():
        return np.zeros(X.shape[0])
    x = X[:, m]
    return (pack.fold_a[m] * x + pack.fold_b[m] * x * x + pack.fold_c[m]).sum(axis=1)


def field_rms2(pack, X, Z):
    """(n, F): ``poly_rms2(Z)`` plus the fold, the per-user-field RMS^2 the worst-field criteria read."""
    return poly_rms2(pack, Z) + fold_rms2(pack, X)[:, None]


def _symmetry_images(pack, X):
    keys = {k: i for i, k in enumerate(pack.keys)}
    mir = X.copy()
    for k, s in pack.mirror_sign.items():
        if k in keys:
            mir[:, keys[k]] = s * X[:, keys[k]]
    rot, inv = X.copy(), X.copy()
    for kx, ky in pack.partners:
        if kx in keys and ky in keys:
            ix, iy = keys[kx], keys[ky]
            sx, sy = pack.rot_sign.get(kx, 1), pack.rot_sign.get(ky, 1)
            rot[:, ix], rot[:, iy] = sx * X[:, iy], sy * X[:, ix]
            inv[:, ix], inv[:, iy] = sy * X[:, iy], sx * X[:, ix]
    return mir, rot, inv


def composite(pack, X, Z_fn):
    """(n,) composite RMS^2, rule ``rot4/rms/points``: axis once, off-axis fields four times (identity, mirror,
    +/- rotation by the signed permutations of ``pack.symmetry``); the fold once; delta0 (if any) once."""
    mir, rot, inv = _symmetry_images(pack, X)
    on_axis = np.array([_on_axis(f) for f in pack.fields])
    acc = poly_rms2(pack, Z_fn(X)).sum(axis=1)
    cnt = float(pack.F)
    for img in (mir, rot, inv):
        acc = acc + poly_rms2(pack, Z_fn(img))[:, ~on_axis].sum(axis=1)
        cnt += float((~on_axis).sum())
    d0 = (pack.doc.get("composite") or {}).get("delta0_rms2")
    return acc / cnt + fold_rms2(pack, X) + (float(d0) if _fin(d0) else 0.0)


def delta0(pack, composite_rms2_nominal):
    """The nominal match rule: ``(delta0_rms2 | None, verdict)``; verdict 'ok' (<= 0.3 %), 'offset' (<= 5 %, or any
    relative gap whose absolute gap ``|nat^2 - comp^2|`` is <= ``DELTA0_FLOOR_RMS2`` waves^2) or a refusal (both over).

    ``composite_rms2_nominal`` is the RAW (unclamped, possibly negative) nominal composite RMS^2: the relative gap takes
    its square root clamped at 0, the absolute gap and the returned offset use the raw value (item 2). An
    admitted offset is later judged by ``evaluate`` against ``DELTA0_THRESHOLD_FRAC`` of threshold^2."""
    nat = pack.nominal
    if nat <= 0:
        return None, refuse(FAMILY_COMPOSITE, "the native nominal criterion is zero")
    rel = abs(math.sqrt(max(composite_rms2_nominal, 0.0)) - nat) / nat
    if rel <= DELTA0_WARN:
        return None, "ok"
    gap = abs(nat * nat - composite_rms2_nominal)
    if rel <= DELTA0_REFUSE or gap <= DELTA0_FLOOR_RMS2:     # the floor arm admits a gap at any rel (D45)
        return nat * nat - composite_rms2_nominal, "offset"
    return None, refuse(FAMILY_COMPOSITE, "the gauge composite differs from the native nominal by %.1f %% (> %.0f %%) and "
                        "by %.2e waves^2 (> the %.0e waves^2 floor); %s"
                        % (100 * rel, 100 * DELTA0_REFUSE, gap, DELTA0_FLOOR_RMS2, SENSITIVITY_WAY_FORWARD))


def folded_share(pack):
    """``{share, top}``: share of sum dW^2 carried by the fold rows; dW^2 of a row = mean of its two native changes."""
    tot, fold, rank = 0.0, 0.0, []
    for i, r in enumerate(pack.rows):
        nat = r.get("native") or {}
        dw = [(nat[k] - pack.nominal) ** 2 for k in ("w_lo", "w_hi") if _fin(nat.get(k))]
        s = sum(dw) / len(dw) if dw else 0.0
        tot += s
        if pack.mode[i] == "fold":
            fold += s
            rank.append((s, pack.keys[i]))
    top = [k for _s, k in sorted(rank, reverse=True)[:5]]
    return {"share": fold / tot if tot > 0 else 0.0, "top": top}


# --------------------------------------------------------------------------- compensators (4.2)
def field_quad(pack, U, C):
    """``a (n,F), b (n,F,p), A (F,p,p)``: rms2_f(u + C d) = a + 2 b.d + d.A.d for the PSD form v.G.v."""
    n, F = U.shape[0], U.shape[1]
    Uf = U.reshape(n, F, -1)
    Cf = C.reshape(F, -1, C.shape[-1])
    GU = np.einsum("ij,nfj->nfi", pack.G, Uf)
    return (np.einsum("nfi,nfi->nf", Uf, GU), np.einsum("fip,nfi->nfp", Cf, GU),
            np.einsum("fip,ij,fjq->fpq", Cf, pack.G, Cf))


# --------------------------------------------------------------------------- image fields
IMAGES = ("mir", "rot", "inv")
# image column -> (source column, sign): the image's column d_label is sign * d_source of the one compensator vector. Assignment A
# (rot = (+h, 0), inv = (-h, 0)); the push rows were measured directly, the tilt rows through push_states (48/48; the table
# with the tilt rot and inv rows swapped fails 12). focus and the air gap are invariant.
COLUMN_IMAGE = {
    "focus": {"mir": ("focus", 1), "rot": ("focus", 1), "inv": ("focus", 1)},
    AIRGAP_LABEL: {"mir": (AIRGAP_LABEL, 1), "rot": (AIRGAP_LABEL, 1), "inv": (AIRGAP_LABEL, 1)},
    "push_x": {"mir": ("push_x", 1), "rot": ("push_y", -1), "inv": ("push_y", 1)},
    "push_y": {"mir": ("push_y", -1), "rot": ("push_x", 1), "inv": ("push_x", -1)},
    "tilt_x": {"mir": ("tilt_x", -1), "rot": ("tilt_y", -1), "inv": ("tilt_y", 1)},
    "tilt_y": {"mir": ("tilt_y", 1), "rot": ("tilt_x", 1), "inv": ("tilt_x", -1)},
}


def column_maps(labels):
    """``{image: (p, p) signed permutation P}`` over ``labels`` (pack column order), the image's compensator vector being ``P d``.
    A push or tilt column without its partner has no image: ValueError."""
    labels = list(labels)
    out = {}
    for img in IMAGES:
        P = np.zeros((len(labels), len(labels)))
        for i, lab in enumerate(labels):
            src, sign = COLUMN_IMAGE[lab][img]
            if src not in labels:
                raise ValueError("column %s has no image without column %s" % (lab, src))
            P[i, labels.index(src)] = float(sign)
        out[img] = P
    return out


def _nz(v):
    """A field coordinate as ``gauge.field_table`` serves it: rounded to 9 decimals, with no negative zero."""
    v = round(float(v), 9)
    return 0.0 if v == 0 else v


def _on_axis(field):
    """On the axis when both coordinates round to 0 at the 9 decimals the field table serves: the images, the field table and the
    pairing identity all read the same table, so a field at hy = 4e-10 is on-axis in all three (6e-10 rounds to 1e-9: off-axis in all)."""
    return _nz(field["hx"]) == 0.0 and _nz(field["hy"]) == 0.0


def _off_axis(fields):
    return [not _on_axis(f) for f in fields]


def orbit_reach(field):
    """``(reached, total)``: the distinct points the user field and its three images reach, and the distinct points of its symmetric
    orbit (the eight ``(+-hx, +-hy)`` and ``(+-hy, +-hx)``, fewer on an axis or a diagonal), at the table's 9 decimals."""
    hx, hy = float(field["hx"]), float(field["hy"])
    reached = {(_nz(hx), _nz(hy))} | {(i["hx"], i["hy"]) for i in image_fields([field])}
    orbit = {(_nz(sx * a), _nz(sy * b)) for a, b in ((hx, hy), (hy, hx)) for sx in (1, -1) for sy in (1, -1)}
    return len(reached), len(orbit)


def image_fields(fields):
    """``[{index, image, of_field, hx, hy}]`` for each off-axis user field, in stack order (mir, then rot, then inv, each over the
    off-axis fields): mir ``(hx, -hy)``, rot ``(hy, -hx)``, inv ``(-hy, hx)``. For a +y field: ``(0, -h)``, ``(+h, 0)``, ``(-h, 0)``."""
    off = _off_axis(fields)
    out = []
    for img in IMAGES:
        for f, (o, fl) in enumerate(zip(off, fields)):
            if not o:
                continue
            hx, hy = float(fl["hx"]), float(fl["hy"])
            x, y = {"mir": (hx, -hy), "rot": (hy, -hx), "inv": (-hy, hx)}[img]
            out.append({"index": len(out), "image": img, "of_field": f, "hx": _nz(x), "hy": _nz(y)})
    return out


def stacked_quad(pack, X, Z, order, maps, same_z=False):
    """``(a (n,Ft), b (n,Ft,p), A (Ft,p,p), src (Ft,))``: the user fields first, then the off-axis fields of mir, rot and inv. Image
    ``k`` uses ``field_vectors(pack, img_k(X))``, then ``b -> b P_k`` and ``A -> P_k^T A P_k`` (its quadratic in the ONE shared compensator
    vector ``d``). ``src`` is each column's user field. Each image's vectors are dropped after its quadratic. ``same_z``: every image
    reads ``Z`` itself (the X = 0 nominal, where every image state is the nominal)."""
    a, b, A = field_quad(pack, Z, pack.C)
    sel = np.array(_off_axis(pack.fields), bool)
    aa, bb, AA, src = [a], [b], [A], list(range(pack.F))
    if sel.any():
        for img, Xi in zip(IMAGES, _symmetry_images(pack, X)):
            Zi = Z if same_z else field_vectors(pack, Xi, order=order)
            ai, bi, Ai = field_quad(pack, Zi, pack.C)
            P = maps[img]
            bi = np.einsum("nfq,qp->nfp", bi, P)
            Ai = np.einsum("qp,fqr,rs->fps", P, Ai, P)
            aa.append(ai[:, sel])
            bb.append(bi[:, sel])
            AA.append(Ai[sel])
            src += list(np.where(sel)[0])
            del Zi
    return np.concatenate(aa, 1), np.concatenate(bb, 1), np.concatenate(AA, 0), np.array(src, int)


_IMAGE_ROW_CODES = ("TSTX", "TSTY", "TEDX", "TEDY", "TETX", "TETY")
_IMAGE_PARTNER = {"TSTX": "TSTY", "TSTY": "TSTX", "TEDX": "TEDY", "TEDY": "TEDX", "TETX": "TETY", "TETY": "TETX"}


def _row_partner(key):
    """The partner row key of a tilt/decenter row key (same surfaces, the other axis)."""
    parts = key.split("|")
    return "|".join([_IMAGE_PARTNER[parts[0]]] + parts[1:])


def image_scope_rows(rows):
    """``None``, or the refusal for the tilt and decenter rows the image model cannot score (3.3). ``rows`` are dicts with
    ``key`` (``CODE|s|s2|param``), ``lo`` and ``hi``. For TSTX, TSTY, TEDX, TEDY, TETX and TETY: (1) each row needs its partner on the
    same surfaces, in either direction (``gauge_not_symmetric``); (2) neither row of a pair is fixed-width (``gauge_scope``,
    ``fixed_asymmetric_row``); (3) a pair with one zero-width row has two (``gauge_not_symmetric``). Rows of every mode count."""
    byk = {}
    for r in rows:
        parts = r["key"].split("|")
        if parts[0] in _IMAGE_ROW_CODES:
            byk[r["key"]] = (parts, row_width_class(r["lo"], r["hi"]))
    partner = _row_partner
    lone = sorted(k for k in byk if partner(k) not in byk)
    if lone:
        return refuse(FAMILY_SYM, "the rows %s have no partner (TSTX/TSTY, TEDX/TEDY, TETX/TETY) on the same surfaces; the image "
                      "fields rotate each row into its partner, so the gauge needs both" % lone)
    fixed = sorted(k for k, (_p, w) in byk.items() if w == "fixed")
    if fixed:
        return refuse(FAMILY_SCOPE, "the fixed-width tilt/decenter rows %s are not modelled at the image fields (a fixed row would be added "
                      "to every image unchanged); run it native or make them toleranced rows" % fixed, "fixed_asymmetric_row")
    lopsided = sorted(k for k, (_p, w) in byk.items() if (w == "zero") != (byk[partner(k)][1] == "zero"))
    if lopsided:
        return refuse(FAMILY_SYM, "the rows %s are zero-width against a partner that is not; a pair is rotated as a pair, so both "
                      "rows must have width or neither" % lopsided)
    return None


def symmetry_gaps(pack):
    """The tilt/decenter row keys whose map ``_symmetry_images`` would read from the pack's ``symmetry`` block and does not find:
    the pair in ``partners`` (either order), or the row's own entry in ``mirror_sign`` or ``rot_sign``. A missing entry is read as
    a sign of +1, so a block that omits one scores the row un-rotated and says nothing."""
    pairs = {frozenset(p) for p in pack.partners if len(p) == 2}
    return sorted(k for k in pack.keys if k.split("|")[0] in _IMAGE_ROW_CODES
                  and (k not in pack.mirror_sign or k not in pack.rot_sign or frozenset((k, _row_partner(k))) not in pairs))


def image_scope(pack):
    """``image_scope_rows`` on a loaded pack (a saved pack cannot pass the acquisition's refusal by), then, when the pack has an
    off-axis field (the only case the maps are read), a refusal (``gauge_not_symmetric``) for a tilt/decenter row whose map in the
    pack's ``symmetry`` block is missing (``symmetry_gaps``)."""
    bad = image_scope_rows([{"key": k, "lo": lo, "hi": hi} for k, lo, hi in zip(pack.keys, pack.lo, pack.hi)])
    if bad is not None or not any(_off_axis(pack.fields)):
        return bad
    gaps = symmetry_gaps(pack)
    if gaps:
        return refuse(FAMILY_SYM, "the pack's symmetry block has no complete map (partners, mirror_sign and rot_sign) for the rows %s; "
                      "without it their images would be scored un-rotated. Re-acquire the pack" % gaps)
    return None


def _dual(lam, a, b, A):
    S = np.einsum("nf,fpq->npq", lam, A)
    sb = np.einsum("nf,nfp->np", lam, b)
    d = -np.einsum("npq,nq->np", np.linalg.pinv(S, hermitian=True), sb)
    q = a + 2.0 * np.einsum("nfp,np->nf", b, d) + np.einsum("np,fpq,nq->nf", d, A, d)
    return d, q, (lam * q).sum(axis=1)


def _eg(a, b, A, tol=GAP_TOL, max_iter=MAX_ITER, straggler_iter=STRAGGLER_ITER):
    """``(d (n,p), q (n,F), g (n,), lam (n,F), iterations)``: min_d max_f q_f by the dual over the simplex, d(lam) =
    -pinv(sum lam A) sum lam b (minimum norm; no ridge), batched exponentiated-gradient ascent with a per-draw step search,
    at most ``max_iter`` iterations (past it only the draws still over ``tol`` are iterated, up to ``straggler_iter`` more),
    stop at gap ``max_f q_f - g`` <= ``tol``. The FREE solve; ``box_solve`` calls it on reduced problems."""
    n, F = a.shape
    lam = np.full((n, F), 1.0 / F)
    d, q, g = _dual(lam, a, b, A)
    eta = 1.0 / np.maximum(q.max(axis=1) - q.min(axis=1), 1e-12)
    it = 0
    for it in range(1, max_iter + straggler_iter + 1):      # past max_iter only the draws still over tol are iterated (E6)
        act = np.where(q.max(axis=1) - g > tol)[0]
        if act.size == 0:
            it -= 1
            break
        la, aa, ba = lam[act], a[act], b[act]
        qa, ga, ea = q[act], g[act], eta[act]
        best = None
        for k in (-2, 0, 2, 4):
            e = ea * 2.0 ** k
            new = la * np.exp(np.clip(e[:, None] * (qa - qa.max(axis=1, keepdims=True)), -60.0, 0.0))
            new = new / new.sum(axis=1, keepdims=True)
            d2, q2, g2 = _dual(new, aa, ba, A)
            if best is None:
                best = [new, d2, q2, g2, e]
            else:
                m = g2 > best[3]
                best = [np.where(m.reshape((-1,) + (1,) * (x.ndim - 1)), x, y)
                        for x, y in zip((new, d2, q2, g2, e), best)]
        ok = best[3] >= ga
        lam[act] = np.where(ok[:, None], best[0], la)
        d[act] = np.where(ok[:, None], best[1], d[act])
        q[act] = np.where(ok[:, None], best[2], qa)
        g[act] = np.where(ok, best[3], ga)
        eta[act] = np.where(ok, best[4], ea * 0.1)
    return d, q, g, lam, it


@_safe
def solve_comp(a, b, A, objective, weights=None, info=None, tol=GAP_TOL, max_iter=MAX_ITER, straggler_iter=STRAGGLER_ITER):
    """``(d (n,p), gap (n,))``, the FREE solve (no box). ``worst_field``: ``_eg``; the value is the primal max_f q_f(d(lam)).
    ``composite``: the weighted closed form (gap 0). A non-finite input is a ``gauge_solve`` refusal. ``info`` receives
    iterations. ``box_solve`` starts from it; ``_airgap_block`` reads ``nominal_shift_unbounded`` from it."""
    if objective not in OBJECTIVES:
        return refuse(FAMILY_PARAM, "unknown refocus objective %r" % (objective,))
    if not (np.isfinite(a).all() and np.isfinite(b).all() and np.isfinite(A).all()):
        return refuse(FAMILY_SOLVE, "the quadratic form holds a non-finite value; nothing can be solved")
    n, F = a.shape
    if objective == "composite":
        w = np.full(F, 1.0 / F) if weights is None else np.asarray(weights, float) / float(np.sum(weights))
        S = np.einsum("f,fpq->pq", w, A)
        sb = np.einsum("f,nfp->np", w, b)
        d = -sb @ np.linalg.pinv(S, hermitian=True).T
        if info is not None:
            info["iterations"] = 0
        return d, np.zeros(n)
    d, q, g, _lam, it = _eg(a, b, A, tol=tol, max_iter=max_iter, straggler_iter=straggler_iter)
    if info is not None:
        info["iterations"] = it
    return d, q.max(axis=1) - g


def comp_box(lim, n, gi=None, gm=None):
    """``(lo (n,p), hi (n,p))`` in d coordinates. ``lim`` is (p, 2) of (lo, hi). Column ``gi`` (the gap) is
    ``[lim_lo - gm_n, lim_hi - gm_n]`` (``[-t - gm_n, t - gm_n]``), because the gap's bound is judged on ``e = d + gm``
    (``clip_comp_offset``'s rule)."""
    lim = np.asarray(lim, float)
    lo = np.tile(lim[:, 0], (n, 1))
    hi = np.tile(lim[:, 1], (n, 1))
    if gi is not None:
        shift = np.asarray(gm, float).reshape(n)
        lo[:, gi] = lim[gi, 0] - shift
        hi[:, gi] = lim[gi, 1] - shift
    return lo, hi


def box_certificate(a, b, A, d, lam, lo, hi):
    """``(cert (n,) >= 0, g (n,p))``. ``cert`` is an upper bound on ``max_f q_f(d) - min over the box of max_f q_f`` for ANY
    feasible ``d`` and any ``lam`` on the simplex (the Lagrangian ``sum lam q`` is convex, so its linearisation at ``d``
    bounds it from below):

        L = sum_f lam_f q_f(d);  g = sum_f lam_f (2 b_f + 2 A_f d)
        cert = max_f q_f(d) - (L + sum_i min(g_i (lo_i - d_i), g_i (hi_i - d_i)))

    It is derived at no optimum, so a draw that left the loop at a blocked step is covered too."""
    q = a + 2.0 * np.einsum("nfp,np->nf", b, d) + np.einsum("np,fpq,nq->nf", d, A, d)
    L = (lam * q).sum(axis=1)
    g = np.einsum("nf,nfp->np", lam, 2.0 * b) + 2.0 * np.einsum("nf,fpq,nq->np", lam, A, d)
    box = np.minimum(g * (lo - d), g * (hi - d)).sum(axis=1)
    return np.maximum(q.max(axis=1) - (L + box), 0.0), g


def certified_at_limit(g, cert, lim, fail_cols):
    """``(n,) bool``: for some fail-labelled column ``i``, ``|g_i| r_i SAT_REL > cert``, with ``r_i = max(|lo_i|, |hi_i|)`` of
    that column's travel. Then no box optimum lies outside the ``SAT_REL`` band of the bound ``g_i`` pushes toward (outside
    it the linear bound exceeds the primal value by more than ``cert``), so the at-limit flag is proven even though the draw
    is over ``GAP_TOL``. A focus column is never a fail column."""
    lim = np.asarray(lim, float)
    out = np.zeros(g.shape[0], bool)
    for i in fail_cols:
        r = max(abs(lim[i, 0]), abs(lim[i, 1]))
        out |= np.abs(g[:, i]) * r * SAT_REL > cert
    return out


def round_cap(p):
    """The most rounds ``box_solve`` runs for ``p`` columns (one module-level function, so a test can force a small cap)."""
    return 6 * p + 6


def _qvals(a, b, A, d):
    return a + 2.0 * np.einsum("nfp,np->nf", b, d) + np.einsum("np,fpq,nq->nf", d, A, d)


@_safe
def box_solve(a, b, A, lo, hi, objective=REFOCUS_OBJECTIVE, weights=None, info=None, tol=GAP_TOL,
              max_iter=MAX_ITER, straggler_iter=STRAGGLER_ITER):
    """``(d (n,p) feasible, cert (n,), g (n,p))`` or a refusal: min_d max_f q_f(d) with ``lo <= d <= hi`` per draw.

    A primal active set with a blocking step (a feasible descent): start at ``d = clip(d_free)`` and pin each column the clip
    moved; each round, per group of draws with one pin pattern, solve the reduced minimax on the free columns (``_eg``, the
    pinned values folded into ``a`` and ``b``); a reduced solution outside the box is stepped toward from ``d`` to the first
    bound hit and that one column is pinned; one inside the box is accepted and the ONE pin whose multiplier has the wrong
    sign and whose predicted gain ``g_i^2 / (4 S_ii)`` exceeds ``0.1 tol`` is released; a draw with neither is done. At most
    ``round_cap(p)`` rounds. ``cert`` is ``box_certificate`` at each draw's last ``lam`` (one-hot on the worst field when no
    column is free). ``composite`` collapses to one weighted quadratic (F = 1). ``info`` receives ``rounds``, ``n_pinned``
    (draws with a pinned column at exit), ``n_released``, ``iterations``, ``n_active`` (draws still working at the cap)."""
    if objective not in OBJECTIVES:
        return refuse(FAMILY_PARAM, "unknown refocus objective %r" % (objective,))
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    if not (np.isfinite(a).all() and np.isfinite(b).all() and np.isfinite(A).all()
            and np.isfinite(lo).all() and np.isfinite(hi).all()):
        return refuse(FAMILY_SOLVE, "the quadratic form holds a non-finite value; nothing can be solved")
    if (lo > hi).any():
        return refuse(FAMILY_SOLVE, "the box is inverted (lo > hi on a column); no point is feasible")
    if objective == "composite":
        w = np.full(a.shape[1], 1.0 / a.shape[1]) if weights is None else np.asarray(weights, float) / float(np.sum(weights))
        a, b, A = (a * w).sum(axis=1)[:, None], np.einsum("f,nfp->np", w, b)[:, None, :], np.einsum("f,fpq->pq", w, A)[None]
    n, F = a.shape
    p = A.shape[-1]
    lo = np.broadcast_to(lo, (n, p)).copy()
    hi = np.broadcast_to(hi, (n, p)).copy()
    max_rounds = round_cap(p)
    rel_tol = 0.1 * tol
    d_free, _q, _g, lam, it0 = _eg(a, b, A, tol=tol, max_iter=max_iter, straggler_iter=straggler_iter)
    d = np.clip(d_free, lo, hi)
    s = np.where(d_free > hi, 1, np.where(d_free < lo, -1, 0))        # the working set: the columns the clip moved
    active = s.any(axis=1)                                            # a free solve inside the box is done
    n_rel, iters, rnd = 0, [it0], 0
    for rnd in range(1, max_rounds + 1):
        idx_all = np.where(active)[0]
        if idx_all.size == 0:
            rnd -= 1
            break
        pats, inv = np.unique(s[idx_all], axis=0, return_inverse=True)
        inv = np.asarray(inv).reshape(-1)
        dnew = d.copy()
        for gi_, pat in enumerate(pats):
            idx = idx_all[inv == gi_]
            fr = np.where(pat == 0)[0]
            pn = np.where(pat != 0)[0]
            v = d[idx][:, pn]
            dd = d[idx].copy()
            if fr.size:
                a1 = a[idx] + 2.0 * np.einsum("mfk,mk->mf", b[idx][:, :, pn], v) \
                    + np.einsum("mk,fkl,ml->mf", v, A[:, pn][:, :, pn], v)
                b1 = b[idx][:, :, fr] + np.einsum("fjk,mk->mfj", A[:, fr][:, :, pn], v)
                df, _qf, _gf, lf, it = _eg(a1, b1, A[:, fr][:, :, fr], tol=tol, max_iter=max_iter,
                                           straggler_iter=straggler_iter)
                iters.append(it)
                dd[:, fr] = df
            else:
                qq = _qvals(a[idx], b[idx], A, dd)
                lf = np.zeros((idx.size, F))
                lf[np.arange(idx.size), qq.argmax(axis=1)] = 1.0
            lam[idx] = lf
            dnew[idx] = dd
        ia = idx_all
        d0, d1 = d[ia], dnew[ia]
        step = d1 - d0
        eps = 1e-12 * np.maximum(1.0, np.maximum(np.abs(lo[ia]), np.abs(hi[ia])))
        outside = ((d1 > hi[ia] + eps) | (d1 < lo[ia] - eps)).any(axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):                      # the blocking step for the outside draws
            t_hi = np.where(step > 0, (hi[ia] - d0) / step, np.inf)
            t_lo = np.where(step < 0, (lo[ia] - d0) / step, np.inf)
        tcol = np.where(s[ia] != 0, np.inf, np.minimum(t_hi, t_lo))
        jblk = tcol.argmin(axis=1)
        tb = np.clip(tcol[np.arange(ia.size), jblk], 0.0, 1.0)
        dn_out = d0 + tb[:, None] * step
        snew = s[ia].copy()
        ob = np.where(outside)[0]
        snew[ob, jblk[ob]] = np.where(step[ob, jblk[ob]] > 0, 1, -1)
        dn_out[ob, jblk[ob]] = np.where(step[ob, jblk[ob]] > 0, hi[ia][ob, jblk[ob]], lo[ia][ob, jblk[ob]])
        dacc = np.clip(np.where(outside[:, None], dn_out, d1), lo[ia], hi[ia])
        la_ = lam[ia]                                                               # the KKT test for the accepted draws
        grad = np.einsum("nf,nfp->np", la_, 2.0 * b[ia]) + 2.0 * np.einsum("nf,fpq,nq->np", la_, A, dacc)
        Sii = np.maximum(np.einsum("npp->np", np.einsum("nf,fpq->npq", la_, A)), 1e-300)
        wrong = ((s[ia] > 0) & (grad > 0)) | ((s[ia] < 0) & (grad < 0))
        gain = np.where(wrong, grad * grad / (4.0 * Sii), 0.0)
        rel = (~outside) & (gain.max(axis=1) > rel_tol)
        j = gain.argmax(axis=1)
        snew[np.where(rel)[0], j[rel]] = 0
        n_rel += int(rel.sum())
        d[ia] = dacc
        s[ia] = snew
        active[ia] = outside | rel
    cert, g = box_certificate(a, b, A, d, lam, lo, hi)
    if not (np.isfinite(d).all() and np.isfinite(cert).all()):
        return refuse(FAMILY_SOLVE, "the box solve returned a non-finite value")
    if info is not None:
        info.update({"rounds": rnd, "n_pinned": int((s != 0).any(axis=1).sum()), "n_released": n_rel,
                     "iterations": max(iters), "n_active": int(active.sum())})
    return d, cert, g


def undetermined(primal, cert, at_bound, threshold):
    """(n,) bool: a draw over ``GAP_TOL`` whose value interval ``[primal - cert, primal]`` straddles threshold^2
    (``primal - cert <= threshold^2 < primal``) and that is not at a fail limit. ``primal`` is max_f q_f (an upper bound on
    the minimax value). A draw flagged at a fail limit fails whatever its value, so it is never undetermined.
    Such a draw FAILS (flagged and counted); it no longer refuses the call."""
    primal, cert = np.asarray(primal, float), np.asarray(cert, float)
    t2 = float(threshold) ** 2
    return (cert > GAP_TOL) & (primal - cert <= t2) & (primal > t2) & ~np.asarray(at_bound, bool)


def clip_comp(d, limits):
    """``(d_clipped, at_min, at_max)``; ``limits`` is (p, 2) of (lo, hi). A DOF is at a bound when
    ``d >= hi (1 - SAT_REL)`` / ``d <= lo (1 - SAT_REL)`` (the ``cpar_trial_bounds`` rule); the value is clipped."""
    lim = np.asarray(limits, float)
    lo, hi = lim[:, 0], lim[:, 1]
    at_max = d >= hi * (1.0 - SAT_REL)
    at_min = d <= lo * (1.0 - SAT_REL)
    return np.clip(d, lo, hi), at_min, at_max


def clip_comp_offset(d, limits, col, shift):
    """``clip_comp`` with column ``col`` judged on the ABSOLUTE offset ``e = d[:, col] + shift`` (the native air-gap rule: a
    thickness row on or adjusting the gap has already moved it by ``shift``); the other columns are ``clip_comp``'s. The returned
    column is ``clip(e) - shift``, the compensator's own move. ``col`` None is ``clip_comp``."""
    if col is None:
        return clip_comp(d, limits)
    e = np.array(d, float)
    e[:, col] = e[:, col] + shift
    dc, at_min, at_max = clip_comp(e, limits)
    dc[:, col] = dc[:, col] - shift
    return dc, at_min, at_max


def column_sin(pack, i, j):
    """The sine of the angle between compensator columns ``i`` and ``j`` in the field-summed G metric (sum over fields of
    ``u_f . G . v_f``); 0.0 when either column is zero."""
    Cf = pack.C.reshape(pack.F, -1, pack.C.shape[-1])
    u, v = Cf[..., i], Cf[..., j]
    uv, uu, vv = (float(np.einsum("fi,ij,fj->", x, pack.G, y)) for x, y in ((u, v), (u, u), (v, v)))
    if not (uu > 0 and vv > 0):
        return 0.0
    cos = uv / math.sqrt(uu * vv)
    return math.sqrt(max(0.0, 1.0 - cos * cos))


# --------------------------------------------------------------------------- criteria and statistics
def p90_se(values, at_bound=None):
    """``(hi - lo) / 4`` of ``_pick.p90_ci`` on the sorted values (a failed trial sorts as +inf, like P90*): the exact-rank
    band of the 0.9 order statistic. None when either band end is not finite (n below 36, or a failed trial
    at a band rank)."""
    if at_bound is not None:
        values = [math.inf if f else v for v, f in zip(values, at_bound)]
    lo, hi = _pick.p90_ci(sorted(float(v) for v in values))
    if lo is None or hi is None or not (math.isfinite(lo) and math.isfinite(hi)):
        return None
    return (hi - lo) / 4.0


def criteria(worst, at_bound, *, threshold):
    """The per-trial worst-field statistics: ``{stats, mean, std, best, worst, cumulative_probability, ses, tail}``. ``stats`` is ``_tolerance_pick.stats`` unchanged; the composite statistics are not part of the output."""
    vals, ab = [float(v) for v in worst], [bool(x) for x in at_bound]
    n = len(vals)
    st = _pick.stats(vals, ab, threshold)
    srt = np.sort(np.asarray(vals))
    mean, sd = float(srt.mean()), float(srt.std(ddof=1))
    tail = float(((np.asarray(vals) > 2.0 * threshold) | np.asarray(ab)).mean())
    p_y = st["yield"]
    return {"stats": st, "mean": mean, "std": sd, "best": float(srt[0]), "worst": float(srt[-1]),
            "cumulative_probability": {"%d%%" % p: percentile_from_sorted(srt, p) for p in (90, 80, 50, 20, 10)},
            "ses": {"yield": math.sqrt(p_y * (1 - p_y) / n), "tail": math.sqrt(tail * (1 - tail) / n),
                    "mean": sd / math.sqrt(n), "std": sd / math.sqrt(2 * (n - 1)), "p90_se": p90_se(vals, ab)},
            "tail": tail}


def per_field(rms_f, at_bound, fields, threshold, image_rms=None, images=None):
    """The served ``per_field`` block: one ``_tolerance_pick.stats`` call per user field; ``worst_field`` = the lowest
    yield (a tie goes to the higher P90). With ``images`` (``image_fields``) and their ``image_rms`` columns it adds ``images`` (the same
    entry, per image field, with its ``image`` and ``of_field``) and ``worst_image`` (None without an image)."""
    ab = [bool(x) for x in at_bound]

    def entry(col, head):
        s = _pick.stats([float(v) for v in col], ab, threshold)
        return dict(head, n_trials=s["n_trials"], n_pass=s["n_pass"], **{"yield": s["yield"]}, p90=s["p90"])
    out = [entry(rms_f[:, f], {"index": f, "hx": fields[f]["hx"], "hy": fields[f]["hy"]}) for f in range(rms_f.shape[1])]
    worst = min(range(len(out)), key=lambda i: (out[i]["yield"], -out[i]["p90"]))
    block = {"threshold": threshold, "fields": out, "worst_field": worst}
    if images is not None:
        imgs = [entry(image_rms[:, k], dict(im)) for k, im in enumerate(images)]
        block["images"] = imgs
        block["worst_image"] = (min(range(len(imgs)), key=lambda i: (imgs[i]["yield"], -imgs[i]["p90"])) if imgs else None)
    return _pick._clean(block)


def _image_warnings(pack):
    """The two image-model disclosures: a user field whose three images do not reach every distinct point of its symmetric orbit
    (the numbers are counted: a field on the y axis is complete, one on the x axis reaches 3 of 4, a generic one 4 of 8) and a folded
    tilt or decenter row (charged as a scalar, so its rotated images are not modelled)."""
    out = []
    short = [(f, orbit_reach(fl)) for f, fl in enumerate(pack.fields) if not _on_axis(fl)]
    short = [(f, r, o) for f, (r, o) in short if r < o]
    if short:
        out.append("image_orbit_incomplete: " + ", ".join(json.dumps(f) for f, _r, _o in short)
                   + "; the field and its three images reach fewer distinct symmetric points than the field has, the rest are not scored ("
                   + ", ".join("field %d: %d of %d" % t for t in short) + ")")
    demoted = [k for k, m in zip(pack.keys, pack.mode) if m == "fold" and k.split("|")[0] in _IMAGE_ROW_CODES]
    if demoted:
        out.append("image_demoted_asymmetric_rows: %s; a folded tilt or decenter row is charged as a scalar, so its rotated "
                   "images are not modelled" % ", ".join(demoted))
    return out


def _check_limits(pack, p_labels):
    lim = pack.limits
    rows = []
    for lab in p_labels:
        if lab == "focus":
            v = lim.get("focus")
            if not (isinstance(v, (list, tuple)) and len(v) == 2 and all(_fin(x) for x in v) and v[0] < v[1]):
                return refuse(FAMILY_INPUT, "limits.focus must be [lo, hi]")
            rows.append((float(v[0]), float(v[1])))
        else:
            key = COMP_LIMIT[lab]
            r = lim.get(key)
            if not (_fin(r) and r > 0):
                return refuse(FAMILY_INPUT, "limits.%s must be a positive number" % key)
            rows.append((-float(r), float(r)))
    return np.array(rows)


def _gauge_id(pack, seed, n, threshold, order, objective):
    blob = json.dumps([pack.sha, seed, n, threshold, order, pack.variant_id, objective], sort_keys=True)
    return STORE_PREFIX + hashlib.sha256(blob.encode()).hexdigest()[:32]


def evaluate(pack, *, threshold, n=10000, order=None, objective=REFOCUS_OBJECTIVE, full=False):
    """The in-loop gauge: draws, vectors, the per-draw box-constrained compensator solve (no clip) over the user fields AND their -y and +-x
    images (one shared ``d``), the fail at a limit, then the statistics of the per-trial value ``max_f sqrt(rms2_f(d) + fold)`` over all of them.
    Refuses a tilt/decenter row the image model cannot score (``image_scope``). Never raises.

    Refuses ``gauge_composite_off`` when the pack's admitted nominal offset ``|delta0_rms2|`` is over
    ``DELTA0_THRESHOLD_FRAC`` (10 %) of threshold^2 (the offset is not part of the per-trial value, so a big one would be
    judged against a threshold it does not belong to); the way-forward is ``mode="sensitivity"``."""
    try:
        return _evaluate(pack, threshold, n, MODEL_ORDER if order is None else order, objective, full)
    except Exception as exc:
        return refuse(FAMILY_MODEL, "the evaluation failed: %s: %s" % (type(exc).__name__, exc))


def _evaluate(pack, threshold, n, order, objective, full):
    if is_refusal(pack):
        return pack
    if not _fin(threshold) or threshold <= 0:
        return refuse(FAMILY_PARAM, "threshold must be a positive finite number")
    if isinstance(n, bool) or not isinstance(n, int) or not 2 <= n <= MAX_TRIALS:
        return refuse(FAMILY_PARAM, "trials must be an integer in [2, %d]" % MAX_TRIALS)
    if order not in (1, 2):
        return refuse(FAMILY_PARAM, "order must be 1 or 2")
    if objective not in OBJECTIVES:
        return refuse(FAMILY_PARAM, "unknown refocus objective %r" % (objective,))
    d0 = (pack.doc.get("composite") or {}).get("delta0_rms2")
    if _fin(d0) and abs(float(d0)) > DELTA0_THRESHOLD_FRAC * threshold ** 2:
        return refuse(FAMILY_COMPOSITE, "the pack's nominal offset |delta0| = %.2e waves^2 is over %.0f %% of threshold^2 "
                      "(%.2e waves^2), so the composite is not judged against this threshold; %s"
                      % (abs(float(d0)), 100 * DELTA0_THRESHOLD_FRAC, threshold ** 2, SENSITIVITY_WAY_FORWARD))
    fs = folded_share(pack)
    warnings = []
    if fs["share"] > FOLD_REFUSE:
        return refuse(FAMILY_FOLD, "folded rows carry %.1f %% of the change (> 10 %%): %s"
                      % (100 * fs["share"], ", ".join(fs["top"])))
    if fs["share"] > FOLD_WARN:
        warnings.append("folded_share %.1f %% (> 5 %%): %s" % (100 * fs["share"], ", ".join(fs["top"])))
    lim = _check_limits(pack, pack.comp_labels)
    if is_refusal(lim):
        return lim
    warnings += _image_warnings(pack)
    scope = image_scope(pack)                                # a saved pack cannot bypass the acquisition's image refusals
    if scope is not None:
        return scope
    try:
        maps = column_maps(pack.comp_labels)
    except ValueError as exc:
        return refuse(FAMILY_INPUT, "the pack's compensator columns have no image model: %s" % exc)
    U = draw_units(pack.keys, n)
    X = offsets(pack.rows, U)
    Z = field_vectors(pack, X, order=order)
    fold = fold_rms2(pack, X)
    a, b, A, src = stacked_quad(pack, X, Z, order, maps)     # the user fields, then their mir, rot and inv images: ONE compensator set
    del Z
    info = {}
    gi = pack.comp_labels.index(AIRGAP_LABEL) if AIRGAP_LABEL in pack.comp_labels else None
    gm = None if gi is None else X @ pack.gap_move           # the gap carrier's own move by the rows (the absolute-offset rule)
    lo_b, hi_b = comp_box(lim, n, gi, gm)
    sol = box_solve(a, b, A, lo_b, hi_b, objective, weights=pack.field_w[src], info=info, tol=GAP_TOL, max_iter=MAX_ITER)
    if is_refusal(sol):
        return sol
    d, cert, gvec = sol                                      # d is feasible: every compensator is inside its box, so it is scored as it is
    _dc, at_min, at_max = clip_comp_offset(d, lim, gi, gm)   # the band rule only: the clip of a feasible d is a no-op
    q = a + 2.0 * np.einsum("nfp,np->nf", b, d) + np.einsum("np,fpq,nq->nf", d, A, d) + fold[:, None]
    fail_cols = [i for i, lab in enumerate(pack.comp_labels) if lab in FAIL_LABELS]      # the push, tilt and gap labels: focus is not one
    at_lim = ((at_min | at_max)[:, fail_cols].any(axis=1) if fail_cols else np.zeros(n, bool))
    over = cert > GAP_TOL
    # an unconverged draw whose interval straddles threshold^2 and is not at a fail limit FAILS and is flagged (owner);
    # the composite certificate bounds the weighted quadratic, not the per-field maximum, so it decides nothing about q.max
    und = np.zeros(n, bool) if objective == "composite" else undetermined(q.max(axis=1), cert, at_lim, threshold)
    cal = np.zeros(n, bool) if objective == "composite" else (over & certified_at_limit(gvec, cert, lim, fail_cols))
    n_unconverged = int(over.sum())
    n_certified_at_limit = int(cal.sum())
    # the straddle-forced fails the certificate does NOT prove at a limit (flagged or not): disjoint from n_certified_at_limit
    n_straddle_failed = 0 if objective == "composite" else int((undetermined(q.max(axis=1), cert, np.zeros(n, bool), threshold) & ~cal).sum())
    if (q < -NEG_EPS).any():
        return refuse(FAMILY_MODEL, "a total RMS^2 below -%.0e waves^2 (min %.3e): the linear model is invalid"
                      % (NEG_EPS, float(q.min())))
    n_clamped = int(((q < 0) & (q >= -NEG_EPS)).sum())
    rms_all = np.sqrt(np.maximum(q, 0.0))
    rms_f, image_rms = rms_all[:, :pack.F], rms_all[:, pack.F:]
    worst = rms_all.max(axis=1)                              # the worst over the user fields AND their images
    push_cols = [i for i, lab in enumerate(pack.comp_labels) if lab in PUSH_FAIL_LABELS]
    push_b = ((at_min | at_max)[:, push_cols].any(axis=1) if push_cols else np.zeros(n, bool))
    # = push_b OR the gap's flags OR the straddle flags OR the certified-at-limit flags: a draw the certificate proves sits at a
    # push/tilt/gap fail limit FAILS although its primal d is not yet on the edge (the native MC fails a trial at the push limit;
    # the house convention counts at-bound trials as failed builds). cal and und can overlap (und only excludes at_lim)
    at_bound = at_lim | und | cal
    ag = None
    if gi is not None:
        ag = _airgap_block(pack, objective, lim, gi, d, gm, at_min, at_max, warnings, maps, order)
        if is_refusal(ag):
            return ag
    vals, ab = [float(v) for v in worst], [bool(x) for x in at_bound]
    crit = criteria(worst, at_bound, threshold=threshold)
    st = crit["stats"]
    nom = float(np.sqrt(poly_rms2(pack, pack.z0[None])[0].max()))
    focus_i = pack.comp_labels.index("focus") if "focus" in pack.comp_labels else None
    fb = int((at_min | at_max)[:, focus_i].sum()) if focus_i is not None else 0
    comp_stats = [{"label": lab, "nominal": 0.0, "mean": float(d[:, i].mean()), "std_dev": float(d[:, i].std(ddof=1))}
                  for i, lab in enumerate(pack.comp_labels)]
    axes = [{"label": pack.comp_labels[i], "n_at_min": int(at_min[:, i].sum()), "n_at_max": int(at_max[:, i].sum())}
            for i in range(len(pack.comp_labels))]
    gid = _gauge_id(pack, SEED, n, threshold, order, objective)
    res = {"ok": True, "nominal_criterion": nom,
           "monte_carlo": {"mean": crit["mean"], "std_dev": crit["std"], "best": crit["best"], "worst": crit["worst"],
                           "cumulative_probability": crit["cumulative_probability"]},
           "yield_stats": _pick._clean({k: st[k] for k in ("n_trials", "n_pass", "yield", "n_at_bound", "p90")}),
           "per_field": per_field(rms_f, at_bound, pack.fields, threshold, image_rms, image_fields(pack.fields)),
           "compensator_statistics": comp_stats, "axes": axes, "values": vals, "at_bound": ab,
           "gauge": {"role": "screen", "id": gid, "model_rev": MODEL_REV, "field_table": [[round(float(f["hx"]), 9), round(float(f["hy"]), 9)] for f in pack.fields],
                     "order": order, "refocus_objective": objective, "seed": SEED,
                     "n": n, "threshold": threshold, "pack_sha": pack.sha, "topology_digest": pack.topology_digest,
                     "pairing_key": [pack.rule_id, SEED, n, sorted([k, w] for k, w in zip(pack.keys, pack.width))],
                     "composition": {"variant_id": COMPOSITION, "route": "batch_opd", "terms": pack.T,
                                     "p1b_heldout_rel": P1B_HELDOUT_REL, "bias_note": BIAS_NOTE},
                     "folded_share": fs["share"],
                     "compensators": sorted([lab, float(lo), float(hi)] for lab, (lo, hi) in zip(pack.comp_labels, lim)),
                     "focus_at_bound": fb, "warnings": warnings,
                     "solve": {"objective": objective, "method": "box_active_set", "max_gap": float(cert.max()),
                               "n_unconverged": n_unconverged, "n_certified_at_limit": n_certified_at_limit,
                               "n_straddle_failed": n_straddle_failed,
                               "iterations": info.get("iterations"), "rounds": info.get("rounds"),
                               "n_pinned": info.get("n_pinned"), "n_released": info.get("n_released"), "n_clamped": n_clamped},
                     "ses": crit["ses"], "tail": crit["tail"]},
           "_arrays": {"worst": worst, "field_rms": rms_f, "image_rms": image_rms, "at_bound": at_bound}}
    if full:
        res["per_trial"], res["per_trial_at_bound"] = vals, ab
    if isinstance(pack.doc.get("push"), dict):   # a refocus-only pack keeps its block byte-identical
        res["gauge"]["push_group"] = pack.doc["push"].get("group")
    if push_cols or isinstance(pack.doc.get("push"), dict) or ag is not None:
        res["push_flags"] = [bool(x) for x in push_b]    # a push (or gap) call always carries its own flags: at_bound also holds the straddle and the certified-at-limit draws
    if ag is not None:                          # a call without a gap carries none of these keys
        res["gauge"]["airgap_surface"] = ag["block"]["surface"]
        res["gauge"]["nominal_compensated"] = ag["block"]["nominal_compensated"]
        res["airgap"] = ag["block"]
        res["straddle_flags"] = [bool(x) for x in und]       # a failed straddle is its own flag set: it rides neither push nor gap
        res["certified_flags"] = [bool(x) for x in cal]      # a draw the certificate proves at a fail limit: also its own set
        res["gap_flags"] = [bool(x) for x in ag["flags"]]
    return res


def _airgap_block(pack, objective, lim, gi, d, gm, at_min, at_max, warnings, maps, order):
    """The gap's own report: ``{"flags": (n,) bool, "block": {...}}`` or a refusal; appends its warnings.

    ``block`` is the gauge-side ``run_summary.airgap``: the extrema of the box solution's absolute gap offsets, the counts, the
    nominal re-optimisation (the X = 0 draw solved by ``box_solve`` in its own gap box ``[-t, t]``: the pack's z0 at the user fields
    AND their images (``stacked_quad``, as the draws), no fold, the draws' own objective and weights, the nominal criterion's
    convention). ``nominal_shift`` is that solve's gap move, None
    (reason ``unconverged``) when its box certificate is over ``GAP_TOL``; ``nominal_compensated`` is its value.
    ``nominal_shift_unbounded`` is the FREE solve's raw gap move. ``focus_sin`` and the column's nonlinearity. ``warnings``
    takes the three served warnings."""
    t = float(lim[gi][1])
    a0, b0, A0, src0 = stacked_quad(pack, np.zeros((1, pack.K)), pack.z0[None], order, maps, same_z=True)
    sol = solve_comp(a0, b0, A0, objective, weights=pack.field_w[src0], tol=GAP_TOL, max_iter=MAX_ITER)
    if is_refusal(sol):
        return sol
    d0, gap0 = sol
    if not (np.isfinite(d0).all() and np.isfinite(gap0).all()):
        return refuse(FAMILY_SOLVE, "the nominal re-optimisation returned a non-finite value")
    lo0, hi0 = comp_box(lim, 1, gi, np.zeros(1))
    box = box_solve(a0, b0, A0, lo0, hi0, objective, weights=pack.field_w[src0], tol=GAP_TOL, max_iter=MAX_ITER)
    if is_refusal(box):
        return box
    dn, cert0, _g0 = box
    q0 = a0 + 2.0 * np.einsum("nfp,np->nf", b0, dn) + np.einsum("np,fpq,nq->nf", dn, A0, dn)
    unconverged = bool(cert0[0] > GAP_TOL)      # the X = 0 box solve's certificate: over tolerance, its move is not a minimax answer
    shift = None if unconverged else float(dn[0, gi])
    shift_raw = None if gap0[0] > GAP_TOL else float(d0[0, gi])      # the free solve's raw move
    e = np.clip(d[:, gi] + gm, -t, t)
    flags = at_min[:, gi] | at_max[:, gi]
    share = float(flags.mean())
    fi = pack.comp_labels.index("focus") if "focus" in pack.comp_labels else None
    fsin = None if fi is None else column_sin(pack, gi, fi)
    nonlin = ((pack.doc.get("columns") or {}).get(AIRGAP_LABEL) or {}).get("nonlinearity")
    ag = pack.doc.get("airgap") or {}
    nominal_lde = ag.get("nominal_lde")
    if shift is not None and abs(shift) > t / 2.0:
        warnings.append(
            f"airgap_nominal_shift: the DLS moved the gap's nominal by {shift:+.6g} (travel +-{t:g}), more than half the travel "
            "(half the travel is the owner's warning threshold); "
            f"{100 * share:.1f} % of trials end at the gap's limit and fail under the at-limit rule; the numbers are "
            "for the lens with the gap compensator, not for the shipped lens"
            + ("" if (shift_raw is None or shift_raw == shift) else f" (the unbounded solve moved it by {shift_raw:+.6g})"))
    if fsin is not None and fsin < AIRGAP_NEAR_FOCUS:
        warnings.append(
            f"airgap_near_focus: in the metric summed over the user fields, the gap column is within {fsin:.3g} (sine of the "
            f"angle) of the focus column, a lever strength per unit travel under {100 * AIRGAP_NEAR_FOCUS:g} %; it is not a share "
            "of the residual and not per field, and its gain rests on the model's least accurate direction")
    if _fin(nonlin) and nonlin > AIRGAP_NONLINEAR:
        warnings.append(
            f"airgap_column_nonlinear: the gap column's even part is {100 * nonlin:.3g} % of its odd part at +-{t:g} "
            f"(> {100 * AIRGAP_NONLINEAR:g} %); a linear model of the gap is less reliable")
    block = {"surface": ag.get("surface"), "travel_mm": t, "nominal_lde": nominal_lde,
             "minimum": None if not _fin(nominal_lde) else float(nominal_lde) + float(e.min()),
             "maximum": None if not _fin(nominal_lde) else float(nominal_lde) + float(e.max()),
             "n_at_min": int(at_min[:, gi].sum()), "n_at_max": int(at_max[:, gi].sum()), "n_trials_at_bound": int(flags.sum()),
             "n_at_bound_by_print_step": 0, "trial_bounds_reason": None,
             "nominal_shift": shift, "nominal_shift_unbounded": shift_raw, "nominal_shift_reason": "unconverged" if unconverged else None,
             "nominal_compensated": float(math.sqrt(max(float(q0.max()), 0.0))),
             "focus_sin": fsin, "nonlinearity": float(nonlin) if _fin(nonlin) else None}
    return {"flags": flags, "block": block}


# --------------------------------------------------------------------------- the result store (3.8)
_STORE = OrderedDict()
STORE_MAX_BYTES = 32 * 1024 * 1024   # the byte budget over every stored result's `_arrays` (beside the STORE_MAX slot count)


def _store_bytes():
    return sum(int(a.nbytes) for v in _STORE.values() for a in (v.get("_arrays") or {}).values())


@_safe
def store_put(result):
    """Keep a result's identity block and per-draw arrays under ``gauge.id``; the oldest beyond ``STORE_MAX`` goes."""
    if is_refusal(result) or "_arrays" not in result:
        return refuse(FAMILY_PARAM, "only an evaluated gauge result can be stored")
    gid = result["gauge"]["id"]
    _STORE.pop(gid, None)
    _STORE[gid] = {"gauge": result["gauge"], "yield_stats": result["yield_stats"], "_arrays": result["_arrays"]}
    # Oldest first until both limits hold. The newest result is always kept, even when it alone exceeds the byte budget.
    while len(_STORE) > 1 and (len(_STORE) > STORE_MAX or _store_bytes() > STORE_MAX_BYTES):
        _STORE.popitem(last=False)
    return {"ok": True, "id": gid}


def store_get(gid):
    """The stored result for ``gid`` or a ``gauge_param`` refusal with the rerun remedy (a non-gauge id refuses too)."""
    got = _STORE.get(gid) if isinstance(gid, str) and gid.startswith(STORE_PREFIX) else None
    if got is None:
        return refuse(FAMILY_PARAM, "baseline %r is not in the gauge store (unknown or expired); rerun the baseline "
                                    "gauge in this session" % (gid,))
    _STORE.move_to_end(gid)   # least-recently-used: a hit is the newest
    return got


def store_clear():
    _STORE.clear()


# --------------------------------------------------------------------------- pairing and the keep cascade (3.8)
def _diff(value, se):
    ok = value is not None and se is not None and math.isfinite(value) and math.isfinite(se)
    return {"value": value if ok else None, "se": se if ok else None,
            "resolved": bool(ok and abs(value) > 2.0 * se)}


MCNEMAR_EXACT_BELOW = 25   # b + c below this: exact test; at 25 and above the paired Wald z = 2 (the usual convention)


def _mcnemar_exact_p(b, c):
    """Two-sided exact McNemar p: ``min(1, 2 P(X <= min(b, c)))`` for ``X ~ Binomial(b + c, 0.5)``; 1.0 when b + c is 0."""
    m = b + c
    if m == 0:
        return 1.0
    return min(1.0, 2.0 * sum(math.comb(m, i) for i in range(min(b, c) + 1)) / 2.0 ** m)


def _yield_diff(pass_a, pass_b, paired_mode):
    n_a, n_b = len(pass_a), len(pass_b)
    if paired_mode:
        b, c = int((pass_b & ~pass_a).sum()), int((pass_a & ~pass_b).sum())
        dp = (b - c) / n_a
        se = math.sqrt(max(b + c - (b - c) ** 2 / n_a, 0.0)) / n_a
        out = _diff(dp, se)
        if b + c < MCNEMAR_EXACT_BELOW:
            # D31: exact two-sided McNemar (binomial b of b + c at 0.5); the Wald se is still served
            out["p_value"] = _mcnemar_exact_p(b, c)
            out["resolved"] = bool(out["value"] is not None and out["p_value"] <= 0.05)
            out["method"] = "mcnemar_exact"
        else:
            out["method"] = "paired_wald"
        return out
    pa, pb = pass_a.mean(), pass_b.mean()
    pooled = (pass_a.sum() + pass_b.sum()) / (n_a + n_b)
    return _diff(float(pb - pa), math.sqrt(pooled * (1 - pooled) * (1.0 / n_a + 1.0 / n_b)))


def _compensators_differ(ga, gb):
    """True when the solved compensator sets (label, lo, hi) differ, or either side does not carry them (a missing set
    never pairs, like a None topology)."""
    ca, cb = ga.get("compensators"), gb.get("compensators")
    return (ca is None or cb is None or ca != cb or ga.get("push_group") != gb.get("push_group")
            or ga.get("airgap_surface") != gb.get("airgap_surface"))


def _fields_differ(ga, gb):
    """True when the two results' user-field tables differ or either is missing: equal image counts do not make two results
    comparable (an edit of one field from hy = 0.7 to 0.2 keeps the counts), so the table is part of the pairing identity."""
    fa, fb = ga.get("field_table"), gb.get("field_table")
    return fa is None or fb is None or fa != fb


def _mismatch(ra, rb):
    ga, gb = ra["gauge"], rb["gauge"]
    pa, pb = ga["pairing_key"], gb["pairing_key"]
    for name, i in (("rule_id", 0), ("seed", 1), ("n", 2), ("row set", 3)):
        if pa[i] != pb[i]:
            return name
    if ga.get("model_rev") is None or ga.get("model_rev") != gb.get("model_rev"):
        return "model_rev"           # values of two model revisions are not comparable (rev 3 scores the image fields); a missing rev is a rev-1/2 result
    if _compensators_differ(ga, gb):
        return "compensator"
    if ga.get("topology_digest") is None or ga.get("topology_digest") != gb.get("topology_digest"):
        return "topology"
    if _fields_differ(ga, gb):
        return "fields"
    if ga.get("threshold") != gb.get("threshold"):
        return "threshold"
    return None


@_safe
def paired(res_a, res_b):
    """The keep cascade on two results' per-draw arrays (A = baseline, B = candidate)."""
    for r in (res_a, res_b):
        if is_refusal(r) or "_arrays" not in r:
            return refuse(FAMILY_PARAM, "paired needs two gauge results that carry their per-draw arrays")
    reason = _mismatch(res_a, res_b)
    mode = reason is None
    ar, br = res_a["_arrays"], res_b["_arrays"]
    n_fa, n_fb = ar["field_rms"].shape[1], br["field_rms"].shape[1]
    wrong_fields = _fields_differ(res_a["gauge"], res_b["gauge"])     # the table differs whenever the count does: it comes first
    if n_fa != n_fb and not wrong_fields:
        return refuse(FAMILY_PARAM, "the two results have different field counts")
    ia, ib = ar.get("image_rms"), br.get("image_rms")
    n_ia, n_ib = (0 if ia is None else ia.shape[1]), (0 if ib is None else ib.shape[1])
    # a field table that differs comes FIRST: the image counts then differ because the fields do (a field moved onto the axis), and the
    # pair is served independent for ``fields`` with no difference, not refused; the same table with different counts is a bad input
    if n_ia != n_ib and not wrong_fields:
        return refuse(FAMILY_PARAM, "the two results have different image counts")
    n_a, n_b = len(ar["worst"]), len(br["worst"])
    thr_a, thr_b = res_a["gauge"]["threshold"], res_b["gauge"]["threshold"]

    def passed(arr, f, thr, images=False):
        v = arr["worst"] if f is None else arr["image_rms" if images else "field_rms"][:, f]
        return (~arr["at_bound"]) & (v <= thr)

    d_yield = _yield_diff(passed(ar, None, thr_a), passed(br, None, thr_b), mode)
    p_a, p_b = res_a["yield_stats"]["yield"], res_b["yield_stats"]["yield"]
    sa, sb = res_a["gauge"]["ses"]["p90_se"], res_b["gauge"]["ses"]["p90_se"]
    pa90, pb90 = res_a["yield_stats"]["p90"], res_b["yield_stats"]["p90"]
    if None in (sa, sb, pa90, pb90):
        d_p90 = _diff(None, None)
    else:
        d_p90 = _diff(float(pb90 - pa90), math.sqrt(sa * sa + sb * sb))
    if mode:
        dd = br["worst"] - ar["worst"]
        d_mean = _diff(float(dd.mean()), float(dd.std(ddof=1)) / math.sqrt(n_a))
        td = ((br["worst"] > 2 * thr_b) | br["at_bound"]).astype(float) - ((ar["worst"] > 2 * thr_a) | ar["at_bound"])
        d_tail = {"value": float(td.mean()), "se": float(td.std(ddof=1)) / math.sqrt(n_a)}
    else:
        sda, sdb = float(ar["worst"].std(ddof=1)), float(br["worst"].std(ddof=1))
        d_mean = _diff(float(br["worst"].mean() - ar["worst"].mean()), math.sqrt(sda ** 2 / n_a + sdb ** 2 / n_b))
        ta, tb = res_a["gauge"]["tail"], res_b["gauge"]["tail"]
        d_tail = {"value": tb - ta, "se": math.sqrt(ta * (1 - ta) / n_a + tb * (1 - tb) / n_b)}
    if 0.05 <= p_a <= 0.95 and 0.05 <= p_b <= 0.95:
        stat, d, sign = "yield", d_yield, 1
    elif d_p90["resolved"]:
        stat, d, sign = "p90", d_p90, -1
    else:
        stat, d, sign = "mean", d_mean, -1
    verdict = "tie"
    if d["resolved"]:
        verdict = "gain" if d["value"] * sign > 0 else "loss"
    fields = []
    for f in range(max(n_fa, n_fb)):
        fields.append({"index": f, "d_yield": None if n_fa != n_fb else _yield_diff(passed(ar, f, thr_a), passed(br, f, thr_b), mode)})
    if n_ia != n_ib:             # different field tables, so image k of A and of B are not the same field: no difference to take
        images = [{"index": k, "d_yield": None} for k in range(max(n_ia, n_ib))]
    else:
        images = [{"index": k, "d_yield": _yield_diff(passed(ar, k, thr_a, True), passed(br, k, thr_b, True), mode)} for k in range(n_ia)]
    no_loss = not any(x["d_yield"] is not None and x["d_yield"]["resolved"] and x["d_yield"]["value"] < 0 for x in fields + images)
    topo_a, topo_b = res_a["gauge"].get("topology_digest"), res_b["gauge"].get("topology_digest")
    wrong_bar = thr_a != thr_b
    wrong_lens = topo_a is None or topo_a != topo_b
    wrong_comp = _compensators_differ(res_a["gauge"], res_b["gauge"])
    if wrong_bar or wrong_lens or wrong_comp or wrong_fields:   # different bars / lenses / compensator sets / field tables, whatever `reason` names first
        verdict, no_loss, stat = None, None, None   # `statistic` names the block that would decide the verdict
        # the bar-dependent diffs compare two different bars; on a different lens every diff compares two lenses
        d_yield, d_tail = None, None
        for entry in fields + images:
            entry["d_yield"] = None
    if wrong_lens or wrong_comp or wrong_fields:   # a different compensator set or field table changes every value, so no diff of the two is a diff of the lens
        d_p90, d_mean = None, None
    return {"pairing": "paired" if mode else "independent", "reason": reason, "d_yield": d_yield, "d_p90": d_p90,
            "d_mean": d_mean, "d_tail": d_tail, "statistic": stat, "verdict": verdict,
            "n_common": min(n_a, n_b) if mode else 0,
            "topology_same": topo_a is not None and topo_a == topo_b,
            "fields": fields, "images": images, "no_field_loss": no_loss,
            # D30: the screen's honest name, same value. `no_field_loss` stays as an alias for one release.
            # It is a low-power screen (no per-field loss resolved), not proof that no field lost yield.
            "no_resolved_field_loss": no_loss}
