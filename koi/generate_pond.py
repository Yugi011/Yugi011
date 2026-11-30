#!/usr/bin/env python3
"""
🎏  Koi pond generator  ·  github.com/Yugi011
==============================================

Draws assets/koi-pond.svg: a top-down pond with koi swimming in it.
Everything comes from math: no images, no GIFs, no JavaScript; just an SVG
with SMIL animations that this script writes by hand (Python standard library).

    python3 koi/generate_pond.py                 # seed = today's date (UTC)
    python3 koi/generate_pond.py --seed 42       # one specific pond
    python3 koi/generate_pond.py --out demo.svg --no-readme

How a koi swims
---------------
Each koi is a spine s ∈ [0, 1] (0 = nose, 1 = base of the tail) that
undulates with a traveling wave:

    y(s, t) = A(s) · sin(2π · (s/λ − t/T))

A(s) grows toward the tail, so the head barely moves while the tail sweeps.
The body, fins, eyes and color patches are defined in fish coordinates (s, v)
and projected onto that bent spine, so everything flexes together. FRAMES
frames are computed per tail beat and SVG interpolates between them with
<animate attributeName="d">. The route is a closed Catmull-Rom spline that the
koi follows with <animateMotion rotate="auto">.
"""

from __future__ import annotations

import argparse
import bisect
import datetime as dt
import math
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
W, H = 1000, 340      # pond size in px
FRAMES = 16           # frames per tail beat
TAU = math.tau

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]


# ─────────────────────────────── helpers ───────────────────────────────

def num(x: float) -> str:
    """Compact number with one decimal: 12.0 → '12', -0.04 → '0'."""
    s = f"{x:.1f}"
    if s.endswith(".0"):
        s = s[:-2]
    return "0" if s == "-0" else s


def P(p) -> str:
    return f"{num(p[0])} {num(p[1])}"


