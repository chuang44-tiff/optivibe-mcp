"""lens_model.py - the live run viewer's lens model. Pure functions; the caller reads the
bytes. The only file read here is the reference package's glass catalog. Python 3.8+.

API: parse_zmx(bytes) -> {"hdr", "surfs"} (ValueError if incomplete); same_lens(a, b);
lens_payload(lens, base=None) -> JSON-ready dict, infinity as "inf", with keys:
  system   {aperture {label, value, unit}, fields {type, unit, values, count, short, x}, waves [{um, primary}], units, stop, gcat}
  surfaces [{n, tag, type, asph, radius, rflag, thickness, tflag, glass, semi_d, conic, has_conic, vcon, comment}] (n == index)
  derived  {track|None, folded, wd, n_surf, stop, n_var, gaps [[a, b, "glass"|"air", centre, edge]]}
  sketch   {drawable: False, reason, at} or {drawable, elements [{surfs, glass, asph, pts, label_z, label_y}],
           profiles [{surf, outlined, pts}] for surfaces 1..N-1, faces [{surf}] (the outlined ones), stop {surf, z, h, bars}|None, image {surf, z, h}, bbox,
           rays {ok: False, reason} | {ok, wave, rays [{f, p, status, at, pts}], counts, n, n_ok, lost, ray_check, glass_used},
           caption}
  diff     None, or {comparable, summary?, cells {"<n>:<r|t|k|g|rf|tf>": {tier, old}|{flag}}, n1, n10, ng, glass [n]}
"""
from __future__ import annotations

import json
import math
import os
import sys

REL_TOL = 1e-9
_HDR_SAME = ("ENPD", "FNUM", "OBNA", "FTYP", "XFLN", "YFLN", "PWAV")


# ---------------------------------------------------------------- parser
def _num(s):
    return math.inf if s.upper() == "INFINITY" else float(s)


def parse_zmx(data):
    try:
        text = data.decode("utf-16") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else data.decode("utf-8", "replace")
    except (UnicodeDecodeError, AttributeError) as e:
        raise ValueError("undecodable zmx: %s" % e)
    hdr, blocks, cur, after = {}, [], None, False
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith("SURF "):
            try:
                cur = {"n": int(line.split()[1]), "k": {}, "parm": {}}
            except (IndexError, ValueError):
                raise ValueError("bad SURF line")
            blocks.append(cur)
        elif line.startswith("  "):
            if cur is not None:
                key, _, rest = line.strip().partition(" ")
                cur["k"].setdefault(key, rest)
                if key == "PARM":
                    try:
                        p = rest.split()
                        cur["parm"][int(p[0])] = float(p[1])
                    except (ValueError, IndexError):
                        raise ValueError("bad PARM line")
        elif cur is not None:
            if "SURF".startswith(line.strip()):
                raise ValueError("cut inside a SURF header")
            after = True
            break
        else:
            key, _, rest = line.partition(" ")
            if key == "WAVM":
                hdr.setdefault("WAVM", []).append(rest.split())
            else:
                hdr.setdefault(key, rest.strip())
    if len(blocks) < 3 or [b["n"] for b in blocks] != list(range(len(blocks))):
        raise ValueError("surface numbers are not 0..N-1")
    if not after:
        raise ValueError("no line after the last surface block")
    out = []
    try:
        for b in blocks:
            K = b["k"]
            if not all(x in K for x in ("TYPE", "CURV", "DISZ", "DIAM")):
                raise ValueError("SURF %d lacks TYPE, CURV, DISZ or DIAM" % b["n"])
            ct = K["CURV"].split()
            gl = K["GLAS"].split() if "GLAS" in K else []
            out.append(dict(
                n=b["n"], tag="", type=K["TYPE"].split()[0].upper(), c=float(ct[0]),
                rflag={"1": "V", "0": ""}.get(ct[1] if len(ct) > 1 else "0", "?"), t=_num(K["DISZ"].split()[0]),
                tflag="V" if "VDSZ" in K else ("S" if ("MAZH" in K or "PZUP" in K) else ""),
                glass=gl[0] if gl else "", glass_model=len(gl) > 1 and float(gl[1]) != 0,
                diam=float(K["DIAM"].split()[0]), mema=float(K.get("MEMA", "0").split()[0] or 0),
                k=float(K["CONI"].split()[0]) if "CONI" in K else 0.0, has_conic="CONI" in K, vcon="VCON" in K,
                parm=b["parm"], asph=any(v != 0 for v in b["parm"].values()),
                stop="STOP" in K, comment=K.get("COMM", "")))
    except (ValueError, IndexError) as e:
        raise ValueError("bad surface value: %s" % e)
    for s in out:
        s["tag"] = "S" if s["stop"] else ("O" if s["n"] == 0 else ("I" if s["n"] == len(out) - 1 else ""))
    return {"hdr": hdr, "surfs": out}


