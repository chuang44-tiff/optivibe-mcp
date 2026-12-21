"""tools/find_glass_pair.py — apochromat pair-finder (session-free, never-raise).

The 5th MCP glass tool: finds glass PAIRS for secondary-spectrum correction. An
apochromat doublet wants two glasses with MATCHED relative partial dispersion
(small ``|Pg,F_A - Pg,F_B|``, so the secondary spectrum cancels) but SEPARATED
Abbe number (large ``|Vd_A - Vd_B|``, so the achromatic power split is realisable
without extreme curvatures). This tool ranks pairs by exactly that trade-off.

Handler signature ``find_glass_pair(db_conn, params)`` — arg-0 is the GLASS
catalog connection the ref ``Dispatcher`` threads positionally by
``spec.kind=='glass'`` (the same routing ``lookup_glass`` / ``find_glasses`` ride).

PARAMS (all optional):
- ``max_delta_pg_f`` (default 0.005): the Pg,F-match tolerance (sliding-window
  width). Only partners within this Pg,F distance are considered.
- ``min_delta_vd`` (default 20.0): the minimum Abbe separation — a pair closer
  than this gives too little power split to be useful.
- ``anchor`` (+ optional ``anchor_catalog``): partners FOR a specific glass.
  Without ``anchor_catalog`` the name is resolved over the whole database: one row ->
  that row; several rows, exactly one inside the ``catalog`` set -> that row;
  otherwise ``ambiguous_glass`` (every candidate listed, NEVER a silent vendor
  pick); no row -> ``glass_unknown``. Absent -> the global top-ranked pairs.
- ``catalog``: one catalog or a comma-separated whitelist (``"SCHOTT,OHARA"``,
  case-insensitive) the PARTNERS must come from; an item matching no catalog in the
  database is a ``ToolParamError``. The anchor is exempt (see below).
- ``exclude``: comma-separated kinds to leave out (default every non-lens kind; see
  ``_glass_kind``). The anchor is never left out. The result carries ``left_out``
  (always; rows removed by ``exclude``, counted before the physical-glass de-dup, and
  in anchored mode only those that pass the anchor's two numeric gates),
  ``left_out_kinds`` and ``unclassified`` (each only when > 0).
- ``limit`` (default 20, hard cap 100).

SCORE: ``|ΔVd| / (1.0 + 200.0 * |ΔPg,F|)`` — rewards a big Abbe split and a tiny
Pg,F mismatch. Top ``limit`` by score.

PAIR NUMBERS: each pair also carries ``secondary_per_focal``, ``power_sum`` and
``petzval_per_power`` (thin cemented doublet in air; see ``_pair_numbers``).

EFFICIENCY: the pair-eligible rows (``vd IS NOT NULL AND pg_f IS NOT NULL AND
nd_valid AND pg_f_valid``) are SORTED by ``pg_f``; a SLIDING WINDOW pointer
advances so each glass only pairs with partners whose ``pg_f`` is within
``max_delta_pg_f``. This is O(N·W) for the narrow tolerances of normal apochromat
search; O(N²) worst case when ``max_delta_pg_f`` spans the whole catalog. The
probe measured the full N² scan at ~3s; the narrow-window search runs well
under 1s.

PHYSICAL-GLASS IDENTITY (the de-dup / self-pair core): the SAME glass is often
redistributed across catalogs (e.g. ``ACRYLIC`` in ``MISC`` / ``MISC1`` /
``MISC-CRB`` — byte-identical properties). Two rows are the SAME physical glass
when they share a ``name`` AND all three optical properties match within
tolerance (``|Δnd| <= 1e-3``, ``|Δvd| <= 0.5``, ``|Δpg_f| <= 1e-3``). A row that
shares a name but differs in ANY property beyond tolerance is a DIFFERENT glass
(a legitimately-distinct cross-catalog same-name pair, which IS returned).

DEGENERACY GUARDS:
- a glass never pairs with itself: excluded when ``i`` and ``j`` are the same
  ``(catalog, name)`` OR the same physical glass (same identity key);
- the ordered duplicate ``(B, A)`` of an emitted ``(A, B)`` is excluded (forward
  pairing i<j);
- two result-pairs collapse to the best-scored one ONLY when they are the same
  unordered pair of PHYSICAL glasses (both endpoints share identity) — a pair
  differing in either physical endpoint stays distinct.

BAND MODE: ``band_short`` / ``band_center`` / ``band_long`` (um, all three; ``_glass_common.resolve_band``)
pairs on the band's numbers instead of the visible ``vd`` / ``pg_f``: ``v_band`` and ``p_band``
(``_glass_common.band_numbers``), with ``n`` taken at ``band_center``. The limits are then
``max_delta_p_band`` (default 0.005) and ``min_delta_v_band`` (default 20.0); the visible limit names are
refused with a band and the band names without one. A row is pair-eligible in band mode when its formula
range covers the band and the numbers evaluate (the visible validity gate does not apply, so a glass with
no visible data can pair in its own band); ``band_unavailable`` counts the rows in the catalog set that
cannot (formula range not covering the band, or no computable V and P there). An anchor whose formula range does not cover the band is refused ``wavelength_out_of_range``;
a covered anchor with no computable band numbers is refused ``anchor_no_dispersion``. Score, sliding
window and identity clustering run unchanged on the band numbers; de-duplication keeps, for each physical
pair, the representative first by score and then by the a and b catalog and name (the visible path keeps
the first one met among equal scores); each pair's glasses
carry ``v_band`` / ``p_band`` / ``n_center`` and the pair ``delta_v_band`` / ``delta_p_band``, and the
three thin-doublet numbers are computed from them (``_PAIR_CAVEAT_BAND``). Without a band the output is
unchanged.

An anchor that can pair with nothing is refused ``anchor_no_dispersion``; an eligible anchor
with no partner inside the windows, or a global-but-none search, is ``ok: True`` with an
empty ``pairs`` list (a legitimately empty result, not an error).
"""
import math
from collections import deque