def mid(a, b):
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def closed_curve(pts) -> str:
    """Closed quadratic B-spline: a smooth curve through the midpoints."""
    m = [mid(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
    return "M" + P(m[-1]) + "".join(f"Q{P(p)} {P(m[i])}" for i, p in enumerate(pts)) + "Z"


def open_curve(pts) -> str:
    if len(pts) == 2:
        return f"M{P(pts[0])}L{P(pts[1])}"
    body = "".join(f"Q{P(pts[i])} {P(mid(pts[i], pts[i + 1]))}" for i in range(1, len(pts) - 1))
    return f"M{P(pts[0])}{body}L{P(pts[-1])}"


def anim(attr: str, frames: list[str], dur: float, begin: float = 0.0) -> str:
    """Looping animation through the frames and back to the first one."""
    vals = ";".join(frames + frames[:1])
    return (f'<animate attributeName="{attr}" dur="{dur:.2f}s" begin="{begin:.2f}s" '
            f'repeatCount="indefinite" values="{vals}"/>')


def morph(frames: list[str], attrs: str, dur: float, begin: float) -> str:
    return f'<path d="{frames[0]}" {attrs}>{anim("d", frames, dur, begin)}</path>'


def ease(dur: float, begin: float, attr: str, values: str, kind: str = "rotate") -> str:
    """Smooth back-and-forth sway with easing."""
    return (f'<animateTransform attributeName="{attr}" type="{kind}" values="{values}" '
            f'keyTimes="0;.5;1" calcMode="spline" keySplines=".45 0 .55 1;.45 0 .55 1" '
            f'dur="{dur:.1f}s" begin="{begin:.1f}s" repeatCount="indefinite"/>')


# ─────────────────────────────── varieties ───────────────────────────────
# Each patch (blob) lives in fish coordinates: center (sc, vc), radii (rs, rv).
# s runs nose → tail (in body lengths); v runs side to side (in units of the half-width W).

WHITE = "#f7f2ea"
REDS = ("#e2452c", "#d8392a", "#e8582f")
SUMI = "#1b1a1f"


def blob(rng, sc, vc, rs, rv, wob=0.16, npts=18):
    harm = [(k, rng.uniform(0.3, 1.0) * wob / (k - 1), rng.uniform(0, TAU)) for k in (2, 3, 4, 5)]
    return (sc, vc, rs, rv, harm, npts)


def red_patch(rng, sc, rs, vc, rv):
    """An irregular patch = the union of 2-3 overlapping blobs."""
    parts = [blob(rng, sc, vc, rs, rv, wob=.22)]
    for _ in range(rng.randint(1, 2)):
        parts.append(blob(rng, sc + rng.uniform(-0.6, 0.6) * rs, vc + rng.uniform(-0.45, 0.45),
                          rs * rng.uniform(0.5, 0.8), rv * rng.uniform(0.6, 0.9), wob=.22))
    return parts


def stepped_red(rng, head=True):
    """Stepped red patches (kohaku 'nidan/sandan' style)."""
    out = []
    if head:
        out += red_patch(rng, rng.uniform(0.13, 0.17), rng.uniform(0.075, 0.1),
                         rng.uniform(-0.25, 0.25), rng.uniform(0.75, 1.15))
    s = rng.uniform(0.26, 0.34)
    while s < 0.82:
        rs = rng.uniform(0.09, 0.15)
        out += red_patch(rng, s + rs, rs, rng.uniform(-0.5, 0.5), rng.uniform(0.6, 0.95))
        s += 2 * rs + rng.uniform(0.03, 0.1)
    return out


def kohaku(rng):
    return dict(desc="white and red", base=WHITE, fin="#fff7f0", fin_op=.5, rays="#ffffff",
                barbel="#e9e0d4", layers=[(rng.choice(REDS), stepped_red(rng, rng.random() < .85))])


def sanke(rng):
    sumi = [blob(rng, rng.uniform(0.3, 0.88), rng.uniform(-0.75, 0.75), rng.uniform(0.022, 0.045),
                 rng.uniform(0.18, 0.4), wob=.25, npts=12) for _ in range(rng.randint(3, 6))]
    return dict(desc="white, red and black", base=WHITE, fin="#fff7f0", fin_op=.5, rays="#ffffff",
                barbel="#e9e0d4", layers=[(rng.choice(REDS), stepped_red(rng)), (SUMI, sumi)])


def showa(rng):
    whites = [blob(rng, rng.uniform(0.28, 0.85), rng.uniform(-0.6, 0.6), rng.uniform(0.07, 0.14),
                   rng.uniform(0.6, 1.1)) for _ in range(rng.randint(2, 3))]
    reds = [blob(rng, rng.uniform(0.12, 0.2), rng.uniform(-0.2, 0.2), rng.uniform(0.07, 0.1),
                 rng.uniform(0.8, 1.3))]
    reds += [blob(rng, rng.uniform(0.35, 0.8), rng.uniform(-0.4, 0.4), rng.uniform(0.07, 0.13),
                  rng.uniform(0.7, 1.3)) for _ in range(rng.randint(1, 2))]
    sumi = [blob(rng, rng.uniform(0.15, 0.7), rng.uniform(-0.5, 0.5), rng.uniform(0.03, 0.06),
                 rng.uniform(0.3, 0.6), wob=.3, npts=12) for _ in range(rng.randint(1, 3))]
    return dict(desc="black, red and white", base=SUMI, fin="#ece6dc", fin_op=.42, rays="#ffffff",
                barbel="#3a3840", layers=[("#f2ede4", whites), (rng.choice(REDS), reds), (SUMI, sumi)])


def tancho(rng):
    rs = rng.uniform(0.06, 0.075)
    spot = blob(rng, rng.uniform(0.13, 0.155), 0.0, rs, rs / 0.148, wob=.04, npts=18)
    return dict(desc="a single red spot on the head", base=WHITE, fin="#fff7f0", fin_op=.5,
                rays="#ffffff", barbel="#e9e0d4", layers=[("#d9262e", [spot])])


def ogon(rng):
    return dict(desc="metallic gold", base=None, ogon=True, fin="#f7cb57", fin_op=.55,
                rays="#fff2c2", barbel="#e8b43a", layers=[])


def shusui(rng):
    sides = [blob(rng, rng.uniform(0.5, 0.6), side * rng.uniform(1.0, 1.15), rng.uniform(0.25, 0.33),
                  rng.uniform(0.35, 0.5), wob=.12, npts=22) for side in (1, -1)]
    dots, s = [], 0.2
    while s < 0.86:
        for side in (1, -1):
            dots.append(blob(rng, s, side * 0.3, 0.018, 0.17, wob=.05, npts=7))
        s += rng.uniform(0.055, 0.07)
    return dict(desc="blue with red flanks", base="#8fb1c6", fin="#e47a50", fin_op=.5,
                rays="#ffd2bd", barbel="#7c9cb0", layers=[(rng.choice(REDS), sides), ("#2d4b61", dots)])


VARIETIES = {"Kohaku": kohaku, "Sanke": sanke, "Showa": showa,
             "Tancho": tancho, "Yamabuki Ogon": ogon, "Shusui": shusui}

# Tail fin in (s, v/W) coordinates: two forked lobes.
TAIL = [(0.94, 0.20), (1.04, 0.36), (1.16, 0.66), (1.30, 0.98), (1.45, 1.16),
        (1.42, 0.80), (1.36, 0.42), (1.31, 0.10),
        (1.31, -0.10), (1.36, -0.42), (1.42, -0.80), (1.45, -1.16),
        (1.30, -0.98), (1.16, -0.66), (1.04, -0.36), (0.94, -0.20)]
TAIL_RAYS = [(1.41, 1.02), (1.40, 0.66), (1.33, 0.30)]
# Pectoral fin: (a toward the tail, b outward) in units of the body length L.
PEC = [(-0.03, 0.0), (-0.015, 0.07), (0.03, 0.15), (0.10, 0.205), (0.165, 0.185),
       (0.17, 0.11), (0.10, 0.03), (0.03, -0.01)]
PEC_RAYS = [(0.02, 0.135), (0.09, 0.185), (0.15, 0.165)]


# ─────────────────────────────────── koi ───────────────────────────────────

class Koi:
    def __init__(self, rng, uid, variety, L, depth):
        self.uid, self.variety, self.L, self.depth = uid, variety, L, depth
        self.W = 0.148 * L                       # max half-width of the body
        self.lam = rng.uniform(1.0, 1.15)        # wavelength (in body lengths)
        self.speed = L * rng.uniform(0.36, 0.46) # px/s
        self.period = 0.62 * L / self.speed      # one tail beat ≈ 0.62 body lengths
        self.tail_len = rng.uniform(0.92, 1.12)
        self.fin_phase = rng.uniform(0, TAU)
        self.beat_begin = -rng.uniform(0, self.period)
        self.spec = VARIETIES[variety](rng)
        self.route = None
        self.dur = self.begin = 0.0

    # --- anatomy ---
    def width(self, s):
        Wd = self.W
        if s <= 0:
            return 0.0
        if s < 0.33:
            return Wd * (1 - ((0.33 - s) / 0.33) ** 2) ** 0.62
        if s <= 1.0:
            return Wd * (1 - 0.8 * ((s - 0.33) / 0.67) ** 1.45)
        return Wd * max(0.12, 0.2 - 0.6 * (s - 1))

    def amp(self, s):
        u = max(0.0, s - 0.12) / 0.88
        return self.L * (0.010 + 0.072 * u ** 1.7)

    def spine(self, s, ph):
        return ((0.35 - s) * self.L, self.amp(s) * math.sin(TAU * s / self.lam - ph))

    def basis(self, s, ph):
        x, y = self.spine(s, ph)
        x2, y2 = self.spine(s + 0.004, ph)
        tx, ty = x2 - x, y2 - y
        d = math.hypot(tx, ty)
        tx, ty = tx / d, ty / d
        return x, y, tx, ty, -ty, tx

    def map(self, s, v, ph):
        x, y, _, _, nx, ny = self.basis(s, ph)
        return (x + nx * v, y + ny * v)

    def fin(self, s_att, side, scale, alpha, ph, shape):
        x, y, tx, ty, nx, ny = self.basis(s_att, ph)
        bv = side * self.width(s_att) * 0.62
        bx, by = x + nx * bv, y + ny * bv
        ox, oy = nx * side, ny * side
        ca, sa = math.cos(alpha), math.sin(alpha)
        k = self.L * scale
        out = []
        for a, b in shape:
            a2, b2 = a * ca + b * sa, -a * sa + b * ca
            out.append((bx + (tx * a2 + ox * b2) * k, by + (ty * a2 + oy * b2) * k))
        return out

    def blob_sv(self, b):
        sc, vc, rs, rv, harm, npts = b
        pts = []
        for j in range(npts):
            th = TAU * j / npts
            r = 1 + sum(a * math.sin(k * th + p) for k, a, p in harm)
            s = min(max(sc + rs * r * math.cos(th), 0.004), 0.995)
            v = (vc + rv * r * math.sin(th)) * self.W
            lim = 0.95 * self.width(s)
            pts.append((s, min(max(v, -lim), lim)))
        return pts

    # --- frames ---
    def build_frames(self):
        Wd, sp = self.W, self.spec
        N = 17
        S = [1.04 * 0.5 * (1 - math.cos(math.pi * i / N)) for i in range(N + 1)]
        tl = self.tail_len
        tail_sv = [(s if s <= 1 else 1 + (s - 1) * tl, v * Wd) for s, v in TAIL]
        rays_sv = []
        for side in (1, -1):
            for s1, v1 in TAIL_RAYS:
                s1 = 1 + (s1 - 1) * tl
                rays_sv.append([(0.97 + (s1 - 0.97) * k / 3, side * (0.06 + (v1 - 0.06) * k / 3) * Wd)
                                for k in range(4)])
        layers = [[self.blob_sv(b) for b in blobs] for _, blobs in sp["layers"]]
        F = {k: [] for k in ("body", "tail", "trays", "pec", "pel", "frays", "hl1", "hl2",
                             "dorsal", "barb", "ex1", "ey1", "ex2", "ey2")}
        F["layers"] = [[] for _ in layers]
        for i in range(FRAMES):
            ph = TAU * i / FRAMES

            def m(s, v):
                return self.map(s, v, ph)

            body = [m(s, self.width(s)) for s in S] + [m(s, -self.width(s)) for s in reversed(S[1:])]
            F["body"].append(closed_curve(body))
            F["tail"].append(closed_curve([m(s, v) for s, v in tail_sv]))
            F["trays"].append("".join(open_curve([m(s, v) for s, v in r]) for r in rays_sv))
            flap = 0.12 + 0.2 * math.sin(ph + self.fin_phase)
            F["pec"].append("".join(closed_curve(self.fin(0.25, sd, 1.0, flap, ph, PEC)) for sd in (1, -1)))
            pflap = 0.3 + 0.15 * math.sin(ph + self.fin_phase + 1.6)
            F["pel"].append("".join(closed_curve(self.fin(0.6, sd, 0.5, pflap, ph, PEC)) for sd in (1, -1)))
            rays = []
            for sd in (1, -1):
                for tip in PEC_RAYS:
                    a, b = self.fin(0.25, sd, 1.0, flap, ph, [(0.0, 0.01), tip])
                    rays.append(f"M{P(a)}L{P(b)}")
            F["frays"].append("".join(rays))
            F["hl1"].append(open_curve([m(0.07 + 0.68 * k / 7, 0) for k in range(8)]))
            F["hl2"].append(open_curve([m(0.1 + 0.48 * k / 5, 0) for k in range(6)]))
            F["dorsal"].append(open_curve([m(0.36 + 0.36 * k / 4, 0) for k in range(5)]))
            F["barb"].append("".join(open_curve([m(0.03, sd * 0.1 * Wd), m(0.005, sd * 0.32 * Wd),
                                                 m(-0.01, sd * 0.5 * Wd)]) for sd in (1, -1)))
            we = self.width(0.075) * 0.8
            for tag, v in (("1", we), ("2", -we)):
                ex, ey = m(0.075, v)
                F["ex" + tag].append(num(ex))
                F["ey" + tag].append(num(ey))
            for li, layer in enumerate(layers):
                F["layers"][li].append("".join(closed_curve([m(s, v) for s, v in b]) for b in layer))
        return F

    def svg_defs(self) -> str:
        u, T, b, sp, Wd = self.uid, self.period, self.beat_begin, self.spec, self.W
        F = self.build_frames()
        out = []
        base = sp["base"]
        if sp.get("ogon"):
            base = f"url(#{u}og)"
            out.append(f'<linearGradient id="{u}og" gradientUnits="userSpaceOnUse" x1="0" y1="{num(-Wd)}" '
                       f'x2="0" y2="{num(Wd)}"><stop offset="0" stop-color="#c7850f"/>'
                       '<stop offset=".32" stop-color="#f6c443"/><stop offset=".5" stop-color="#ffe9a3"/>'
                       '<stop offset=".68" stop-color="#f6c443"/><stop offset="1" stop-color="#c7850f"/>'
                       '</linearGradient>')
        out.append(f'<path id="{u}b" d="{F["body"][0]}">{anim("d", F["body"], T, b)}</path>')
        fin, fop, rays = sp["fin"], sp["fin_op"], sp["rays"]
        g = [f'<animateMotion dur="{self.dur:.1f}s" begin="{self.begin:.1f}s" repeatCount="indefinite" '
             f'rotate="auto" path="{self.route.d}"/>',
             morph(F["tail"], f'fill="{fin}" fill-opacity="{fop}"', T, b),
             morph(F["trays"], f'fill="none" stroke="{rays}" stroke-opacity=".3" stroke-width=".7"', T, b),
             morph(F["pel"], f'fill="{fin}" fill-opacity="{fop}"', T, b),
             morph(F["pec"], f'fill="{fin}" fill-opacity="{fop}"', T, b),
             morph(F["frays"], f'fill="none" stroke="{rays}" stroke-opacity=".3" stroke-width=".6"', T, b),
             morph(F["barb"], f'fill="none" stroke="{sp["barbel"]}" stroke-width=".8" stroke-linecap="round"', T, b),
             f'<use href="#{u}b" fill="{base}"/>']
        for (color, _), frames in zip(sp["layers"], F["layers"]):
            if frames and frames[0]:
                g.append(morph(frames, f'fill="{color}"', T, b))
        # edge shading: the same outline, stroked dark
        g.append(f'<use href="#{u}b" fill="none" stroke="#000" stroke-opacity=".09" stroke-width="{num(Wd * .55)}"/>')
        g.append(f'<use href="#{u}b" fill="none" stroke="#000" stroke-opacity=".1" stroke-width="{num(Wd * .22)}"/>')
        shimmer = ('<animate attributeName="stroke-opacity" values=".16;.4;.16" dur="3.4s" '
                   'repeatCount="indefinite"/>') if sp.get("ogon") else ""
        g.append(f'<path d="{F["hl1"][0]}" fill="none" stroke="#fff" stroke-opacity=".1" '
                 f'stroke-width="{num(Wd * .8)}" stroke-linecap="round">{anim("d", F["hl1"], T, b)}</path>')
        g.append(f'<path d="{F["hl2"][0]}" fill="none" stroke="#fff" stroke-opacity=".16" '
                 f'stroke-width="{num(Wd * .32)}" stroke-linecap="round">{anim("d", F["hl2"], T, b)}{shimmer}</path>')
        g.append(morph(F["dorsal"], 'fill="none" stroke="#000" stroke-opacity=".16" stroke-width="1.1" '
                                    'stroke-linecap="round"', T, b))
        r = num(self.L * 0.021)
        for tag in ("1", "2"):
            g.append(f'<circle cx="{F["ex" + tag][0]}" cy="{F["ey" + tag][0]}" r="{r}" fill="#141010">'
                     f'{anim("cx", F["ex" + tag], T, b)}{anim("cy", F["ey" + tag], T, b)}</circle>')
        return "".join(out) + f'<g id="{u}">' + "".join(g) + "</g>"


# ─────────────────────────────────── routes ───────────────────────────────────

class Route:
    """Closed Catmull-Rom spline + arc-length sampling."""

    def __init__(self, pts):
        r1 = lambda p: (round(p[0], 1), round(p[1], 1))
        n = len(pts)
        self.segs = []
        for i in range(n):
            p0, p1, p2, p3 = pts[i - 1], pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
            c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
            c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
            self.segs.append((r1(p1), r1(c1), r1(c2), r1(p2)))
        self.d = "M" + P(self.segs[0][0]) + "".join(f"C{P(c1)} {P(c2)} {P(p2)}" for _, c1, c2, p2 in self.segs)
        self.poly = []
        for p0, c1, c2, p1 in self.segs:
            for j in range(64):
                t = j / 64
                mt = 1 - t
                self.poly.append((mt ** 3 * p0[0] + 3 * mt * mt * t * c1[0] + 3 * mt * t * t * c2[0] + t ** 3 * p1[0],
                                  mt ** 3 * p0[1] + 3 * mt * mt * t * c1[1] + 3 * mt * t * t * c2[1] + t ** 3 * p1[1]))
        self.cum = [0.0]
        ring = self.poly + self.poly[:1]
        for a, b in zip(ring, ring[1:]):
            self.cum.append(self.cum[-1] + math.dist(a, b))
        self.length = self.cum[-1]

    def at(self, f):
        """Point and tangent at fraction f of the loop (like animateMotion 'paced')."""
        target = (f % 1.0) * self.length
        i = min(bisect.bisect_right(self.cum, target) - 1, len(self.poly) - 1)
        a, b = self.poly[i], self.poly[(i + 1) % len(self.poly)]
        seg = self.cum[i + 1] - self.cum[i]
        u = (target - self.cum[i]) / seg if seg else 0.0
        d = math.dist(a, b) or 1.0
        return (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u), ((b[0] - a[0]) / d, (b[1] - a[1]) / d)

    def min_radius(self, window=30.0):
        """Minimum turning radius, measured over ~30 px windows of arc."""
        n = len(self.poly)
        hd, ln = [], []
        for i in range(n):
            a, b = self.poly[i], self.poly[(i + 1) % n]
            hd.append(math.atan2(b[1] - a[1], b[0] - a[0]))
            ln.append(math.dist(a, b))
        best = float("inf")
        for i in range(n):
            turn = length = 0.0
            j = i
            while length < window:
                turn += (hd[(j + 1) % n] - hd[j] + math.pi) % TAU - math.pi
                length += ln[j]
                j = (j + 1) % n
            if abs(turn) > 1e-9:
                best = min(best, length / abs(turn))
        return best

    def visible(self, margin=0):
        n = len(self.poly)
        inside = 0.0
        for i in range(n):
            x, y = self.poly[i]
            if margin <= x <= W - margin and margin <= y <= H - margin:
                inside += self.cum[i + 1] - self.cum[i]
        return inside / self.length


def oval_pts(rng, cx, cy, h, q, beta, rot, asym=0.0):
    """Closed loop defined by its CURVATURE: κ(u) ∝ (1 − cos 4πu)^q + β.

    Integrating curvature gives a curve with no corners and no sudden turns
    (q stretches the straights, β < 0 pinches it into a "peanut").
    """
    n, ph = 720, rng.uniform(0, TAU)
    f = [(1 - math.cos(2 * TAU * (i + .5) / n)) ** q + beta + asym * math.sin(TAU * (i + .5) / n + ph)
         for i in range(n)]
    k = [TAU * v / (sum(f) / n) for v in f]
    th = x = y = 0.0
    pts = []
    for i in range(n):
        pts.append((x, y))
        th += k[i] / n
        x += math.cos(th) / n
        y += math.sin(th) / n
    pts = [(px - x * i / n, py - y * i / n) for i, (px, py) in enumerate(pts)]  # close the loop exactly
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    sc = h / (max(ys) - min(ys))
    ox, oy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    c, s_ = math.cos(rot), math.sin(rot)
    m = max(14, round(sc / 45))          # one control point every ~45 px
    out = []
    for j in range(m):
        px, py = pts[j * n // m]
        px, py = (px - ox) * sc, (py - oy) * sc
        out.append((cx + px * c - py * s_, cy + px * s_ + py * c))
    return out


def eight_pts(rng, cx, cy, a, b, rot):
    """Lemniscate of Gerono (figure eight): x = a·sin t, y = b·sin 2t."""
    p1, e = rng.uniform(0, TAU), rng.uniform(0, 0.05)
    c, s_ = math.cos(rot), math.sin(rot)
    out = []
    for j in range(40):
        t = TAU * j / 40
        x, y = a * math.sin(t) * (1 + e * math.sin(t + p1)), b * math.sin(2 * t)
        out.append((cx + x * c - y * s_, cy + x * s_ + y * c))
    return out


def make_route(rng, L, kind, need_visible):
    for attempt in range(500):
        if kind == "eight":
            pts = eight_pts(rng, rng.uniform(450, 550), rng.uniform(160, 180),
                            rng.uniform(350, 420), rng.uniform(118, 135), rng.uniform(-0.05, 0.05))
        elif kind == "wide":     # long straights; the turns happen off-frame
            pts = oval_pts(rng, rng.uniform(420, 580), rng.uniform(158, 182), rng.uniform(240, 300),
                           rng.uniform(2.0, 3.0), rng.uniform(-0.4, -0.15), rng.uniform(-0.08, 0.08),
                           rng.uniform(0, 0.25))
        else:
            pts = oval_pts(rng, rng.uniform(320, 680), rng.uniform(158, 182), rng.uniform(190, 285),
                           rng.uniform(1.0, 2.2), rng.uniform(-0.35, 0.2), rng.uniform(-0.12, 0.12),
                           rng.uniform(0, 0.3))
        if rng.random() < 0.5:
            pts.reverse()
        route = Route(pts)
        if route.min_radius() >= 1.05 * L and route.visible() >= need_visible:
            return route
    print(f"  (fallback route for a {L:.0f} px koi)")
    return Route(oval_pts(rng, 500, 170, 280, 1.0, -0.3, 0))


# ─────────────────────────────── scenery ───────────────────────────────

def lily_pad(rng, idx, x, y, r, lotus) -> str:
    notch_dir, notch = rng.uniform(0, TAU), rng.uniform(0.16, 0.26)
    ph1, ph2 = rng.uniform(0, TAU), rng.uniform(0, TAU)
    rim = []
    for j in range(49):
        a = notch_dir + notch + (TAU - 2 * notch) * j / 48
        rr = r * (1 + 0.025 * math.sin(5 * a + ph1) + 0.015 * math.sin(9 * a + ph2))
        rim.append((rr * math.cos(a), rr * math.sin(a)))
    inner = (0.06 * r * math.cos(notch_dir), 0.06 * r * math.sin(notch_dir))
    d = "M" + P(inner) + "".join("L" + P(p) for p in rim) + "Z"
    veins = []
    nv = 11
    for j in range(nv):
        a = notch_dir + notch + 0.25 + (TAU - 2 * notch - 0.5) * j / (nv - 1)
        bend = rng.uniform(-0.08, 0.08)
        end = (0.9 * r * math.cos(a), 0.9 * r * math.sin(a))
        ctrl = (0.5 * r * math.cos(a + bend), 0.5 * r * math.sin(a + bend))
        veins.append(f"M{P(inner)}Q{P(ctrl)} {P(end)}")
    grad = f"pad{rng.randint(0, 1)}"
    sway = ease(rng.uniform(8, 13), -rng.uniform(0, 10), "transform", f"{-2.5:.1f};2.5;-2.5")
    s = [f'<g transform="translate({num(x)} {num(y)})"><g>{sway}',
         f'<path d="{d}" fill="url(#{grad})" stroke="#93c769" stroke-opacity=".55" stroke-width="1.3" '
         'stroke-linejoin="round"/>',
         f'<path d="{"".join(veins)}" fill="none" stroke="#b5dc8a" stroke-opacity=".22" stroke-width=".9"/>',
         f'<path d="M{P((-0.55 * r, -0.35 * r))}Q{P((-0.2 * r, -0.72 * r))} {P((0.3 * r, -0.62 * r))}" '
         'fill="none" stroke="#e6ffd0" stroke-opacity=".18" stroke-width="2.4" stroke-linecap="round"/>']
    if lotus:
        s.append(lotus_flower(rng, rng.uniform(-0.2, 0.2) * r, rng.uniform(-0.2, 0.2) * r,
                              max(13.0, r * rng.uniform(0.42, 0.55))))
    s.append("</g></g>")
    return "".join(s)


def petal(length, width) -> str:
    w, l = width, length
    return (f"M0 0C{num(w)} {num(-l * .25)} {num(w * .75)} {num(-l * .85)} 0 {num(-l)}"
            f"C{num(-w * .75)} {num(-l * .85)} {num(-w)} {num(-l * .25)} 0 0Z")


def lotus_flower(rng, x, y, R) -> str:
    rot0 = rng.uniform(0, 45)
    out = [f'<g transform="translate({num(x)} {num(y)}) rotate({num(rot0)})">',
           f'<circle cx="3" cy="4" r="{num(R * .9)}" fill="#0b2a20" opacity=".25"/>']
    for count, length, grad, off in ((8, R, "lotusA", 0), (8, R * .74, "lotusA", 22.5), (6, R * .48, "lotusB", 10)):
        d = petal(length, length * 0.42)
        for j in range(count):
            out.append(f'<path d="{d}" fill="url(#{grad})" transform="rotate({num(off + 360 * j / count)})"/>')
    out.append(f'<circle r="{num(R * .2)}" fill="#f6cf55"/>')
    out.append(f'<circle r="{num(R * .27)}" fill="none" stroke="#f9e08f" stroke-width="1.2" '
               'stroke-dasharray="1 1.6"/>')
    out.append("</g>")
    return "".join(out)


def ripple(x, y, dur, f, begin, R, rings=3, gap=0.42, life=2.8) -> str:
    """Rings expanding at (x, y) whenever the animation passes fraction f."""
    out = []
    e = 0.04 / dur
    for k in range(rings):
        st = f + k * gap / dur
        en = st + life / dur
        kt = f"0;{st - e:.4f};{st:.4f};{en:.4f};1"
        rr = R * (1 - 0.18 * k)
        common = f'dur="{dur:.1f}s" begin="{begin:.1f}s" repeatCount="indefinite" keyTimes="{kt}"'
        out.append(f'<circle cx="{num(x)}" cy="{num(y)}" r="0" fill="none" stroke="#d7f3ec" '
                   f'stroke-width="1.3" stroke-opacity="0">'
                   f'<animate attributeName="r" {common} values="0;0;2;{num(rr)};{num(rr)}" calcMode="spline" '
                   'keySplines="0 0 1 1;0 0 1 1;.15 .55 .35 1;0 0 1 1"/>'
                   f'<animate attributeName="stroke-opacity" {common} values="0;0;.55;0;0"/></circle>')
    st, en = f, f + 0.6 / dur
    out.append(f'<circle cx="{num(x)}" cy="{num(y)}" r="2.4" fill="#e9fbf6" opacity="0">'
               f'<animate attributeName="opacity" dur="{dur:.1f}s" begin="{begin:.1f}s" repeatCount="indefinite" '
               f'keyTimes="0;{st - e:.4f};{st:.4f};{en:.4f};1" values="0;0;.6;0;0"/></circle>')
    return "".join(out)


def place_pads(rng):
    pads, tries, n = [], 0, rng.randint(4, 6)
    while len(pads) < n and tries < 800:
        tries += 1
        r = rng.uniform(24, 46)
        band = rng.random()
        if band < 0.42:
            y = rng.uniform(-r * 0.35, 50)
        elif band < 0.84:
            y = rng.uniform(H - 50, H + r * 0.35)
        else:
            y = rng.uniform(110, 230)
        x = rng.uniform(-r * 0.3, W + r * 0.3)
        if all(math.hypot(x - px, y - py) > (r + pr) * 0.92 for px, py, pr in pads):
            pads.append((x, y, r))
    return pads


def petal_route(rng):
    y = [rng.uniform(40, H - 40) for _ in range(4)]
    xs = (-40, 300, 700, W + 40) if rng.random() < 0.5 else (W + 40, 700, 300, -40)
    return (f"M{num(xs[0])} {num(y[0])}C{num(xs[1])} {num(y[1])} {num(xs[2])} {num(y[2])} "
            f"{num(xs[3])} {num(y[3])}")


# ─────────────────────────────────── pond ───────────────────────────────────

def build_pond(seed: int, day: dt.date):
    rng = random.Random(seed)

    # koi: one star near the surface and two swimming deeper
    hero = rng.choice(["Kohaku", "Kohaku", "Sanke", "Tancho", "Showa"])
    rest = [v for v in VARIETIES if v != hero]
    rng.shuffle(rest)
    picks = [hero, rest[0], rest[1]]
    sizes = [rng.uniform(84, 92), rng.uniform(70, 78), rng.uniform(58, 66)]
    depth = [  # (shadow offset, blur, shadow opacity, koi opacity)
        ((13, 17), 4.5, .42, 1.0),
        ((9, 12), 3.5, .36, .95),
        ((6, 8), 2.5, .32, .9),
    ]
    kinds = [rng.choice(["eight", "oval", "oval"]), rng.choice(["oval", "wide", "eight"]),
             rng.choice(["wide", "oval"])]
    need = [.85, .65, .55]
    kois = []
    for i, variety in enumerate(picks):
        k = Koi(rng, f"k{i}", variety, sizes[i], depth[i])
        k.route = make_route(rng, k.L, kinds[i], need[i])
        k.dur = round(k.route.length / k.speed, 1)
        k.begin = -round(rng.uniform(0, k.dur), 1)
        kois.append(k)

    pads = place_pads(rng)
    def fits_lotus(p):
        x, y, r = p
        return r > 32 and 0.7 * r < x < W - 0.7 * r and 0.3 * r < y < H - 0.3 * r
    if not any(fits_lotus(p) for p in pads):  # always at least one visible lotus
        i = max(range(len(pads)), key=lambda j: pads[j][2])
        x, y, r = pads[i]
        r = max(r, 36)
        pads[i] = (min(max(x, 0.8 * r), W - 0.8 * r), min(max(y, 0.35 * r), H - 0.35 * r), r)
    lotus_ok = [i for i, p in enumerate(pads) if fits_lotus(p)]
    rng.shuffle(lotus_ok)
    lotus = set(lotus_ok[: rng.randint(1, 2)])

    def clear_spot(x, y, margin=40):
        return (margin < x < W - margin and 30 < y < H - 30 and
                all(math.hypot(x - px, y - py) > pr + 10 for px, py, pr in pads))

    # ripples: the koi rises to "kiss" the surface
    ripples = []
    for i, k in enumerate(kois[:2]):
        chosen = []
        for _ in range(200):
            if len(chosen) == (2 if i == 0 else 1):
                break
            f = rng.uniform(0.02, 0.86)
            if any(abs(f - c) < 0.25 for c in chosen):
                continue
            (px, py), (tx, ty) = k.route.at(f)
            hx, hy = px + tx * 0.38 * k.L, py + ty * 0.38 * k.L
            if clear_spot(hx, hy):
                chosen.append(f)
                ripples.append(ripple(hx, hy, k.dur, f, k.begin, rng.uniform(34, 46)))
    for _ in range(3):  # stray drops
        for _ in range(100):
            x, y = rng.uniform(60, W - 60), rng.uniform(40, H - 40)
            if clear_spot(x, y):
                d = rng.uniform(7, 12)
                ripples.append(ripple(x, y, d, 0.08, -rng.uniform(0, d), rng.uniform(22, 32), rings=2))
                break

    # ── defs ──
    defs = [
        f'<clipPath id="pond"><rect width="{W}" height="{H}" rx="22"/></clipPath>',
        '<linearGradient id="water" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#12494c"/><stop offset=".55" stop-color="#0c3a3f"/>'
        '<stop offset="1" stop-color="#082a31"/></linearGradient>',
        '<radialGradient id="glow" cx=".35" cy=".35" r=".6">'
        '<stop offset="0" stop-color="#4fb3a5" stop-opacity=".22"/>'
        '<stop offset="1" stop-color="#4fb3a5" stop-opacity="0"/></radialGradient>',
        '<radialGradient id="vignette" cx=".5" cy=".5" r=".72">'
        '<stop offset=".55" stop-color="#021216" stop-opacity="0"/>'
        '<stop offset="1" stop-color="#021216" stop-opacity=".62"/></radialGradient>',
        '<radialGradient id="cau"><stop offset="0" stop-color="#8ff0dc" stop-opacity=".16"/>'
        '<stop offset="1" stop-color="#8ff0dc" stop-opacity="0"/></radialGradient>',
        '<radialGradient id="padShadow"><stop offset=".55" stop-color="#000" stop-opacity=".34"/>'
        '<stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>',
        '<radialGradient id="pad0" cx=".42" cy=".38" r=".7"><stop offset="0" stop-color="#6fae52"/>'
        '<stop offset=".7" stop-color="#417f34"/><stop offset="1" stop-color="#2e6428"/></radialGradient>',
        '<radialGradient id="pad1" cx=".42" cy=".38" r=".7"><stop offset="0" stop-color="#86b24f"/>'
        '<stop offset=".7" stop-color="#4f8635"/><stop offset="1" stop-color="#386a2a"/></radialGradient>',
        '<linearGradient id="lotusA" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="#fff4f6"/>'
        '<stop offset=".55" stop-color="#f9c6d3"/><stop offset="1" stop-color="#e66f93"/></linearGradient>',
        '<linearGradient id="lotusB" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="#fffafb"/>'
        '<stop offset="1" stop-color="#f6b3c6"/></linearGradient>',
    ]
    for j, c in enumerate(("#4a7a70", "#2c5652", "#5e7f6a")):
        defs.append(f'<radialGradient id="pb{j}"><stop offset="0" stop-color="{c}" stop-opacity=".9"/>'
                    f'<stop offset=".7" stop-color="{c}" stop-opacity=".55"/>'
                    f'<stop offset="1" stop-color="{c}" stop-opacity="0"/></radialGradient>')
    for k in kois:
        (_, blur, op, _) = k.depth
        defs.append(f'<filter id="sh{k.uid}" x="-40%" y="-40%" width="180%" height="180%">'
                    f'<feGaussianBlur in="SourceAlpha" stdDeviation="{blur}"/>'
                    f'<feComponentTransfer><feFuncA type="linear" slope="{op}"/></feComponentTransfer></filter>')
        defs.append(k.svg_defs())

    # ── pond floor & light ──
    floor = []
    for _ in range(70):
        side = rng.random()
        if side < .3:
            x, y = rng.uniform(0, W), rng.uniform(0, 40)
        elif side < .6:
            x, y = rng.uniform(0, W), rng.uniform(H - 40, H)
        elif side < .75:
            x, y = rng.uniform(0, 45), rng.uniform(0, H)
        elif side < .9:
            x, y = rng.uniform(W - 45, W), rng.uniform(0, H)
        else:
            x, y = rng.uniform(0, W), rng.uniform(0, H)
        rx = rng.uniform(4, 13)
        floor.append(f'<ellipse cx="{num(x)}" cy="{num(y)}" rx="{num(rx)}" ry="{num(rx * rng.uniform(.6, .95))}" '
                     f'transform="rotate({rng.randint(0, 179)} {num(x)} {num(y)})" fill="url(#pb{rng.randint(0, 2)})" '
                     f'opacity="{rng.uniform(.35, .6):.2f}"/>')
    light = []
    for _ in range(8):
        x, y = rng.uniform(0, W), rng.uniform(0, H)
        rx = rng.uniform(70, 170)
        dx, dy = rng.uniform(-60, 60), rng.uniform(-25, 25)
        light.append(f'<g>{ease(rng.uniform(16, 30), -rng.uniform(0, 30), "transform", f"0 0;{num(dx)} {num(dy)};0 0", "translate")}'
                     f'<ellipse cx="{num(x)}" cy="{num(y)}" rx="{num(rx)}" ry="{num(rx * rng.uniform(.35, .6))}" '
                     f'transform="rotate({rng.randint(-30, 30)} {num(x)} {num(y)})" fill="url(#cau)"/></g>')

    pad_shadows = "".join(f'<ellipse cx="{num(x + 16)}" cy="{num(y + 20)}" rx="{num(r * 1.04)}" ry="{num(r)}" '
                          'fill="url(#padShadow)"/>' for x, y, r in pads)

    petals_bg, petals_fg = [], []
    shape = ("M0 -3.2C1 -5.2 4.6 -4.6 4.6 -.6C4.6 3 1.8 5.4 0 6C-1.8 5.4 -4.6 3 -4.6 -.6"
             "C-4.6 -4.6 -1 -5.2 0 -3.2Z")
    for _ in range(rng.randint(3, 5)):
        path = petal_route(rng)
        dur = rng.uniform(60, 95)
        beg = -rng.uniform(0, dur)
        spin_d = rng.uniform(9, 18)
        spin = (f'<animateTransform attributeName="transform" type="rotate" values="0;360" '
                f'dur="{spin_d:.1f}s" repeatCount="indefinite"/>')
        sc = rng.uniform(0.8, 1.25)
        motion = f'<animateMotion path="{path}" dur="{dur:.1f}s" begin="{beg:.1f}s" repeatCount="indefinite"/>'
        petals_bg.append(f'<g transform="translate(6 8)" opacity=".22"><g>{motion}<g transform="scale({sc:.2f})"><g>{spin}'
                         f'<path d="{shape}" fill="#000"/></g></g></g></g>')
        petals_fg.append(f'<g>{motion}<g transform="scale({sc:.2f})"><g>{spin}'
                         f'<path d="{shape}" fill="#f8c8d4" stroke="#f1a3b8" stroke-width=".6"/>'
                         '<path d="M0 -2.4L0 4" stroke="#f3aabd" stroke-width=".5"/></g></g></g>')

    glints = []
    for _ in range(14):
        x, y = rng.uniform(20, W - 20), rng.uniform(15, H - 15)
        a = rng.uniform(0.05, 0.8)
        d = rng.uniform(4, 9)
        glints.append(f'<ellipse cx="{num(x)}" cy="{num(y)}" rx="{rng.uniform(1.5, 4):.1f}" '
                      f'ry="{rng.uniform(.6, 1.2):.1f}" fill="#fff" opacity="0">'
                      f'<animate attributeName="opacity" values="0;0;.7;0;0" '
                      f'keyTimes="0;{a:.3f};{a + .06:.3f};{a + .16:.3f};1" dur="{d:.1f}s" '
                      f'begin="{-rng.uniform(0, d):.1f}s" repeatCount="indefinite"/></ellipse>')

    shadows = "".join(f'<use href="#{k.uid}" transform="translate({k.depth[0][0]} {k.depth[0][1]})" '
                      f'filter="url(#sh{k.uid})"/>' for k in reversed(kois))
    fish = "".join(f'<use href="#{k.uid}" opacity="{k.depth[3]}"/>' for k in reversed(kois))
    pads_svg = "".join(lily_pad(rng, i, x, y, r, i in lotus) for i, (x, y, r) in enumerate(pads))

    names = [k.variety for k in kois]
    stamp = f"{MONTHS[day.month - 1][:3].lower()} {day.day:02d} · {day.year}"
    title = "Animated koi pond, made 100% with code"
    desc = ("Top-down view of a pond: " + ", ".join(names) +
            " swim between lily pads, lotus flowers and floating petals. Generated by koi/generate_pond.py.")
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
           f'role="img" aria-labelledby="ttl dsc"><title id="ttl">{title}</title><desc id="dsc">{desc}</desc>'
           f'<!-- 🎏 generated by koi/generate_pond.py · seed {seed} · do not edit by hand -->'
           f'<defs>{"".join(defs)}</defs>'
           f'<g clip-path="url(#pond)">'
           f'<rect width="{W}" height="{H}" fill="url(#water)"/><rect width="{W}" height="{H}" fill="url(#glow)"/>'
           f'<g>{"".join(floor)}</g><g>{"".join(light)}</g>'
           f'<g>{pad_shadows}{"".join(petals_bg)}</g>'
           f'<g>{shadows}</g><g>{fish}</g>'
           f'<g>{"".join(ripples)}</g>'
           f'<g>{pads_svg}</g><g>{"".join(petals_fg)}</g><g>{"".join(glints)}</g>'
           f'<rect width="{W}" height="{H}" fill="url(#vignette)"/></g>'
           f'<rect x=".75" y=".75" width="{W - 1.5}" height="{H - 1.5}" rx="21.5" fill="none" '
           'stroke="#bff3e6" stroke-opacity=".12" stroke-width="1.5"/>'
           f'<text x="{W - 18}" y="{H - 15}" text-anchor="end" font-family="ui-monospace, SFMono-Regular, '
           'Menlo, Consolas, monospace" font-size="11" letter-spacing="1" fill="#cfeee8" fill-opacity=".38">'
           f'koi pond · {stamp}</text></svg>')
    return svg, kois


def update_readme(path: Path, kois, day: dt.date, seed: int):
    if not path.exists():
        return False
    text = path.read_text(encoding="utf-8")
    date = f"{MONTHS[day.month - 1]} {day.day}, {day.year}"
    koi = [f"**{k.variety}** ({k.spec['desc']})" for k in kois]
    names = ", ".join(koi[:-1]) + " and " + koi[-1]
    block = (f"<!-- KOI:START -->\nSwimming today, {date}: {names}. "
             f"<sub>Seed `{seed}`.</sub>\n<!-- KOI:END -->")
    new, n = re.subn(r"<!-- KOI:START -->.*?<!-- KOI:END -->", lambda _: block, text, flags=re.S)
    if n:
        path.write_text(new, encoding="utf-8")
    return bool(n)


def main():
    ap = argparse.ArgumentParser(description="Generate the animated koi pond (SVG).")
    ap.add_argument("--seed", type=int, help="random seed (default: the date, YYYYMMDD)")
    ap.add_argument("--date", help="date YYYY-MM-DD (default: today in UTC)")
    ap.add_argument("--out", default=str(ROOT / "assets" / "koi-pond.svg"))
    ap.add_argument("--readme", default=str(ROOT / "README.md"))
    ap.add_argument("--no-readme", action="store_true", help="leave README.md untouched")
    args = ap.parse_args()

    day = dt.date.fromisoformat(args.date) if args.date else dt.datetime.now(dt.timezone.utc).date()
    seed = args.seed if args.seed is not None else int(day.strftime("%Y%m%d"))
    svg, kois = build_pond(seed, day)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8")
    if not args.no_readme:
        update_readme(Path(args.readme), kois, day, seed)
    print(f"🎏 {out}  ·  seed {seed}  ·  {len(svg.encode()) / 1024:.0f} KB  ·  "
          + ", ".join(k.variety for k in kois))


if __name__ == "__main__":
    main()