def _close(u, v):
    if u == v:
        return True
    if math.isinf(u) or math.isinf(v):
        return False
    return abs(u - v) <= REL_TOL * max(abs(u), abs(v))


def same_lens(a, b):
    sa, sb = a["surfs"], b["surfs"]
    if len(sa) != len(sb) or any(a["hdr"].get(k) != b["hdr"].get(k) for k in _HDR_SAME):
        return False
    if a["hdr"].get("WAVM") != b["hdr"].get("WAVM"):
        return False
    return all(x["type"] == y["type"] and x["glass"] == y["glass"] and _close(x["c"], y["c"]) and
               _close(x["t"], y["t"]) and _close(x["k"], y["k"]) and x["stop"] == y["stop"] and
               all(_close(x["parm"].get(i, 0.0), y["parm"].get(i, 0.0)) for i in set(x["parm"]) | set(y["parm"]))
               for x, y in zip(sa, sb))


def _radius(c):
    return math.inf if c == 0 else 1.0 / c


def fmt_r(R):
    return "Infinity" if math.isinf(R) else ("%.4f" % R if abs(R) < 1e4 else "%.3e" % R)


def fmt4(t):
    return "Infinity" if math.isinf(t) else "%.4f" % t


def _toks(lens, key):
    return lens["hdr"].get(key, "").split()


_FIELD_TYPES = {"0": "Angle", "1": "Object height", "2": "Paraxial image height", "3": "Real image height"}


def system_block(lens):
    h, S = lens["hdr"], lens["surfs"]
    ap = {"label": "Aperture: see file", "value": None, "unit": ""}
    for key, label in (("ENPD", "EPD"), ("FNUM", "F/# (aperture)"), ("OBNA", "Object NA")):
        if key in h:
            try:
                val = float(_toks(lens, key)[0])
            except (IndexError, ValueError):
                val = None
            ap = {"label": label, "value": val, "unit": (_toks(lens, "UNIT") or ["MM"])[0].lower() if key == "ENPD" else ""}
            break
    ft = _toks(lens, "FTYP") + ["0"] * 4
    nf, nw = int(ft[2]), int(ft[3])
    ys = [float(v) for v in _toks(lens, "YFLN")][:nf]
    xs = [float(v) for v in _toks(lens, "XFLN")][:nf]
    wv = [float(w[1]) for w in h.get("WAVM", [])][:nw]
    pw = int(_toks(lens, "PWAV")[0]) if "PWAV" in h else 1
    return {"aperture": ap, "units": (_toks(lens, "UNIT") or ["MM"])[0], "gcat": h.get("GCAT", "").split(),
            "fields": {"type": _FIELD_TYPES.get(ft[0], "type " + ft[0]),
                       "unit": "deg" if ft[0] == "0" else (_toks(lens, "UNIT") or ["MM"])[0].lower() if ft[0] in ("2", "3") else "",
                       "values": ys, "count": nf, "short": len(ys) < nf, "x": xs if any(xs) else None},
            "waves": [{"um": w, "primary": i + 1 == pw} for i, w in enumerate(wv)],
            "stop": next((s["n"] for s in S if s["stop"]), None)}


# ---------------------------------------------------------------- sketch
def sag(c, k, y):
    return c * y * y / (1 + math.sqrt(1 - (1 + k) * c * c * y * y))


def sag_s(s, y):
    """Full surface sag at height y: the conic, plus sum(parm[i] * y**(2*i)) for EVENASPH (parm[i] is the r^(2i) term,
    i = 1..8). A STANDARD surface is exactly sag(c, k, y)."""
    z = sag(s["c"], s["k"], y)
    if s["type"] == "EVENASPH":
        z += sum(v * y ** (2 * i) for i, v in s.get("parm", {}).items() if i >= 1)
    return z


def dsag_s(s, y):
    """d sag_s / dy, analytic. The conic part is c*y / sqrt(1 - (1+k) c^2 y^2)."""
    d = s["c"] * y / math.sqrt(1 - (1 + s["k"]) * s["c"] ** 2 * y * y)
    if s["type"] == "EVENASPH":
        d += sum(2 * i * v * y ** (2 * i - 1) for i, v in s.get("parm", {}).items() if i >= 1)
    return d