from .._envelope import error_envelope
from ..errors import ToolParamError
from ..server import ToolSpec
from ..glass_build import PAIR_ELIGIBLE_SQL
from ._glass_common import (
    _same_physical_glass,
    ambiguous_message,
    band_covered,
    band_numbers,
    candidate_entry,
    check_catalogs_exist,
    normalize_catalog,
    normalize_catalogs,
    pairable_catalogs,
    resolve_band,
)
from ._glass_kind import material_kind, parse_exclude

_TOOL = "find_glass_pair"

_DEFAULT_MAX_DELTA_PG_F = 0.005
_DEFAULT_MIN_DELTA_VD = 20.0
_DEFAULT_LIMIT = 20
_HARD_CAP = 100

# The score's Pg,F-mismatch penalty weight (1 + 200*|dPgF|): a 0.005 Pg,F gap
# halves the score vs. a perfect match, so a tiny-mismatch pair outranks a
# wider-mismatch one at equal Abbe split. One source of truth.
_PGF_PENALTY = 200.0


def _validate_positive_number(name, value, default):
    """Validate an optional finite, ``> 0`` numeric param; return it or the default.

    bool-before-float FIRST (``True == 1.0`` slips a bool through), then non-numeric,
    then NaN/inf, then ``<= 0`` (a non-positive tolerance/separation is nonsense).
    """
    if value is None:
        return default
    if isinstance(value, bool):
        raise ToolParamError(f"'{name}' must be a number, not a bool")
    if not isinstance(value, (int, float)):
        raise ToolParamError(
            f"'{name}' must be a number; got {type(value).__name__}"
        )
    try:
        finite = math.isfinite(value)
    except OverflowError:
        raise ToolParamError(f"'{name}' is too large for a number") from None
    if not finite:
        raise ToolParamError(f"'{name}' must be a finite number")
    if value <= 0:
        raise ToolParamError(f"'{name}' must be > 0; got {value}")
    return float(value)


def _resolve_limit(params):
    """Resolve the effective pair cap (default 20, hard cap 100)."""
    if "limit" not in params:
        return _DEFAULT_LIMIT
    value = params["limit"]
    if isinstance(value, bool):
        raise ToolParamError("'limit' must be an int, not a bool")
    if not isinstance(value, int):
        raise ToolParamError(f"'limit' must be an int; got {type(value).__name__}")
    if value < 1:
        raise ToolParamError(f"'limit' must be >= 1; got {value}")
    return min(value, _HARD_CAP)


def _assign_identity_clusters(eligible):
    """Group pair-eligible rows into physical-glass clusters; return an id per row.

    Returns a list ``cluster_id`` parallel to ``eligible``: two rows share an id iff
    they are the SAME physical glass (``_same_physical_glass``). We union only rows
    that share a NAME (so the comparison stays cheap — group-by name, then a direct
    pairwise tolerance compare WITHIN each name bucket via union-find). This is an
    exact tolerance test (no rounding-boundary hazard) and the cluster id is the
    physical-identity key both the self-pair guard and the dedup ride.
    """
    n = len(eligible)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    # Bucket row indices by name; only same-name rows can be the same glass.
    by_name = {}
    for idx, row in enumerate(eligible):
        by_name.setdefault(row[1], []).append(idx)
    for idxs in by_name.values():
        if len(idxs) < 2:
            continue
        # Pairwise within the name bucket (buckets are tiny — a handful of catalogs).
        for ii in range(len(idxs)):
            for jj in range(ii + 1, len(idxs)):
                a, b = idxs[ii], idxs[jj]
                if _same_physical_glass(eligible[a], eligible[b]):
                    union(a, b)
    return [find(i) for i in range(n)]


