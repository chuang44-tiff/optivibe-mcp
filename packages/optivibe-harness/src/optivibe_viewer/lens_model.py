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


def system_block(lens):
    h, S = lens["hdr"], lens["surfs"]
    ap = {"label": "Aperture: see file", "value": None, "unit": ""}
    for key, label in (("ENPD", "EPD"), ("FNUM", "F/# (aperture)"), ("OBNA", "Object NA")):
        if key in h:
            ap = {"label": label, "value": float(_toks(lens, key)[0]), "unit": (_toks(lens, "UNIT") or ["MM"])[0].lower() if key == "ENPD" else ""}
            break
    ft = _toks(lens, "FTYP") + ["0"] * 4
    nf, nw = int(ft[2]), int(ft[3])
    ys = [float(v) for v in _toks(lens, "YFLN")][:nf]
    xs = [float(v) for v in _toks(lens, "XFLN")][:nf]
    wv = [float(w[1]) for w in h.get("WAVM", [])][:nw]
    pw = int(_toks(lens, "PWAV")[0]) if "PWAV" in h else 1
    return {"aperture": ap, "units": (_toks(lens, "UNIT") or ["MM"])[0], "gcat": h.get("GCAT", "").split(),
            "fields": {"type": "Angle" if ft[0] == "0" else "type " + ft[0], "unit": "deg" if ft[0] == "0" else "",
                       "values": ys, "count": nf, "short": len(ys) < nf, "x": xs if any(xs) else None},
            "waves": [{"um": w, "primary": i + 1 == pw} for i, w in enumerate(wv)],
            "stop": next((s["n"] for s in S if s["stop"]), None)}


# ---------------------------------------------------------------- sketch
def sag(c, k, y):
    return c * y * y / (1 + math.sqrt(1 - (1 + k) * c * c * y * y))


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
                    z[i + 1] + sag(b["c"], b["k"], yb) - z[i] - sag(a["c"], a["k"], ya)])
    return out


def sketch(S):
    bad = _undrawable(S)
    if bad:
        return {"drawable": False, "reason": bad[0], "at": bad[1]}
    N, z = len(S), _zpos(S)

    def face(i):
        s = S[i]
        return [(z[i] + sag(s["c"], s["k"], s["diam"] * j / 16), s["diam"] * j / 16) for j in range(17)]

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
def trace(S, ns, y0, ang, clip=True, upto=None):
    """One ray from the vertex plane of surface 1. Returns (status, at, hits, (Y, M) at the image).
    status ok|miss|TIR|clipped; hits are [z, y] in sketch coordinates; clip=False ignores apertures."""
    N = len(S)
    M, Nz, y, z, zv, hits = math.sin(ang), math.cos(ang), y0, 0.0, 0.0, []
    for i in range(1, (upto or N - 1) + 1):
        s = S[i]
        c, k = s["c"], s["k"]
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
        Y, Z = y + t * M, z + t * Nz
        hits.append([zv + Z, Y])
        if clip and i < N - 1 and abs(Y) > s["diam"] * (1 + 1e-6):
            return "clipped", s["n"], hits, None
        if i == upto:
            return "ok", s["n"], hits, None
        if i == N - 1:
            return "ok", s["n"], hits, (Y, M)
        nx, nz = c * Y, c * (1 + k) * Z - 1.0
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


def rays_for(lens, rows=None):
    S, h = lens["surfs"], lens["hdr"]
    no = lambda why: {"ok": False, "reason": why}  # noqa: E731
    sk = sketch(S)
    if not sk["drawable"]:
        return no("sketch not drawable")
    for s in S:
        if s["type"] != "STANDARD":
            return no("asphere at S%d" % s["n"])
    ft = (_toks(lens, "FTYP") + ["0"] * 4)
    if "ENPD" not in h:
        return no("aperture type not supported")
    if ft[0] != "0":
        return no("field type not supported")
    if not math.isinf(S[0]["t"]):
        return no("finite object not supported")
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
    enpd, st = float(_toks(lens, "ENPD")[0]), sysb["stop"]
    r_stop = _stop_height(S, ns, enpd / 2, 0.0, st)
    if r_stop is None:
        return no("marginal ray does not reach the stop")
    track = sum(s["t"] for s in S[1:-1])
    out, counts, lost, marg = [], {}, [], None
    for fi, deg in enumerate(sysb["fields"]["values"]):
        ang = math.radians(deg)
        for p in (-1, -0.5, 0, 0.5, 1):
            y0 = aim(S, ns, ang, p, epp, enpd, r_stop, st)
            if y0 is None:
                status, at, hits, end = "unaimed", None, [], None
            else:
                status, at, hits, end = trace(S, ns, y0, ang, clip=True)
                hits = [[-0.1 * track, y0 - 0.1 * track * math.tan(ang)]] + hits
            counts[status] = counts.get(status, 0) + 1
            if status != "ok":
                lost.append("%s at S%s" % (status, at) if at else status)
            if fi == 0 and p == 1:
                marg = end
            out.append({"f": fi, "p": p, "status": status, "at": at, "pts": _round(hits)})
    env = []
    for i in range(1, len(S) - 1):
        hs = [abs(r["pts"][i][1]) for r in out if r["status"] == "ok"]
        env.append(max(hs) / S[i]["diam"] if hs and S[i]["diam"] > 0 else None)
    return {"ok": True, "wave": pw, "rays": out, "counts": counts, "n": len(out), "n_ok": counts.get("ok", 0), "lost": lost,
            "ray_check": {"efl": efl, "epp": epp, "r_stop": r_stop, "stop_diam": S[st]["diam"],
                          "marginal_img_y": marg[0] if marg else None, "marginal_M": marg[1] if marg else None,
                          "envelope": env}, "glass_used": used}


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
        sk["caption"] = ("sketch + rays: %d of %d traced, %.4f um, meridional%s" % (r["n_ok"], r["n"], r["wave"], " (%s)" % lost if lost else "")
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