def _zpos(S):
    z = [0.0, 0.0]
    for i in range(1, len(S) - 1):
        z.append(z[i] + S[i]["t"])
    return z


def _undrawable(S):
    for s in S:
        if s["type"] not in ("STANDARD", "EVENASPH"):
            return "surface type %s" % s["type"], s["n"]
        if s["glass"].upper() == "MIRROR":
            return "mirror", s["n"]
        if (1 + s["k"]) * s["c"] ** 2 * s["diam"] ** 2 >= 1:
            return "semi-diameter beyond the sphere", s["n"]
    for s in S[1:-1]:
        if s["t"] < 0 or math.isinf(s["t"]):
            return "negative or infinite thickness", s["n"]
    return None


def _round(pts):
    return [[round(p[0], 5), round(p[1], 5)] for p in pts]


def edge_gaps(S):
    """Edge thickness per gap, the engine's check_clearance convention: glass = back face at its own DIAM minus front
    face at its own DIAM; air = both faces at the smaller DIAM."""
    z, out = _zpos(S), []
    for i in range(1, len(S) - 1):
        a, b = S[i], S[i + 1]
        ya, yb = (a["diam"], b["diam"]) if a["glass"] else (min(a["diam"], b["diam"]),) * 2
        out.append([i, i + 1, "glass" if a["glass"] else "air", a["t"],
                    z[i + 1] + sag_s(b, yb) - z[i] - sag_s(a, ya)])
    return out


def sketch(S):
    bad = _undrawable(S)
    if bad:
        return {"drawable": False, "reason": bad[0], "at": bad[1]}
    N, z = len(S), _zpos(S)

    def face(i):
        s = S[i]
        return [(z[i] + sag_s(s, s["diam"] * j / 16), s["diam"] * j / 16) for j in range(17)]

    def line(i):
        f = face(i)
        return [(zz, -y) for zz, y in reversed(f)] + f[1:]

    elements = []
    for i in range(1, N - 1):
        if S[i]["glass"]:
            a, b = S[i], S[i + 1]
            he = max(a["mema"], b["mema"], a["diam"], b["diam"])
            fa, fb = face(i), face(i + 1)
            pts = line(i) + [(fa[-1][0], he), (fb[-1][0], he)] + list(reversed(line(i + 1))) + [(fb[-1][0], -he), (fa[-1][0], -he)]
            elements.append({"surfs": [a["n"], b["n"]], "glass": a["glass"], "asph": "EVENASPH" in (a["type"], b["type"]),
                             "pts": _round(pts), "label_z": round(min(fa[-1][0], z[i]), 4), "label_y": round(he, 4)})
    profiles = [{"surf": i, "outlined": i < N - 1 and bool(S[i]["glass"] or S[i - 1]["glass"]),
                 "pts": _round(line(i))} for i in range(1, N)]
    stop = next((s for s in S if s["stop"]), None)
    maxh = max(max(s["diam"], s["mema"]) for s in S[1:])
    h = stop["diam"] if stop else 0
    return {"drawable": True, "elements": elements, "profiles": profiles, "faces": [{"surf": p["surf"]} for p in profiles if p["outlined"]],
            "stop": {"surf": stop["n"], "z": z[stop["n"]], "h": h, "bars": [[h, h * 1.15], [-h, -h * 1.15]]} if stop else None,
            "image": {"surf": N - 1, "z": z[N - 1], "h": S[-1]["diam"]},
            "bbox": [min([p[0] for e in elements for p in e["pts"]] + [0.0]), -maxh, z[N - 1], maxh]}


# ---------------------------------------------------------------- diff
def _rel(a, b):
    if a == b:
        return 0.0
    if math.isinf(a) or math.isinf(b) or a == 0 or b == 0:
        return 1.0
    return abs(a - b) / max(abs(a), abs(b))