def _load_pair_eligible(db_conn, catalogs):
    """Load the pair-eligible rows (sorted by pg_f), optionally catalog-restricted.

    ``catalogs`` is a list of stored catalogue strings (a whitelist) or ``None``.

    Pair-eligible = a genuinely-computed in-band Vd AND Pg,F (the cardinal-defense
    gate, surfaced here so an out-of-band row never enters a pairing). Returns a
    list of ``(catalog, name, vd, pg_f, nd)`` tuples sorted ascending by pg_f.
    """
    where = PAIR_ELIGIBLE_SQL
    sql_params = []
    if catalogs is not None:
        marks = ", ".join("?" for _ in catalogs)
        where += f" AND LOWER(catalog) IN ({marks})"
        sql_params.extend(c.lower() for c in catalogs)
    sql = (
        "SELECT catalog, name, vd, pg_f, nd, tce FROM glass "
        f"WHERE {where} ORDER BY pg_f, catalog, name"
    )
    return db_conn.execute(sql, sql_params).fetchall()


def _band_tuple(row, band):
    """``(catalog, name, v_band, p_band, n_center, tce)`` of a ``(catalog, name, formula, cd,
    min_wave, max_wave, tce)`` row, or ``None`` when the band numbers do not evaluate."""
    numbers = band_numbers(row[2], row[3] or "[]", row[4], row[5], band)
    if numbers is None:
        return None
    return (row[0], row[1], numbers[0], numbers[1], numbers[2][1], row[6])


_BAND_ROW_SQL = "SELECT catalog, name, formula, cd, min_wave, max_wave, tce FROM glass"


def _load_band_eligible(db_conn, catalogs, band):
    """Band mode's pair-eligible rows, as ``(catalog, name, v_band, p_band, n_center, tce)``
    sorted by p_band; return ``(rows, unavailable)``, the count of rows that cannot pair."""
    where, sql_params = "1", []
    if catalogs is not None:
        marks = ", ".join("?" for _ in catalogs)
        where = f"LOWER(catalog) IN ({marks})"
        sql_params.extend(c.lower() for c in catalogs)
    rows, unavailable = [], 0
    for r in db_conn.execute(f"{_BAND_ROW_SQL} WHERE {where} ORDER BY catalog, name", sql_params):
        t = _band_tuple(r, band)
        if t is None:
            unavailable += 1
        else:
            rows.append(t)
    rows.sort(key=lambda t: (t[3], t[0], t[1]))
    return rows, unavailable


def _band_anchor(db_conn, resolved, band):
    """Band mode's anchor tuple, or ``(None, envelope)`` when the anchor cannot pair in the band."""
    row = db_conn.execute(f"{_BAND_ROW_SQL} WHERE catalog = ? AND name = ?",
                          (resolved[0], resolved[1])).fetchone()
    anchor = {"catalog": resolved[0], "name": resolved[1]}
    if not band_covered(row[4], row[5], band):
        return None, error_envelope(
            _TOOL, "wavelength_out_of_range",
            "band outside the anchor's catalog [min_wave, max_wave] band",
            anchor=anchor, band=list(band), min_wave=row[4], max_wave=row[5],
        )
    t = _band_tuple(row, band)
    if t is None:
        return None, error_envelope(
            _TOOL, "anchor_no_dispersion",
            "anchor has no computable dispersion over the band (unknown formula, invalid "
            "coefficient data, or an index that changes too little across the band to resolve), "
            "so it can pair with nothing",
            anchor=anchor, band=list(band),
        )
    return t, None


def _resolve_anchor(db_conn, anchor, anchor_catalog, catalogs, band=None):
    """Resolve the anchor glass (returns ``(row, None)`` or ``(None, envelope)``).

    The row is ``(catalog, name, vd, pg_f, nd, pg_f_valid, vd_present, nd_valid, tce,
    pair_eligible)``; a resolved-but-not-pair-eligible anchor is handled by the caller
    (an anchor that can pair with nothing is refused ``anchor_no_dispersion``; an eligible
    anchor with no partner inside the windows is ``ok: True`` with empty ``pairs``).

    With ``anchor_catalog``: that catalogue. Without it, over every row whose name
    equals ``anchor``: none -> ``glass_unknown``; one -> that row, whatever
    ``catalogs`` holds; several with exactly one inside the ``catalogs`` set -> that
    row; otherwise ``ambiguous_glass`` listing every candidate.
    """
    if not isinstance(anchor, str):
        raise ToolParamError(
            f"'anchor' must be a string; got {type(anchor).__name__}"
        )
    if not anchor.strip():
        return None, error_envelope(
            _TOOL, "glass_unknown", "empty anchor name", anchor=anchor
        )
    try:
        anchor.encode("utf-8")
    except UnicodeEncodeError:
        # A name that cannot be encoded (a lone surrogate) can match no stored row.
        return None, error_envelope(
            _TOOL, "glass_unknown", "no glass matched the anchor name",
            anchor=repr(anchor), anchor_catalog=anchor_catalog,
        )

    sql_params = [anchor]
    where = "name = ?"
    if anchor_catalog is not None:
        where += " AND LOWER(catalog) = LOWER(?)"
        sql_params.append(anchor_catalog)
    rows = db_conn.execute(
        "SELECT catalog, name, vd, pg_f, nd, pg_f_valid, "
        f"(vd IS NOT NULL), nd_valid, tce, ({PAIR_ELIGIBLE_SQL}) AS pair_eligible FROM glass "
        f"WHERE {where} ORDER BY catalog",
        sql_params,
    ).fetchall()
    # Byte-exact name (defensive - no COLLATE NOCASE on the column, but assert it).
    rows = [r for r in rows if r[1] == anchor]

    if not rows:
        return None, error_envelope(
            _TOOL, "glass_unknown", "no glass matched the anchor name",
            anchor=anchor, anchor_catalog=anchor_catalog,
        )
    if anchor_catalog is None and len(rows) > 1:
        inside = rows
        if catalogs is not None:
            wanted = {c.lower() for c in catalogs}
            inside = [r for r in rows if r[0].lower() in wanted]
        if len(inside) == 1:
            return inside[0], None
        candidates = [candidate_entry(r[0], r[1], r[2], r[5], r[7]) for r in rows]
        return None, error_envelope(
            _TOOL, "ambiguous_glass",
            ambiguous_message("anchor name", len(candidates), "anchor_catalog", band),
            anchor=anchor, candidates=candidates, candidate_count=len(candidates),
        )
    return rows[0], None


def _score(delta_vd, delta_pg_f):
    """The apochromat pair score: big Abbe split / tiny Pg,F mismatch."""
    return delta_vd / (1.0 + _PGF_PENALTY * delta_pg_f)


_PAIR_CAVEAT = (
    "secondary_per_focal, power_sum and petzval_per_power are exact for a thin "
    "cemented doublet in air: a guide to which pairs are worth a trial, not a "
    "forecast for a given lens. All dimensionless. "
    "secondary_per_focal: g focus minus the common F and C focus = "
    "-secondary_per_focal x f; nearer zero means less secondary colour between g "
    "and F, and it says nothing about another wavelength pair. "
    "power_sum: the two elements' absolute powers summed, over the doublet's power; "
    "lower means weaker elements, which may permit gentler curves. "
    "petzval_per_power: Petzval radius = -f / petzval_per_power; smaller in "
    "magnitude means a flatter field."
)


_PAIR_CAVEAT_BAND = (
    "Band mode: every number is over the band given, with n at band_center. "
    "secondary_per_focal, power_sum and petzval_per_power are exact for a thin "
    "cemented doublet in air: a guide to which pairs are worth a trial, not a "
    "forecast for a given lens. All dimensionless. "
    "secondary_per_focal: band_center focus minus the common band_short and band_long "
    "focus = secondary_per_focal x f_e, with f_e that common focal length; nearer zero "
    "means less secondary colour across the band. power_sum: the two elements' absolute "
    "powers summed, over the doublet's band_center power; lower means weaker elements. "
    "petzval_per_power: Petzval radius = -f_c / petzval_per_power, with f_c the "
    "band_center focal length (f_c = (1 + secondary_per_focal) x f_e); smaller in "
    "magnitude means a flatter field."
)


def _pair_numbers(a, b):
    """The three thin-doublet numbers of two ``(catalog, name, vd, pg_f, nd)`` tuples.

    With ``a`` the higher-Abbe glass and ``dv = a.vd - b.vd``: ``secondary_per_focal =
    (a.pg_f - b.pg_f) / dv``, ``power_sum = (a.vd + b.vd) / abs(dv)``,
    ``petzval_per_power = (a.vd / a.nd - b.vd / b.nd) / dv``. Unchanged when ``a`` and
    ``b`` swap. Returns ``None`` for all three on a ``None`` input or ``dv == 0``.
    """
    none = {"secondary_per_focal": None, "power_sum": None, "petzval_per_power": None}
    if None in (a[2], a[3], a[4], b[2], b[3], b[4]):
        return none
    if a[4] == 0 or b[4] == 0:
        return none
    if a[2] < b[2]:
        a, b = b, a
    dv = a[2] - b[2]
    if dv == 0:
        return none
    return {
        "secondary_per_focal": (a[3] - b[3]) / dv,
        "power_sum": (abs(a[2]) + abs(b[2])) / abs(dv),   # a band V can be negative
        "petzval_per_power": (a[2] / a[4] - b[2] / b[4]) / dv,
    }