def diff_lens(cur, base):
    A, B = cur["surfs"], base["surfs"]
    if len(A) != len(B):
        return {"comparable": False, "summary": "surface count changed %d -> %d, diff off" % (len(B), len(A))}
    cells, n1, n10, glass = {}, 0, 0, []
    for a, b in zip(A, B):
        for col, va, vb, old in (("r", a["c"], b["c"], fmt_r(_radius(b["c"]))), ("t", a["t"], b["t"], fmt4(b["t"])),
                                 ("k", a["k"], b["k"], "%.4f" % b["k"])):
            r = _rel(va, vb)
            if r > 0.01:
                cells["%d:%s" % (a["n"], col)] = {"tier": 2 if r > 0.10 else 1, "old": old}
                if col != "k":
                    n1, n10 = n1 + 1, n10 + (r > 0.10)
        if a["glass"] != b["glass"]:
            cells["%d:g" % a["n"]] = {"tier": 2, "old": "was " + (b["glass"] or "air")}
            glass.append(a["n"])
        for col, fa, fb in (("rf", a["rflag"], b["rflag"]), ("tf", a["tflag"], b["tflag"])):
            if fa != fb:
                cells["%d:%s" % (a["n"], col)] = {"flag": True}
    return {"comparable": True, "cells": cells, "n1": n1, "n10": n10, "ng": len(glass), "glass": glass}


# ---------------------------------------------------------------- glass index
_GLASS = {}


def glass_index():
    """(glass_dispersion module, {NAME: [rows]}) or (None, reason). Loaded once."""
    if "v" not in _GLASS:
        try:
            try:
                from optivibe_reference import glass_dispersion as gd
            except ImportError:
                sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "optivibe-reference", "src"))
                from optivibe_reference import glass_dispersion as gd
            with open(os.path.join(os.path.dirname(os.path.abspath(gd.__file__)), "data",
                                   "glass_catalog.json"), "rb") as f:
                _GLASS["v"] = (gd, _by_name(json.loads(f.read())["rows"]))
        except Exception as e:  # noqa: BLE001  any failure means "no rays", never a crash
            _GLASS["v"] = (None, str(e))
    return _GLASS["v"]


def _by_name(rows):
    idx = {}
    for r in rows:
        idx.setdefault(r["name"].upper(), []).append(r)
    return idx


def indices(lens, w, rows=None):
    """Index after each surface at wavelength w (um) -> (ns, None, used) or (None, reason, used)."""
    gd, idx = glass_index()
    if rows is not None:
        idx = _by_name(rows)
    if gd is None:
        return None, "glass data unavailable", {}
    gcat = [g.upper() for g in lens["hdr"].get("GCAT", "").split()]
    ns, used = [], {}
    for s in lens["surfs"]:
        if not s["glass"]:
            ns.append(1.0)
            continue
        if s["glass_model"]:
            return None, "model glass at S%d" % s["n"], used
        cands = [r for r in idx.get(s["glass"].upper(), []) if os.path.splitext(r["catalog"])[0].upper() in gcat]
        if not cands:
            return None, "glass %s not in GCAT catalogs" % s["glass"], used
        r = min(cands, key=lambda r: gcat.index(os.path.splitext(r["catalog"])[0].upper()))
        n = gd.index_at(r["formula"], r["cd"], w) if r["min_wave"] <= w <= r["max_wave"] else None
        if n is None:
            return None, "%s: no index at %g um" % (s["glass"], w), used
        ns.append(n)
        used[s["glass"]] = "%s %.6f" % (r["catalog"], n)
    return ns, None, used


# ---------------------------------------------------------------- paraxial
def paraxial(S, ns):
    """(EFL, entrance pupil position from surface 1). EFL from a marginal ray; the pupil by tracing from the stop
    centre backwards to surface 1 and finding where that ray crosses the axis."""
    N = len(S)
    y, nu = 1.0, 0.0
    for i in range(1, N - 1):
        nu -= y * S[i]["c"] * (ns[i] - ns[i - 1])
        if i < N - 2:
            y += S[i]["t"] * nu / ns[i]
    efl = -ns[N - 2] / nu
    st = next(s["n"] for s in S if s["stop"])
    y, nu = 0.0, ns[st - 1]
    for i in range(st - 1, 0, -1):
        y -= S[i]["t"] * nu / ns[i]
        nu += y * S[i]["c"] * (ns[i] - ns[i - 1])
    return efl, (0.0 if st == 1 else -y / (nu / ns[0]))


# ---------------------------------------------------------------- real meridional trace
def _newton_hit(s, y, z, M, Nz, t):
    """Newton on F(t) = z(t) - sag_s(y(t)) from the conic parameter t; None when it does not converge (1e-12 mm, 30 steps)."""
    try:
        for _ in range(30):
            Y = y + t * M
            F = z + t * Nz - sag_s(s, Y)
            if abs(F) < 1e-12:
                return t
            dF = Nz - dsag_s(s, Y) * M
            if dF == 0:
                return None
            t -= F / dF
        Y = y + t * M
        return t if abs(z + t * Nz - sag_s(s, Y)) < 1e-12 else None
    except (ValueError, OverflowError, ZeroDivisionError):
        return None