def _pair_dict(a, b, delta_vd, delta_pg_f, score, anchor_row=None, band=False):
    """Build one result pair dict with the HIGHER-Vd glass as ``a`` for stability.

    With ``band`` the tuples carry band numbers, and the keys say so."""
    # Canonical orientation: the higher-Vd (crown-ish) glass first is a stable,
    # readable convention. a/b are (catalog, name, vd, pg_f, nd) tuples.
    if a[2] < b[2]:
        a, b = b, a
    # delta_tce = tce(second) - tce(first), the anchor first when there is one; None if either is unknown.
    first, second = (b, a) if anchor_row and (b[0], b[1]) == anchor_row[:2] else (a, b)
    delta_tce = None if None in (first[5], second[5]) else round(second[5] - first[5], 3)
    v, p, n, dv, dp = (("v_band", "p_band", "n_center", "delta_v_band", "delta_p_band") if band
                       else ("vd", "pg_f", "nd", "delta_vd", "delta_pg_f"))
    return {
        "a": {"catalog": a[0], "name": a[1], v: a[2], p: a[3], n: a[4]},
        "b": {"catalog": b[0], "name": b[1], v: b[2], p: b[3], n: b[4]},
        dv: delta_vd,
        dp: delta_pg_f,
        "score": score,
        "delta_tce": delta_tce,
        **_pair_numbers(a, b),
    }


def _emit_pairs(eligible, cluster_ids, max_delta_pg_f, min_delta_vd, anchor_row):
    """Run the sliding-window pairing and return the scored pair dicts (pre-dedup).

    ``eligible`` is sorted ascending by pg_f; ``cluster_ids`` is parallel to it and
    carries the physical-glass identity (same id => same physical glass). When
    ``anchor_row`` is given, only pairs that INCLUDE the anchor are kept (the
    anchor must itself be present in ``eligible``). Each emitted pair carries its
    endpoints' cluster ids so the dedup can group on PHYSICAL identity.

    SELF-PAIR exclusion: a pair (i, j) is dropped only when i and j are the SAME
    physical glass (same cluster id) OR the same (catalog, name). A same-name but
    different-properties cross-catalog pair (different cluster ids) is RETURNED.
    """
    pairs = []
    n = len(eligible)
    # The sliding window: ``hi`` advances so [i+1, hi) are the partners whose pg_f
    # is within max_delta_pg_f of glass i. Each glass pairs only forward (i < j),
    # so an emitted (A, B) never re-appears as (B, A).
    hi = 0
    for i in range(n):
        cat_i, name_i, vd_i, pgf_i, nd_i = eligible[i][:5]
        cid_i = cluster_ids[i]
        if hi < i + 1:
            hi = i + 1
        while hi < n and (eligible[hi][3] - pgf_i) <= max_delta_pg_f:
            hi += 1
        for j in range(i + 1, hi):
            cat_j, name_j, vd_j, pgf_j, nd_j = eligible[j][:5]
            cid_j = cluster_ids[j]
            # Self-pair exclusion: same physical glass (same cluster) OR the exact
            # same (catalog, name) row. A same-name-but-DIFFERENT-properties pair
            # (distinct clusters) is a legitimately-distinct pair and IS kept.
            if cid_i == cid_j:
                continue
            if cat_i == cat_j and name_i == name_j:
                continue
            delta_vd = abs(vd_i - vd_j)
            if delta_vd < min_delta_vd:
                continue
            delta_pg_f = abs(pgf_i - pgf_j)
            # Anchor mode: keep only pairs that include the anchor glass.
            if anchor_row is not None:
                a_cat, a_name = anchor_row[0], anchor_row[1]
                involves = (
                    (cat_i == a_cat and name_i == a_name)
                    or (cat_j == a_cat and name_j == a_name)
                )
                if not involves:
                    continue
            score = _score(delta_vd, delta_pg_f)
            pair = _pair_dict(
                eligible[i], eligible[j], delta_vd, delta_pg_f, score, anchor_row
            )
            # Stash the unordered physical-identity key for the dedup step.
            pair["_cluster_key"] = frozenset((cid_i, cid_j))
            pairs.append(pair)
    return pairs


def _top_pairs(eligible, cluster_ids, max_delta_p, min_delta_v, anchor_row, keep):
    """Band mode's pairing: the best ``keep`` distinct physical pairs, found in one bounded scan.

    A narrow band puts nearly every glass's p_band inside the pairing window, so the full pair
    list of ``_emit_pairs`` can run to millions. This keeps at most ``keep`` candidates, one per
    unordered pair of identity clusters, ranked by (score descending, then the a and b catalog
    and name), and builds result dicts only for those. Returns ``(pairs, truncated)``;
    ``truncated`` is True exactly when more than ``keep`` distinct physical pairs qualified.

    Skip rule: a pair's score is at most its V gap, so once ``keep`` pairs are held and the
    result is known to be truncated, a glass whose widest V gap inside its window (the window's
    running min and max V) is below the worst kept score is not scanned. Anchored, only the
    anchor's own pairs are scanned.
    """
    best = {}               # cluster key -> (rank, i, j, delta_v, delta_p, score)
    worst = None            # cluster key of the worst kept rank, None when stale
    truncated = False
    n = len(eligible)
    anchor_at = (None if anchor_row is None else
                 next(k for k, r in enumerate(eligible) if r[:2] == anchor_row[:2]))
    lo_q, hi_q = deque(), deque()     # window [i+1, hi): indices with increasing / decreasing V
    hi = 0
    for i in range(n):
        cat_i, name_i, v_i, p_i = eligible[i][:4]
        if hi < i + 1:
            hi = i + 1
        while hi < n and (eligible[hi][3] - p_i) <= max_delta_p:
            v = eligible[hi][2]
            while lo_q and eligible[lo_q[-1]][2] >= v:
                lo_q.pop()
            lo_q.append(hi)
            while hi_q and eligible[hi_q[-1]][2] <= v:
                hi_q.pop()
            hi_q.append(hi)
            hi += 1
        while lo_q and lo_q[0] <= i:
            lo_q.popleft()
        while hi_q and hi_q[0] <= i:
            hi_q.popleft()
        if not lo_q:
            continue
        if anchor_at is not None and i != anchor_at and not (i < anchor_at < hi):
            continue
        if truncated and len(best) >= keep:
            if worst is None:
                worst = max(best, key=lambda k: best[k][0])
            reach = max(eligible[hi_q[0]][2] - v_i, v_i - eligible[lo_q[0]][2])
            if reach < -best[worst][0][0]:
                continue
        for j in (range(i + 1, hi) if anchor_at is None or i == anchor_at else (anchor_at,)):
            cat_j, name_j, v_j, p_j = eligible[j][:4]
            if cluster_ids[i] == cluster_ids[j] or (cat_i == cat_j and name_i == name_j):
                continue
            delta_v = abs(v_i - v_j)
            if delta_v < min_delta_v:
                continue
            if anchor_row is not None and (cat_i, name_i) != anchor_row[:2] \
                    and (cat_j, name_j) != anchor_row[:2]:
                continue
            delta_p = abs(p_i - p_j)
            score = _score(delta_v, delta_p)
            a, b = (eligible[j], eligible[i]) if v_i < v_j else (eligible[i], eligible[j])
            rank = (-score, a[0], a[1], b[0], b[1])
            key = frozenset((cluster_ids[i], cluster_ids[j]))
            entry = (rank, i, j, delta_v, delta_p, score)
            cur = best.get(key)
            if cur is not None:
                if rank < cur[0]:
                    best[key] = entry
                    worst = None
                continue
            if len(best) < keep:
                best[key] = entry
                worst = None
                continue
            truncated = True
            if worst is None:
                worst = max(best, key=lambda k: best[k][0])
            if rank < best[worst][0]:
                del best[worst]
                best[key] = entry
                worst = None
    kept = sorted(best.values())
    pairs = [_pair_dict(eligible[i], eligible[j], dv, dp, score, anchor_row, True)
             for _rank, i, j, dv, dp, score in kept]
    return pairs, truncated


def _dedupe_by_physical_pair(pairs):
    """Collapse result-pairs that are the SAME unordered pair of PHYSICAL glasses.

    The SAME physical glass is often redistributed across catalogs (e.g.
    ``ACRYLIC`` in MISC / MISC1 with identical properties), so ``(A@MISC, B)`` and
    ``(A@MISC1, B)`` — same physical A, same physical B — are the SAME physical
    pairing and must not both be returned. We key on the UNORDERED pair of PHYSICAL
    identity cluster ids and keep the highest-scoring representative.

    Crucially this collapses ONLY true duplicates: two pairs whose endpoints differ
    in EITHER physical glass (a same-name-but-different-properties endpoint lands in
    a different cluster) carry different keys and stay DISTINCT. The frozenset key
    also subsumes the (B, A) reversal.
    """
    best = {}
    for p in pairs:
        key = p["_cluster_key"]
        prev = best.get(key)
        if prev is None or p["score"] > prev["score"]:
            best[key] = p
    out = []
    for p in best.values():
        p.pop("_cluster_key", None)
        out.append(p)
    return out