def trace(S, ns, y0, ang, clip=True, upto=None):
    """One ray from the vertex plane of surface 1. Returns (status, at, hits, (Y, M) at the image).
    status ok|miss|TIR|clipped; hits are [z, y] in sketch coordinates; clip=False ignores apertures."""
    N = len(S)
    M, Nz, y, z, zv, hits = math.sin(ang), math.cos(ang), y0, 0.0, 0.0, []
    for i in range(1, (upto or N - 1) + 1):
        s = S[i]
        c, k = s["c"], s["k"]
        asp = s["type"] == "EVENASPH"
        if c == 0:
            if Nz == 0:
                return "miss", s["n"], hits, None
            t = -z / Nz
        else:
            A = c * (M * M + (1 + k) * Nz * Nz)
            B = 2 * c * (y * M + (1 + k) * z * Nz) - 2 * Nz
            C = c * (y * y + (1 + k) * z * z) - 2 * z
            if abs(A) < 1e-15:
                t = -C / B
            else:
                disc = B * B - 4 * A * C
                if disc < 0:
                    return "miss", s["n"], hits, None
                r = [(-B + math.sqrt(disc)) / (2 * A), (-B - math.sqrt(disc)) / (2 * A)]
                t = min(r, key=lambda tt: abs(z + tt * Nz))
        if asp:
            t = _newton_hit(s, y, z, M, Nz, t)
            if t is None:
                return "miss", s["n"], hits, None
        Y, Z = y + t * M, z + t * Nz
        hits.append([zv + Z, Y])
        if clip and i < N - 1 and abs(Y) > s["diam"] * (1 + 1e-6):
            return "clipped", s["n"], hits, None
        if i == upto:
            return "ok", s["n"], hits, None
        if i == N - 1:
            return "ok", s["n"], hits, (Y, M)
        nx, nz = (dsag_s(s, Y), -1.0) if asp else (c * Y, c * (1 + k) * Z - 1.0)
        L = math.hypot(nx, nz)
        nx, nz = nx / L, nz / L
        cosi = nx * M + nz * Nz
        if cosi < 0:
            nx, nz, cosi = -nx, -nz, -cosi
        mu = ns[i - 1] / ns[i]
        rad = 1 - mu * mu * (1 - cosi * cosi)
        if rad < 0:
            return "TIR", s["n"], hits, None
        g = math.sqrt(rad) - mu * cosi
        M, Nz = mu * M + g * nx, mu * Nz + g * nz
        y, z, zv = Y, Z - s["t"], zv + s["t"]
    return "ok", S[-1]["n"], hits, None


def _stop_height(S, ns, y0, ang, st):
    status, _, hits, _ = trace(S, ns, y0, ang, clip=False, upto=st)
    return hits[st - 1][1] if status == "ok" and len(hits) >= st else None


def aim(S, ns, ang, p, epp, enpd, r_stop, st):
    """Secant solve of the launch height so the ray meets the stop at p * r_stop; trial traces do not clip."""
    f = lambda y0: (lambda h: None if h is None else h - p * r_stop)(_stop_height(S, ns, y0, ang, st))  # noqa: E731
    a = -epp * math.tan(ang) + p * enpd / 2
    b, fa = a + 0.05, f(a)
    if fa is None:
        return None
    if abs(fa) < 1e-9:
        return a
    fb = f(b)
    for _ in range(40):
        if fb is None or fb == fa:
            return None
        if abs(fb) < 1e-9:
            return b
        a, fa, b = b, fb, b - fb * (b - a) / (fb - fa)
        fb = f(b)
    return b if fb is not None and abs(fb) < 1e-9 else None