def _build_pool(db_conn, catalogs, excluded, anchor_row, max_delta_pg_f, min_delta_vd, loaded=None):
    """Build the pairing pool; return ``(pool, left_out_kinds, unclassified)``.

    The pool is the pair-eligible rows inside the ``catalogs`` set whose kind is not in
    ``excluded``, plus the anchor row (added ONCE when it is not already there, before
    the pool is sorted by pg_f; the anchor is never left out and never counted). The
    counts are of ROWS, taken before the physical-glass de-duplication; in anchored
    mode only rows that pass the anchor's two numeric gates are counted, for
    ``left_out`` and for ``unclassified`` alike. ``loaded`` is band mode's pair-eligible rows
    (sorted by p_band); without it the visible pair-eligible rows are loaded here.
    """
    eligible = _load_pair_eligible(db_conn, catalogs) if loaded is None else loaded
    pool = []
    left_out_kinds = {}
    unclassified = 0
    for row in eligible:
        kind = material_kind(row[0], row[1])
        counted = True
        if anchor_row is not None:
            counted = (
                abs(row[3] - anchor_row[3]) <= max_delta_pg_f
                and abs(row[2] - anchor_row[2]) >= min_delta_vd
            )
        if kind in excluded:
            if counted:
                left_out_kinds[kind] = left_out_kinds.get(kind, 0) + 1
            continue
        if kind == "unclassified" and counted:
            unclassified += 1
        pool.append(row)
    if anchor_row is not None and not any(
        r[0] == anchor_row[0] and r[1] == anchor_row[1] for r in pool
    ):
        pool.append(anchor_row)
        pool.sort(key=lambda r: (r[3], r[0], r[1]))
    return pool, left_out_kinds, unclassified


def find_glass_pair(db_conn, params):
    """Find apochromat glass pairs (matched Pg,F, separated Vd); never raises.

    See the module docstring for the full contract + the sliding-window algorithm.
    """
    band = resolve_band(params)
    # The limits name the numbers they limit: the visible names without a band, the band names with one.
    limit_names = (("max_delta_p_band", "min_delta_v_band") if band is not None
                   else ("max_delta_pg_f", "min_delta_vd"))
    other = (("max_delta_pg_f", "min_delta_vd") if band is not None
             else ("max_delta_p_band", "min_delta_v_band"))
    wrong = [k for k in other if k in params]
    if wrong:
        why = ("limit the visible vd/pg_f; with a band use max_delta_p_band / min_delta_v_band"
               if band is not None else "need a band: give band_short, band_center and band_long (micrometres)")
        raise ToolParamError(f"{', '.join(wrong)}: these {why}")
    max_delta_pg_f = _validate_positive_number(
        limit_names[0], params.get(limit_names[0]), _DEFAULT_MAX_DELTA_PG_F
    )
    min_delta_vd = _validate_positive_number(
        limit_names[1], params.get(limit_names[1]), _DEFAULT_MIN_DELTA_VD
    )
    limit = _resolve_limit(params)
    catalogs = normalize_catalogs(params.get("catalog"))
    excluded = parse_exclude(params.get("exclude"))
    anchor_catalog = normalize_catalog(
        params.get("anchor_catalog"), "anchor_catalog"
    )
    check_catalogs_exist(db_conn, catalogs)

    anchor_row = None
    anchor = params.get("anchor")
    if anchor is not None:
        resolved, envelope = _resolve_anchor(
            db_conn, anchor, anchor_catalog, catalogs, band
        )
        if envelope is not None:
            return envelope
        if band is not None:
            anchor_row, envelope = _band_anchor(db_conn, resolved, band)
            if envelope is not None:
                return envelope
        elif not resolved[9]:
            a_vd, a_pgf, a_pgf_valid, a_vd_present, a_nd_valid = (
                resolved[2], resolved[3], resolved[5], resolved[6], resolved[7]
            )
            bad_nd_only = (
                a_vd is not None and a_pgf is not None and a_pgf_valid and a_vd_present
            )  # message choice only
            why = (
                "no valid index nd (out-of-band)" if bad_nd_only
                else "no computed Vd/Pg,F (out-of-band or flat dispersion)"
            )
            pairable = pairable_catalogs(db_conn, resolved[1], resolved[0])
            same_name = (
                f"anchor on the same name in {', '.join(pairable)}, whose row carries it; or "
                if pairable else ""
            )
            return error_envelope(
                _TOOL, "anchor_no_dispersion",
                f"anchor has {why}, so it can pair with nothing. {same_name}pick a partner "
                "by window: find_glasses with vd_min/vd_max and pg_f_min/pg_f_max around "
                "the values you want to match",
                anchor={"catalog": resolved[0], "name": resolved[1]},
                vd=a_vd, pg_f=a_pgf, pg_f_valid=bool(a_pgf_valid), nd_valid=bool(a_nd_valid),
                pairable_in=pairable,
            )
        else:
            anchor_row = (resolved[0], resolved[1], resolved[2], resolved[3], resolved[4], resolved[8])

    loaded, unavailable = (None, 0) if band is None else _load_band_eligible(db_conn, catalogs, band)
    eligible, left_out_kinds, unclassified = _build_pool(
        db_conn, catalogs, excluded, anchor_row, max_delta_pg_f, min_delta_vd, loaded
    )
    cluster_ids = _assign_identity_clusters(eligible)

    if band is not None:
        pairs, truncated = _top_pairs(
            eligible, cluster_ids, max_delta_pg_f, min_delta_vd, anchor_row, limit
        )
    else:
        pairs = _emit_pairs(eligible, cluster_ids, max_delta_pg_f, min_delta_vd, anchor_row)
        pairs = _dedupe_by_physical_pair(pairs)
    # Rank by score descending; tiebreak on names for determinism.
    pairs.sort(
        key=lambda p: (
            -p["score"], p["a"]["catalog"], p["a"]["name"],
            p["b"]["catalog"], p["b"]["name"],
        )
    )

    if band is None:
        truncated = len(pairs) > limit
    pairs = pairs[:limit]

    result = {
        "ok": True,
        "pairs": pairs,
        "pair_count": len(pairs),
        "truncated": truncated,
        "criterion": "matched_p_band_max_dv_band" if band is not None else "matched_pgf_max_dvd",
        "match_kind": "pair",
        limit_names[0]: max_delta_pg_f,
        limit_names[1]: min_delta_vd,
        "left_out": sum(left_out_kinds.values()),
        "caveat": _PAIR_CAVEAT_BAND if band is not None else _PAIR_CAVEAT,
    }
    if band is not None:
        result["band"] = list(band)
        result["band_unavailable"] = unavailable
    if left_out_kinds:
        result["left_out_kinds"] = left_out_kinds
    if unclassified:
        result["unclassified"] = unclassified
    if anchor_row is not None:
        result["anchor"] = {"catalog": anchor_row[0], "name": anchor_row[1]}
    return result