def _real_height_angle(S, ns, h, efl, epp, enpd, r_stop, st):
    """(angle in rad, None) whose real chief ray lands at image height h; (paraxial angle, reason) if the solve fails.
    The sign follows atan(h / efl); the solve matches |Y| to |h| on the positive side."""
    par = math.atan(h / efl)
    if h == 0:
        return 0.0, None
    sgn, target = (1.0 if par >= 0 else -1.0), abs(h)

    def f(a):
        y0 = aim(S, ns, a, 0, epp, enpd, r_stop, st)
        if y0 is None:
            return None
        status, _, _, end = trace(S, ns, y0, a, clip=False)
        return None if status != "ok" or end is None else abs(end[0]) - target

    a, b = abs(par), abs(par) * 1.01
    fa = f(a)
    if fa is None:
        return par, "real chief ray lost"
    if abs(fa) < 1e-9:
        return par, None
    fb = f(b)
    for _ in range(40):
        if fb is None:
            return par, "real chief ray lost"
        if abs(fb) < 1e-9:
            return sgn * b, None
        if fb == fa:
            break
        a, fa, b = b, fb, b - fb * (b - a) / (fb - fa)
        fb = f(b)
    if fb is not None and abs(fb) < 1e-9:
        return sgn * b, None
    return par, "real image height solve did not converge"


def _paraxial_mag(S, ns, t0):
    """Paraxial lateral magnification at a finite object distance t0 (negative for a real inverting image): an axial
    marginal ray from the object point, m = n0 * u0 / (n' * u') by the Lagrange invariant."""
    N = len(S)
    nu0 = ns[0]
    y, nu = t0 * 1.0, nu0
    for i in range(1, N - 1):
        nu -= y * S[i]["c"] * (ns[i] - ns[i - 1])
        if i < N - 2:
            y += S[i]["t"] * nu / ns[i]
    return nu0 / nu


def _launch(y_obj, ang, t0):
    """Height on the surface-1 vertex plane of the ray leaving the object point (-t0, y_obj) at angle ang."""
    return y_obj + t0 * math.tan(ang)


def _aim_finite(S, ns, y_obj, p, t0, epp, enpd, r_stop, st):
    """(launch height on the surface-1 vertex plane, angle) of the ray from the object point (-t0, y_obj) that meets the
    stop at p * r_stop, or None. Secant on the angle; trial traces do not clip. The launch is y0 = y_obj + t0 * tan(ang)."""
    def f(a):
        h = _stop_height(S, ns, _launch(y_obj, a, t0), a, st)
        return None if h is None else h - p * r_stop

    a = math.atan((p * enpd / 2 - y_obj) / (t0 + epp))
    b, fa = a + 0.05 / (t0 + epp), f(a)
    if fa is None:
        return None
    if abs(fa) < 1e-9:
        return _launch(y_obj, a, t0), a
    fb = f(b)
    for _ in range(40):
        if fb is None or fb == fa:
            return None
        if abs(fb) < 1e-9:
            return _launch(y_obj, b, t0), b
        a, fa, b = b, fb, b - fb * (b - a) / (fb - fa)
        fb = f(b)
    return (_launch(y_obj, b, t0), b) if fb is not None and abs(fb) < 1e-9 else None


def _real_height_object(S, ns, h, m, t0, epp, enpd, r_stop, st):
    """(object height, None) whose real chief ray lands at image height h, in the sketch's sign (a positive h lands
    above the axis, the object point below it for an inverting lens); (paraxial object height, reason) if the solve
    fails. Matches |Y| to |h| on the side the paraxial object height names."""
    par = h / m
    if h == 0:
        return 0.0, None
    sgn, target = (1.0 if par >= 0 else -1.0), abs(h)

    def f(y):
        r = _aim_finite(S, ns, sgn * y, 0, t0, epp, enpd, r_stop, st)
        if r is None:
            return None
        status, _, _, end = trace(S, ns, r[0], r[1], clip=False)
        return None if status != "ok" or end is None else abs(end[0]) - target

    a, b = abs(par), abs(par) * 1.01
    fa = f(a)
    if fa is None:
        return par, "real chief ray lost"
    if abs(fa) < 1e-9:
        return par, None
    fb = f(b)
    for _ in range(40):
        if fb is None:
            return par, "real chief ray lost"
        if abs(fb) < 1e-9:
            return sgn * b, None
        if fb == fa:
            break
        a, fa, b = b, fb, b - fb * (b - a) / (fb - fa)
        fb = f(b)
    if fb is not None and abs(fb) < 1e-9:
        return sgn * b, None
    return par, "real image height solve did not converge"


def rays_for(lens, rows=None):
    """The meridional ray set, or {ok: False, reason}. An exact-edge degeneracy in the trace (a zero denominator, a domain error, an
    overflow) is a typed no-rays reason, never an exception."""
    try:
        return _rays_for(lens, rows)
    except (ZeroDivisionError, ValueError, OverflowError, IndexError):
        return {"ok": False, "reason": "ray trace degenerate or a header value unreadable"}