FIND_GLASS_PAIR_SPEC = ToolSpec(
    name="find_glass_pair",
    handler=find_glass_pair,
    required_params=(),
    description=(
        "Find apochromat / secondary-color glass PAIRS - two glasses with matched "
        "relative partial dispersion (small |delta-Pg,F|) and well-separated Abbe "
        "number (large |delta-Vd|), the doublet condition for cancelling secondary "
        "spectrum. Optionally anchor on one named glass to get its best partners; "
        "tune with max_delta_pg_f (the partial-dispersion mismatch limit) and "
        "min_delta_vd (the minimum Abbe separation). Vd and Pg,F are visible-band numbers "
        "(lines d, F, C, g). For a lens outside the visible give band_short, band_center and "
        "band_long in um (all three): pairs are then made on v_band = (n_center - 1) / (n_short - "
        "n_long) and p_band = (n_short - n_center) / (n_short - n_long), the limits are "
        "max_delta_p_band and min_delta_v_band (the visible names are refused with a band), a glass "
        "whose formula range does not cover the band, or whose V and P cannot be computed there, "
        "cannot pair (counted in band_unavailable), and an anchor that does not cover it is refused "
        "(wavelength_out_of_range). "
        "catalog takes one catalog or a comma-separated whitelist such as "
        "SCHOTT,OHARA; a name that matches no catalog is refused. By default the "
        "known non-lens kinds are left out: exclude lists the kinds to leave out "
        "(liquid, adhesive, plastic, gas, birefringent, other), the result counts "
        "them in left_out, and exclude=\"\" searches every row. An anchor glass is "
        "never left out by catalog or exclude. Results are ordered by score, a "
        "heuristic prefilter, and cut at limit; a smaller max_delta_pg_f brings "
        "low secondary-colour pairs to the top. Each pair also carries "
        "secondary_per_focal, power_sum and petzval_per_power for a thin cemented "
        "doublet of the pair, and delta_tce (thermal expansion of the second glass minus "
        "the first, the anchor first; null when either is unknown); read caveat in the result. Gotcha: an ambiguous bare anchor name returns an "
        "ambiguous_glass candidate list - qualify the catalog; without a band, an anchor whose row "
        "has no computed Vd/Pg,F or valid nd is refused (anchor_no_dispersion), and with one, an "
        "anchor whose band numbers cannot be computed is. See find_glasses to "
        "window-search single glasses. See lookup_glass for one glass's full data."
    ),
    kind="glass",
    param_types={
        "max_delta_pg_f": "number",
        "min_delta_vd": "number",
        "limit": "integer",
        "catalog": "string",
        "exclude": "string",
        "anchor": "string",
        "anchor_catalog": "string",
        "band_short": "number",
        "band_center": "number",
        "band_long": "number",
        "max_delta_p_band": "number",
        "min_delta_v_band": "number",
    },
)

TOOL_SPECS = (FIND_GLASS_PAIR_SPEC,)