def _rays_for(lens, rows=None):
    S, h = lens["surfs"], lens["hdr"]
    no = lambda why: {"ok": False, "reason": why}  # noqa: E731
    sk = sketch(S)
    if not sk["drawable"]:
        return no("sketch not drawable")
    for s in S:
        if s["type"] not in ("STANDARD", "EVENASPH"):
            return no("surface type %s at S%d not supported" % (s["type"], s["n"]))
    ft = (_toks(lens, "FTYP") + ["0"] * 4)
    if "ENPD" in h:
        ap_key = "ENPD"
    elif "FNUM" in h:
        ap_key = "FNUM"
    else:
        return no("aperture type %s not supported" % next((k for k in ("OBNA",) if k in h), "(none given)"))
    t0 = S[0]["t"]
    finite = not math.isinf(t0)
    if ft[0] not in (("0", "1", "2", "3") if finite else ("0", "2", "3")):
        return no("field type %s (%s) not supported" % (ft[0], _FIELD_TYPES.get(ft[0], "unknown")))
    if finite and not t0 > 0:
        return no("object distance %g is not positive" % t0)
    if (_toks(lens, "UNIT") or ["MM"])[0].upper() != "MM":
        return no("units %s" % _toks(lens, "UNIT")[0])
    nf = int(ft[2])
    if any(float(v) != 0 for v in _toks(lens, "XFLN")[:nf]):
        return no("X field")
    sysb = system_block(lens)
    pw = next((w["um"] for w in sysb["waves"] if w["primary"]), None)
    if pw is None or sysb["stop"] is None:
        return no("wavelength or stop not found")
    ns, why, used = indices(lens, pw, rows)
    if ns is None:
        return no(why)
    try:
        efl, epp = paraxial(S, ns)
    except ZeroDivisionError:
        return no("no paraxial focus")
    st = sysb["stop"]
    ap_from, fnum = "EPD", None
    if ap_key == "ENPD":
        enpd = float(_toks(lens, "ENPD")[0])
    else:
        try:
            fnum = float(_toks(lens, "FNUM")[0])
        except (IndexError, ValueError):
            return no("aperture F/# not readable")
        if not (fnum > 0 and math.isfinite(fnum)):
            return no("aperture F/# %s not usable" % _toks(lens, "FNUM")[0])
        enpd, ap_from = efl / fnum, "F/#"
        if not (enpd > 0 and math.isfinite(enpd)):
            return no("no positive entrance pupil from F/#")
    if finite:
        a_m = math.atan((enpd / 2) / (t0 + epp))
        r_stop = _stop_height(S, ns, _launch(0.0, a_m, t0), a_m, st)
    else:
        r_stop = _stop_height(S, ns, enpd / 2, 0.0, st)
    if r_stop is None:
        return no("marginal ray does not reach the stop")
    track = sum(s["t"] for s in S[1:-1])
    out, counts, lost, marg = [], {}, [], None
    angles, unsolved, y_objs = [], {}, []
    m = None
    if finite:
        m = _paraxial_mag(S, ns, t0)
        if ft[0] in ("2", "3") and not (m != 0 and math.isfinite(m)):
            return no("no paraxial magnification at object distance %g" % t0)
    for fi, v in enumerate(sysb["fields"]["values"]):
        if finite:
            if ft[0] == "0":
                yo = -(t0 + epp) * math.tan(math.radians(v))
            elif ft[0] == "1":
                yo = v
            elif ft[0] == "2":
                yo = v / m
            else:
                yo, why = _real_height_object(S, ns, v, m, t0, epp, enpd, r_stop, st)
                if why:
                    unsolved[fi] = why
            y_objs.append(yo)
            ch = None if fi in unsolved else _aim_finite(S, ns, yo, 0, t0, epp, enpd, r_stop, st)
            angles.append(ch[1] if ch else math.atan(-yo / (t0 + epp)))
        elif ft[0] == "0":
            angles.append(math.radians(v))
        elif ft[0] == "2":
            angles.append(math.atan(v / efl))
        else:
            a, why = _real_height_angle(S, ns, v, efl, epp, enpd, r_stop, st)
            angles.append(a)
            if why:
                unsolved[fi] = why
    for fi, ang in enumerate(angles):
        for p in (-1, -0.5, 0, 0.5, 1):
            if finite:
                la = None if fi in unsolved else _aim_finite(S, ns, y_objs[fi], p, t0, epp, enpd, r_stop, st)
                y0, ang_r = la if la else (None, ang)
            else:
                y0, ang_r = (None if fi in unsolved else aim(S, ns, ang, p, epp, enpd, r_stop, st)), ang
            if y0 is None:
                status, at, hits, end = "unaimed", None, [], None
            else:
                status, at, hits, end = trace(S, ns, y0, ang_r, clip=True)
                hits = [[-0.1 * track, y0 - 0.1 * track * math.tan(ang_r)]] + hits
            counts[status] = counts.get(status, 0) + 1
            if status != "ok":
                lost.append("%s at S%s" % (status, at) if at else status + (" (field %d: %s)" % (fi + 1, unsolved[fi]) if fi in unsolved else ""))
            if fi == 0 and p == 1:
                marg = end
            out.append({"f": fi, "p": p, "status": status, "at": at, "pts": _round(hits)})
    env = []
    for i in range(1, len(S) - 1):
        hs = [abs(r["pts"][i][1]) for r in out if r["status"] == "ok"]
        env.append(max(hs) / S[i]["diam"] if hs and S[i]["diam"] > 0 else None)
    res = {"ok": True, "wave": pw, "rays": out, "counts": counts, "n": len(out), "n_ok": counts.get("ok", 0), "lost": lost,
            "ray_check": {"efl": efl, "epp": epp, "r_stop": r_stop, "stop_diam": S[st]["diam"],
                          "marginal_img_y": marg[0] if marg else None, "marginal_M": marg[1] if marg else None,
                          "envelope": env}, "glass_used": used}
    res["field_from"] = {"0": "angle", "1": "object height", "2": "paraxial image height", "3": "real image height"}[ft[0]]
    res["aperture_from"] = ap_from
    if finite:
        res["object_distance"] = t0
        res["object_heights"] = y_objs
    if finite or ft[0] != "0":
        res["field_angles"] = [math.degrees(a) for a in angles]
    if fnum is not None:
        res["fnum"] = fnum
    return res


# ---------------------------------------------------------------- payload
def _json_ready(x):
    if isinstance(x, float):
        return ("inf" if x > 0 else "-inf") if math.isinf(x) else (None if x != x else x)
    if isinstance(x, dict):
        return {k: _json_ready(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_json_ready(v) for v in x]
    return x


def lens_payload(lens, base=None):
    S = lens["surfs"]
    sk = sketch(S)
    if sk["drawable"]:
        r = sk["rays"] = rays_for(lens)
        lost = ", ".join("%d %s" % (r["lost"].count(w), w) for w in sorted(set(r["lost"]))) if r["ok"] else ""
        extra = (", EPD from F/# %g" % r["fnum"] if r.get("aperture_from") == "F/#" else "") + (", fields from %s" % r["field_from"] if r.get("field_from") not in (None, "angle") else "") + (", object at %g mm" % r["object_distance"] if r.get("object_distance") is not None else "") if r["ok"] else ""
        ea = [s["n"] for s in S if s["type"] == "EVENASPH"]
        if r["ok"] and ea:
            extra += ", even asphere at " + ", ".join("S%d" % n for n in ea)
        sk["caption"] = ("sketch + rays: %d of %d traced, %.4f um, meridional%s%s" % (r["n_ok"], r["n"], r["wave"], extra, " (%s)" % lost if lost else "")
                         if r["ok"] else "sketch, no rays: %s" % r["reason"])
    folded = not sk["drawable"] and sk["reason"] in ("mirror", "negative or infinite thickness")
    surfaces = [{"n": s["n"], "tag": s["tag"], "type": s["type"], "asph": s["asph"], "radius": _radius(s["c"]),
                 "rflag": s["rflag"], "thickness": s["t"], "tflag": s["tflag"], "glass": s["glass"],
                 "semi_d": s["diam"], "conic": s["k"], "has_conic": s["has_conic"], "vcon": s["vcon"],
                 "comment": s["comment"]} for s in S]
    derived = {"track": None if folded else sum(s["t"] for s in S[1:-1]), "folded": folded, "wd": S[-2]["t"],
               "n_surf": len(S), "stop": next((s["n"] for s in S if s["stop"]), None),
               "n_var": sum(s["rflag"] == "V" for s in S) + sum(s["tflag"] == "V" for s in S) + sum(s["vcon"] for s in S),
               "gaps": edge_gaps(S) if sk["drawable"] else []}
    return _json_ready({"system": system_block(lens), "surfaces": surfaces, "derived": derived, "sketch": sk,
                        "diff": diff_lens(lens, base) if base is not None else None})
