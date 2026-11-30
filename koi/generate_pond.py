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
<animate attributeName="d">.

How they avoid each other
-------------------------
Each swimmer has a loop to follow, but the actual motion is simulated (see
"choreography"): it keeps to a timetable, dodges and gives way to anyone on a
collision course, swerves around rocks, and any contact left is smoothed out of
the whole trail. The result is baked into <animateMotion keyPoints/keyTimes>.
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
FRAMES = 24           # frames per tail beat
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
    frames = FRAMES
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
        for i in range(self.frames):
            ph = TAU * i / self.frames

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
        g = [self.motion_xml,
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


# ─────────────────────────────── arctic visitors ───────────────────────────────
# Orcas, penguins and polar bears resting on rocks. They use their own random
# generator, so the koi, lily pads and petals of the day stay exactly the same.

_FLUKE_HALF = [(0.92, 0.12), (0.97, 0.6), (1.02, 1.05), (1.08, 1.45), (1.15, 1.62), (1.13, 1.25), (1.11, 0.75),
               (1.135, 0.3)]
ORCA_FLUKE = _FLUKE_HALF + [(1.11, 0.0)] + [(s, -v) for s, v in reversed(_FLUKE_HALF)]   # (s, v/W)
ORCA_PEC = [(-0.03, 0.0), (-0.01, 0.06), (0.03, 0.115), (0.08, 0.145), (0.125, 0.13), (0.115, 0.075), (0.06, 0.02)]
ORCA_DORSAL = [(0.37, 0.0), (0.42, 0.1), (0.5, 0.11), (0.57, 0.04), (0.6, 0.0), (0.57, -0.04), (0.5, -0.11),
               (0.42, -0.1)]
PENG_FLIPPER = [(-0.03, 0.0), (0.0, 0.1), (0.05, 0.24), (0.1, 0.36), (0.13, 0.37), (0.12, 0.25), (0.08, 0.1),
                (0.04, 0.01)]


class Swimmer(Koi):
    """Shares the koi's spine machinery (spine, map, fins, patches) with a different anatomy."""

    def setup(self, rng, uid, variety, L, W, speed, period, depth, lam=1.3):
        self.uid, self.variety, self.L, self.W, self.depth, self.lam = uid, variety, L, W, depth, lam
        self.speed, self.period = speed, period
        self.fin_phase = rng.uniform(0, TAU)
        self.beat_begin = -rng.uniform(0, period)
        self.route, self.dur, self.begin = None, 0.0, 0.0

    def outline(self, ph, n=17):
        S = [0.5 * (1 - math.cos(math.pi * i / n)) for i in range(n + 1)]
        return closed_curve([self.map(s, self.width(s), ph) for s in S] +
                            [self.map(s, -self.width(s), ph) for s in reversed(S[1:])])

    def motion(self):
        return self.motion_xml


class Orca(Swimmer):
    frames = 20
    """Orcas swim by beating their flukes up and down, so from above the body barely
    sways sideways: the flukes look shorter and longer as they rise and fall."""

    def __init__(self, rng, uid, L, speed):
        self.setup(rng, uid, "Orca", L, 0.15 * L, speed, 0.85 * L / speed, ((16, 21), 6, .45, 1.0), lam=1.4)
        white = [blob(rng, 0.2, sd * 0.8, 0.075, 0.32, wob=.05, npts=14) for sd in (1, -1)]      # eye patches
        white += [blob(rng, 0.68, sd * 1.0, 0.11, 0.4, wob=.05, npts=14) for sd in (1, -1)]      # flank patches
        self.patches = [("#f4f6f7", 1, white),
                        ("#9aa2a8", .3, [blob(rng, 0.6, 0.0, 0.045, 0.35, wob=.08, npts=16)])]     # saddle

    def width(self, s):
        Wd = self.W
        if s <= 0:
            return 0.0
        if s < 0.35:
            return Wd * (1 - ((0.35 - s) / 0.35) ** 2) ** 0.55
        if s <= 1.0:
            return Wd * (1 - 0.86 * ((s - 0.35) / 0.65) ** 1.25)
        return Wd * 0.14

    def amp(self, s):
        return self.L * (0.003 + 0.012 * (max(0.0, s - 0.2) / 0.8) ** 2)

    def svg_defs(self) -> str:
        u, T, b, Wd = self.uid, self.period, self.beat_begin, self.W
        layers = [[self.blob_sv(bl) for bl in blobs] for _, _, blobs in self.patches]
        F = {k: [] for k in ("body", "fluke", "pec", "dorsal", "blow", "hl1", "hl2")}
        L_ = [[] for _ in layers]
        for i in range(self.frames):
            ph = TAU * i / self.frames

            def m(s, v):
                return self.map(s, v, ph)

            F["body"].append(self.outline(ph))
            fac = 0.78 + 0.22 * math.cos(ph)       # fluke foreshortening as it beats up and down
            F["fluke"].append(closed_curve([m(0.93 + (s - 0.93) * fac, v * Wd) for s, v in ORCA_FLUKE]))
            flap = 0.55 + 0.1 * math.sin(ph + self.fin_phase)
            F["pec"].append("".join(closed_curve(self.fin(0.3, sd, 1.3, flap, ph, ORCA_PEC)) for sd in (1, -1)))
            F["dorsal"].append(closed_curve([m(s, v * Wd) for s, v in ORCA_DORSAL]))
            F["blow"].append(open_curve([m(0.115, 0.13 * Wd), m(0.1, 0), m(0.115, -0.13 * Wd)]))
            F["hl1"].append(open_curve([m(0.06 + 0.74 * k / 7, 0) for k in range(8)]))
            F["hl2"].append(open_curve([m(0.08 + 0.3 * k / 5, 0) for k in range(6)]))
            for li, layer in enumerate(layers):
                L_[li].append("".join(closed_curve([m(s, v) for s, v in bl]) for bl in layer))
        g = [self.motion(),
             morph(F["fluke"], 'fill="#121418"', T, b),
             morph(F["pec"], 'fill="#17191e"', T, b),
             f'<use href="#{u}b" fill="#121418"/>']
        for (color, op, _), frames in zip(self.patches, L_):
            g.append(morph(frames, f'fill="{color}" fill-opacity="{op}"', T, b))
        g += [f'<use href="#{u}b" fill="none" stroke="#a9c3cb" stroke-opacity=".2" stroke-width="1.2"/>',
              morph(F["hl1"], f'fill="none" stroke="#fff" stroke-opacity=".06" stroke-width="{num(Wd * .9)}" '
                              'stroke-linecap="round"', T, b),
              morph(F["hl2"], f'fill="none" stroke="#fff" stroke-opacity=".12" stroke-width="{num(Wd * .35)}" '
                              'stroke-linecap="round"', T, b),
              morph(F["dorsal"], 'fill="#07080a" stroke="#6f7a82" stroke-opacity=".45" stroke-width=".7"', T, b),
              morph(F["blow"], 'fill="none" stroke="#3c434a" stroke-width="1.3" stroke-linecap="round"', T, b)]
        return (f'<path id="{u}b" d="{F["body"][0]}">{anim("d", F["body"], T, b)}</path>'
                f'<g id="{u}">{"".join(g)}</g>')


class Penguin(Swimmer):
    frames = 12
    """A swimming penguin: a little torpedo that 'flies' underwater with its flippers."""

    def __init__(self, rng, uid, L, speed):
        self.setup(rng, uid, "Penguin", L, 0.22 * L, speed, 0.42, ((5, 6), 1.8, .35, 1.0))
        self.patches = [
            ("#f3f4f2", [blob(rng, 0.64, sd * 1.1, 0.28, 0.3, wob=.04, npts=16) for sd in (1, -1)]),   # white sides
            ("#f6a531", [blob(rng, 0.13, sd * 0.85, 0.045, 0.3, wob=.04, npts=10) for sd in (1, -1)]),  # ear patches
        ]

    def width(self, s):
        Wd = self.W
        if s <= 0:
            return 0.0
        if s < 0.2:
            return Wd * 0.62 * math.sqrt(max(0.0, 1 - ((0.2 - s) / 0.2) ** 2))
        if s < 0.45:
            return Wd * (0.62 + 0.38 * math.sin(math.pi / 2 * (s - 0.2) / 0.25))
        if s <= 1.0:
            return Wd * (1 - 0.75 * ((s - 0.45) / 0.55) ** 1.5)
        return Wd * 0.25

    def amp(self, s):
        return self.L * (0.006 + 0.025 * (max(0.0, s - 0.2) / 0.8) ** 2)

    def svg_defs(self) -> str:
        u, T, b, Wd = self.uid, self.period, self.beat_begin, self.W
        layers = [[self.blob_sv(bl) for bl in blobs] for _, blobs in self.patches]
        F = {k: [] for k in ("body", "flip", "feet", "beak", "hl")}
        L_ = [[] for _ in layers]
        for i in range(self.frames):
            ph = TAU * i / self.frames

            def m(s, v):
                return self.map(s, v, ph)

            F["body"].append(self.outline(ph, 11))
            flap, reach = 0.5 + 0.55 * math.sin(ph), 0.8 + 0.2 * math.cos(ph)
            F["flip"].append("".join(closed_curve(self.fin(0.32, sd, reach, flap, ph, PENG_FLIPPER))
                                     for sd in (1, -1)))
            F["feet"].append("".join(closed_curve([m(0.95, sd * .15 * Wd), m(1.12, sd * .5 * Wd),
                                                   m(1.15, sd * .18 * Wd)]) for sd in (1, -1)))
            F["beak"].append(closed_curve([m(0.03, .22 * Wd), m(-0.17, .03 * Wd), m(-0.17, -.03 * Wd),
                                           m(0.03, -.22 * Wd)]))
            F["hl"].append(open_curve([m(0.08 + 0.6 * k / 4, 0) for k in range(5)]))
            for li, layer in enumerate(layers):
                L_[li].append("".join(closed_curve([m(s, v) for s, v in bl]) for bl in layer))
        g = [self.motion(),
             morph(F["feet"], 'fill="#f19a6b"', T, b),
             morph(F["flip"], 'fill="#1c2026"', T, b),
             f'<use href="#{u}b" fill="#22262d"/>']
        for (color, _), frames in zip(self.patches, L_):
            g.append(morph(frames, f'fill="{color}"', T, b))
        g += [morph(F["beak"], 'fill="#e9792e"', T, b),
              morph(F["hl"], f'fill="none" stroke="#fff" stroke-opacity=".18" stroke-width="{num(Wd * .5)}" '
                             'stroke-linecap="round"', T, b)]
        return (f'<path id="{u}b" d="{F["body"][0]}">{anim("d", F["body"], T, b)}</path>'
                f'<g id="{u}">{"".join(g)}</g>')


def offset_pts(pts, d):
    """The same loop shifted sideways by d px (a parallel lane)."""
    n, out = len(pts), []
    for i in range(n):
        (ax, ay), (bx, by) = pts[i - 1], pts[(i + 1) % n]
        tx, ty = bx - ax, by - ay
        k = math.hypot(tx, ty) or 1.0
        out.append((pts[i][0] - ty / k * d, pts[i][1] + tx / k * d))
    return out


def clearance(route, x, y, step=4):
    return min(math.hypot(px - x, py - y) for px, py in route.poly[::step])


def clear_of_rocks(route, rocks, margin):
    return all(clearance(route, x, y) > r + margin for x, y, r, _ in rocks)


def rock_outline(rng, r):
    ph = [rng.uniform(0, TAU) for _ in range(2)]
    pts = []
    for j in range(13):
        a = TAU * j / 13 + rng.uniform(-0.12, 0.12)
        rr = r * (1 + 0.08 * math.sin(2 * a + ph[0]) + 0.06 * math.sin(3 * a + ph[1]) + rng.uniform(-0.06, 0.06))
        pts.append((rr * math.cos(a), rr * math.sin(a)))
    return pts


def scaled(pts, f, dx=0.0, dy=0.0):
    return [(x * f + dx, y * f + dy) for x, y in pts]


def rock_floor(x, y, pts) -> str:
    """What the rock looks like below the waterline: a dark base and its shadow."""
    return (f'<g transform="translate({num(x)} {num(y)})">'
            f'<path d="{closed_curve(scaled(pts, 1.22))}" fill="#06191c" opacity=".5" filter="url(#rockBlur)"/>'
            f'<path d="{closed_curve(scaled(pts, 1.04, 16, 21))}" fill="#000" opacity=".3" filter="url(#rockBlur)"/>'
            '</g>')


def boulder(d, cid) -> str:
    """One boulder: gradient fill, shaded rim (clipped inside) and a dark outline."""
    return (f'<clipPath id="{cid}"><path d="{d}"/></clipPath>'
            f'<path d="{d}" fill="url(#rockG)"/>'
            f'<path d="{d}" fill="none" stroke="#141b1e" stroke-opacity=".35" stroke-width="12" '
            f'clip-path="url(#{cid})"/>'
            f'<path d="{d}" fill="none" stroke="#273034" stroke-opacity=".7" stroke-width="1.2"/>')


def rock_top(rng, x, y, r, pts, uid) -> str:
    d = closed_curve(pts)
    side = []      # smaller boulders peeking out around the main one
    for j in range(rng.randint(2, 4)):
        a, br = rng.uniform(0, TAU), rng.uniform(0.22, 0.34) * r
        bx, by = (0.86 * r) * math.cos(a), (0.86 * r) * math.sin(a)
        side.append(boulder(closed_curve(scaled(rock_outline(rng, br), 1, bx, by)), f"{uid}s{j}"))
    facets = []
    for _ in range(rng.randint(2, 3)):
        a, rr = rng.uniform(0, TAU), rng.uniform(0.25, 0.45) * r
        c0 = (rng.uniform(-0.3, 0.3) * r, rng.uniform(-0.3, 0.3) * r)
        fp = [(c0[0] + rr * math.cos(a + k * TAU / 5 + rng.uniform(-.3, .3)) * rng.uniform(.6, 1),
               c0[1] + rr * math.sin(a + k * TAU / 5 + rng.uniform(-.3, .3)) * rng.uniform(.6, 1)) for k in range(5)]
        facets.append("M" + "L".join(P(q) for q in fp) + "Z")
    cracks = []
    for _ in range(rng.randint(2, 3)):
        a, ln = rng.uniform(0, TAU), rng.uniform(0.3, 0.55) * r
        p0 = (rng.uniform(-0.35, 0.35) * r, rng.uniform(-0.35, 0.35) * r)
        p2 = (p0[0] + ln * math.cos(a), p0[1] + ln * math.sin(a))
        p1 = mid(p0, p2)
        p1 = (p1[0] + rng.uniform(-6, 6), p1[1] + rng.uniform(-6, 6))
        cracks.append(f"M{P(p0)}Q{P(p1)} {P(p2)}")
    snow = []
    for _ in range(rng.randint(1, 2)):
        sr = rng.uniform(0.18, 0.3) * r
        a, dist = rng.uniform(math.pi, 1.75 * math.pi), rng.uniform(0.15, 0.75 * r - sr)
        cx, cy = dist * math.cos(a), dist * math.sin(a)
        sp = [(cx + sr * (1 + rng.uniform(-.2, .2)) * math.cos(TAU * j / 9),
               cy + sr * 0.75 * (1 + rng.uniform(-.2, .2)) * math.sin(TAU * j / 9)) for j in range(9)]
        snow.append(closed_curve(sp))
    lap = rng.uniform(3, 4.5)
    lap_b = -rng.uniform(0, lap)
    hl = closed_curve(scaled(pts, 0.8, -0.06 * r, -0.08 * r))
    return (f'<g transform="translate({num(x)} {num(y)})">'
            f'<g><animateTransform attributeName="transform" type="scale" values="1;1.16" dur="{lap:.1f}s" '
            f'begin="{lap_b:.1f}s" repeatCount="indefinite"/>'
            f'<path d="{d}" fill="none" stroke="#dff7f2" stroke-width="1.5" stroke-opacity="0">'
            f'<animate attributeName="stroke-opacity" values=".45;0" dur="{lap:.1f}s" '
            f'begin="{lap_b:.1f}s" repeatCount="indefinite"/></path></g>'
            f'<path d="{d}" fill="none" stroke="#e6faf5" stroke-opacity=".28" stroke-width="6"/>'
            f'{"".join(side)}{boulder(d, uid + "m")}'
            f'<path d="{hl}" fill="#fff" opacity=".06"/>'
            f'<path d="{"".join(facets)}" fill="#fff" opacity=".07" stroke="#1f282b" stroke-opacity=".25" '
            'stroke-width=".8" stroke-linejoin="round"/>'
            f'<path d="{"".join(cracks)}" fill="none" stroke="#2c3639" stroke-opacity=".6" stroke-width="1.3" '
            'stroke-linecap="round"/>'
            f'<path d="{"".join(snow)}" fill="#f2f7f9" stroke="#c9dbe2" stroke-width=".8"/>'
            '</g>')


def polar_bear(rng, cub=False) -> str:
    """A polar bear lying belly-down ('sploot'), seen from above, head toward +x."""
    fur = "#ede7da"
    body = [(-31, 0), (-29, 9), (-20, 15), (-5, 16.5), (8, 15), (16, 10), (20, 5), (21, 0), (20, -5), (16, -10),
            (8, -15), (-5, -16.5), (-20, -15), (-29, -9)]
    head = [(15, -7), (21, -9.5), (29, -8.5), (35, -5.5), (40, -2.2), (41.5, 0), (40, 2.2), (35, 5.5), (29, 8.5),
            (21, 9.5), (15, 7)]
    legs = "".join(f'<path d="M-20 {9 * s}L-36 {13 * s}M10 {11 * s}L24 {15 * s}"/>' for s in (1, -1))
    pads = "".join(f'<ellipse cx="-38.3" cy="{13.6 * s}" rx="2.5" ry="3.1"/>'
                   + "".join(f'<circle cx="-41.2" cy="{num(13.6 * s + o)}" r=".9"/>' for o in (-2.4, 0, 2.4))
                   for s in (1, -1))
    breath = rng.uniform(3.6, 4.8)
    look = rng.uniform(6, 9) if cub else rng.uniform(8, 12)
    swing = "-20 17 0;22 17 0;-20 17 0" if cub else "-8 17 0;10 17 0;-8 17 0"
    return (f'<g fill="none" stroke="{fur}" stroke-width="8.5" stroke-linecap="round">{legs}</g>'
            f'<g fill="#4b4641">{pads}</g>'
            f'<g>{ease(breath, -rng.uniform(0, breath), "transform", "1 1;1.012 1.035;1 1", "scale")}'
            f'<path d="{closed_curve(body)}" fill="url(#fur)"/>'
            f'<circle cx="-31.5" cy="0" r="2.6" fill="{fur}"/>'
            '<path d="M-22 0L10 0" stroke="#fff" stroke-opacity=".35" stroke-width="9" stroke-linecap="round"/></g>'
            f'<g>{ease(look, -rng.uniform(0, look), "transform", swing)}'
            f'<path d="{closed_curve(head)}" fill="url(#fur)"/>'
            f'<circle cx="21.5" cy="8.2" r="3.2" fill="{fur}"/><circle cx="21.5" cy="-8.2" r="3.2" fill="{fur}"/>'
            '<circle cx="21.8" cy="8.2" r="1.6" fill="#cfc6b5"/><circle cx="21.8" cy="-8.2" r="1.6" fill="#cfc6b5"/>'
            '<ellipse cx="37" cy="0" rx="4.2" ry="3.4" fill="#e3dccd"/>'
            '<circle cx="32" cy="3.6" r="1" fill="#1b1a19"/><circle cx="32" cy="-3.6" r="1" fill="#1b1a19"/>'
            '<ellipse cx="40.4" cy="0" rx="1.8" ry="2.5" fill="#1b1a19"/>'
            '<circle cx="40" cy="-.9" r=".5" fill="#fff" opacity=".6"/></g>')


def standing_penguin(rng) -> str:
    """An emperor-ish penguin standing up, seen from above, beak toward +x."""
    look = rng.uniform(5, 9)
    a1, a2 = rng.uniform(20, 35), -rng.uniform(20, 35)
    head = (f'<animateTransform attributeName="transform" type="rotate" '
            f'values="0 2.6 0;0 2.6 0;{a1:.0f} 2.6 0;{a1:.0f} 2.6 0;{a2:.0f} 2.6 0;{a2:.0f} 2.6 0;0 2.6 0" '
            f'keyTimes="0;.25;.3;.55;.6;.85;1" dur="{look:.1f}s" begin="{-rng.uniform(0, look):.1f}s" '
            'repeatCount="indefinite"/>')
    flap = ""
    if rng.random() < 0.4:
        fd = rng.uniform(4, 7)
        flap = (f'<animateTransform attributeName="transform" type="rotate" values="0;0;-35;0;-35;0;0" '
                f'keyTimes="0;.7;.75;.8;.85;.9;1" dur="{fd:.1f}s" begin="{-rng.uniform(0, fd):.1f}s" '
                'repeatCount="indefinite"/>')
    flippers = "".join(f'<g transform="scale(1 {s})"><g transform="translate(0 5.6)"><g>{flap}'
                       '<ellipse cx="-2.6" cy="1.2" rx="4.4" ry="1.4" transform="rotate(-16)" fill="#1b1f25"/>'
                       '</g></g></g>' for s in (1, -1))
    return (f'{flippers}'
            '<ellipse cx="5.4" cy="2.3" rx="1.6" ry="1" fill="#f0a07a"/>'
            '<ellipse cx="5.4" cy="-2.3" rx="1.6" ry="1" fill="#f0a07a"/>'
            '<ellipse cx="1.2" cy="0" rx="6.6" ry="5.3" fill="#f5f4ee"/>'
            '<ellipse cx="-.9" cy="0" rx="6.6" ry="5.4" fill="#1f232a"/>'
            f'<g>{head}<circle cx="2.6" cy="0" r="3.7" fill="#191c22"/>'
            '<ellipse cx="2.2" cy="3" rx="1.6" ry="1" fill="#f6a531"/>'
            '<ellipse cx="2.2" cy="-3" rx="1.6" ry="1" fill="#f6a531"/>'
            '<path d="M5.6 -1.1L10 0L5.6 1.1Z" fill="#2b2b2e"/><path d="M5.8 .2L9 .1L5.8 .9Z" fill="#f07c2a"/>'
            '<circle cx="1.5" cy="-1.3" r="1.2" fill="#fff" opacity=".15"/></g>')


def spout(x, y, dur, f, begin) -> str:
    """An orca breathing out: a puff of mist over the blowhole."""
    e, out = 0.04 / dur, []
    for k in range(3):
        st = f + k * 0.12 / dur
        en = st + (1.6 + 0.3 * k) / dur
        kt = f"0;{st - e:.4f};{st:.4f};{en:.4f};1"
        common = f'dur="{dur:.1f}s" begin="{begin:.1f}s" repeatCount="indefinite" keyTimes="{kt}"'
        dx, dy = 2.5 * (k - 1), -1.5 * k
        out.append(f'<circle cx="{num(x + dx)}" cy="{num(y + dy)}" r="0" fill="url(#mist)" opacity="0">'
                   f'<animate attributeName="r" {common} values="0;0;3;{14 + 6 * k};{14 + 6 * k}"/>'
                   f'<animate attributeName="opacity" {common} values="0;0;.9;0;0"/></circle>')
    return "".join(out)


def place_rocks(rng, swimmers, pads, plans=(("bears", (64, 76)), ("penguins", (42, 54)), ("bear", (50, 60))),
                rocks=None):
    """Up to three rocks where they don't block anyone's route or a lily pad."""
    paths = [(k.route.poly[::5], 0.2 * k.L + 6) for k in swimmers]
    rocks = list(rocks or [])

    def free(x, y, r):
        if any(math.hypot(x - rx, y - ry) < r + rr + 95 for rx, ry, rr, _ in rocks):   # room to swim between
            return False
        if any(math.hypot(x - px, y - py) < r + pr + 8 for px, py, pr in pads):
            return False
        for pts, extra in paths:
            lim = r + extra
            if any(abs(px - x) < lim and abs(py - y) < lim and math.hypot(px - x, py - y) < lim for px, py in pts):
                return False
        return True

    for kind, (r0, r1) in plans:
        placed = False
        for shrink in (1.0, 0.85, 0.72):
            for _ in range(300):
                r = rng.uniform(r0, r1) * shrink
                band = rng.random()
                if band < 0.3:      # along the top
                    x, y = rng.uniform(r, W - r), rng.uniform(0.7 * r, r)
                elif band < 0.6:    # along the bottom
                    x, y = rng.uniform(r, W - r), rng.uniform(H - r, H - 0.7 * r)
                elif band < 0.8:    # along the sides
                    x = rng.choice((rng.uniform(0.8 * r, 1.1 * r), rng.uniform(W - 1.1 * r, W - 0.8 * r)))
                    y = rng.uniform(0.7 * r, H - 0.7 * r)
                else:               # anywhere
                    x, y = rng.uniform(r, W - r), rng.uniform(r, H - r)
                c = 1.4 * r + 30
                corner = (x < c or x > W - c) and (y < c or y > H - c)
                if not corner and free(x, y, r):
                    rocks.append((x, y, r, "bear" if kind == "bears" and r < 60 else kind))
                    placed = True
                    break
            if placed:
                break
    return rocks


def arctic(seed, kois, pads):
    """Orcas, swimming penguins, and rocks with polar bears and penguins on them."""
    rng = random.Random(seed * 1_000_003 + 17)
    swimmers = []

    # ── a mother orca and her calf, side by side ──
    Lm = rng.uniform(108, 120)
    mom = Orca(rng, "o0", Lm, Lm * rng.uniform(0.55, 0.65))
    calf = Orca(rng, "o1", Lm * 0.66, mom.speed * 0.95)
    options = []          # a few possible orca routes; keep the one that leaves the most room for rocks
    for _ in range(400):
        if len(options) == 6:
            break
        pts = oval_pts(rng, rng.uniform(380, 620), rng.uniform(162, 178), rng.uniform(270, 330),
                       rng.uniform(1.2, 2.5), rng.uniform(-0.4, -0.1), rng.uniform(-0.08, 0.08), rng.uniform(0, 0.2))
        if rng.random() < 0.5:
            pts.reverse()
        route = Route(pts)
        if route.min_radius() < 0.95 * Lm or route.visible() < 0.55:
            continue
        lane = route
        side = rng.choice((-1, 1))
        for d in (side * 42, -side * 42):          # the calf swims beside its mother, inside or outside
            alt = Route(offset_pts(pts, d))
            if alt.min_radius() >= 0.95 * calf.L and alt.visible() >= 0.45:
                lane = alt
                break
        options.append((route, lane))

    best = None
    for idx, (route, lane) in enumerate(options or [(None, None)]):
        mom.route, calf.route = route, lane
        crowd = kois + ([mom, calf] if route else [])
        rrng = random.Random(seed * 7919 + idx)
        rocks = place_rocks(rrng, crowd, pads)
        kinds = [kind for *_, kind in rocks]
        score = (min(2, sum(k.startswith("bear") for k in kinds)), "penguins" in kinds)
        if best is None or score > best[0]:
            best = (score, route, lane, rocks, rrng, crowd)
        if score == (2, True):
            break
    _, mom.route, calf.route, rocks, rrng, crowd = best
    # crowded day? a lily pad may make room so the bears and penguins always get a rock
    have = [kind for *_, kind in rocks]
    bear_rocks = sum(k.startswith("bear") for k in have)
    missing = ([("bears", (64, 76))] if bear_rocks == 0 else []) + \
              ([("penguins", (42, 54))] if "penguins" not in have else []) + \
              ([("bear", (50, 60))] if bear_rocks < 2 else [])
    if missing:
        # (everyone steers around rocks now, so a crowded day may put one in somebody's way)
        rocks = place_rocks(rrng, kois, [], missing, rocks)
        if sum(k.startswith("bear") for *_, k in rocks) < 2 or not any(k == "penguins" for *_, k in rocks):
            have = [kind for *_, kind in rocks]
            missing = ([("penguins", (42, 54))] if "penguins" not in have else []) + \
                      ([("bear", (50, 60))] if sum(k.startswith("bear") for k in have) < 2 else [])
            rocks = place_rocks(rrng, [], [], missing, rocks)
    outlines = [rock_outline(rng, r) for _, _, r, _ in rocks]

    if mom.route:
        mom.dur = round(mom.route.length / mom.speed, 1)
        lag = (0.012 if calf.route is not mom.route else 1.5 * Lm / mom.route.length) * mom.dur
        mom.begin = -round(rng.uniform(lag + 1, mom.dur), 1)
        calf.dur, calf.begin = mom.dur, mom.begin + lag
        calf.speed = calf.route.length / calf.dur
        calf.period = 0.8 * calf.L / calf.speed
        calf.beat_begin = -rng.uniform(0, calf.period)
        for o in (mom, calf):
            o.kind, o.group, o.phase = "orca", "pod", (-o.begin / o.dur) % 1
        swimmers += [mom, calf]

    # ── a little line of penguins swimming near their rock ──
    home = next(((x, y, r) for x, y, r, kind in rocks if kind == "penguins"), (W / 2, H / 2, 0))
    Lp = rng.uniform(28, 32)
    peng_route = None
    for attempt in range(600):
        hx, hy, hr = home if attempt < 300 else (rng.uniform(150, W - 150), rng.uniform(100, H - 100), 0)
        a = math.atan2(H / 2 - hy, W / 2 - hx) + rng.uniform(-0.7, 0.7)
        dist = hr + rng.uniform(45, 110) if hr else 0
        pts = oval_pts(rng, hx + dist * math.cos(a), hy + dist * math.sin(a), rng.uniform(70, 130),
                       rng.uniform(1.0, 2.0), rng.uniform(-0.2, 0.2), rng.uniform(-0.8, 0.8), rng.uniform(0, 0.3))
        if rng.random() < 0.5:
            pts.reverse()
        route = Route(pts)
        if route.visible(8) >= 0.95 and clear_of_rocks(route, rocks, 8) and route.min_radius() >= 1.05 * Lp:
            peng_route = route
            break
    if peng_route:
        speed = Lp * rng.uniform(2.0, 2.4)
        dur = round(peng_route.length / speed, 1)
        lead = -round(rng.uniform(4, 4 + dur), 1)
        for j in range(rng.randint(3, 4)):
            p = Penguin(rng, f"p{j}", Lp * rng.uniform(0.92, 1.05), speed)
            p.route, p.dur = peng_route, dur
            p.begin = lead + j * 1.5 * Lp / speed
            p.kind, p.group, p.phase = "penguin", "line", (-p.begin / p.dur) % 1
            swimmers.append(p)

    # ── rocks, and who sits on them ──
    floor, tops = [], []
    for (x, y, r, kind), pts in zip(rocks, outlines):
        floor.append(rock_floor(x, y, pts))
        top = [rock_top(rng, x, y, r, pts, f"r{len(tops)}")]
        heading = rng.uniform(0, 360)
        hx, hy = math.cos(math.radians(heading)), math.sin(math.radians(heading))
        if kind in ("bears", "bear"):
            sc = min(0.85, 0.72 * r / 42)
            bears = [(x - hy * 8 * sc * (kind == "bears"), y + hx * 8 * sc * (kind == "bears"), heading, sc, False)]
            if kind == "bears":
                ch = heading + rng.uniform(-30, 30)
                bears.append((x + hy * 20 * sc + hx * 6 * sc, y - hx * 20 * sc + hy * 6 * sc, ch, sc * 0.52, True))
            for bx, by, hd, s, cub in bears:
                top.append(f'<ellipse cx="{num(bx + 4)}" cy="{num(by + 5)}" rx="{num(38 * s)}" ry="{num(17 * s)}" '
                           f'transform="rotate({num(hd)} {num(bx + 4)} {num(by + 5)})" fill="#000" opacity=".2"/>'
                           f'<g transform="translate({num(bx)} {num(by)}) rotate({num(hd)}) scale({s:.2f})">'
                           f'{polar_bear(rng, cub)}</g>')
        else:
            spots, want = [], rng.randint(3, 4)
            for _ in range(200):
                if len(spots) == want:
                    break
                a, dd = rng.uniform(0, TAU), rng.uniform(0, 0.55 * r)
                px, py = x + dd * math.cos(a), y + dd * math.sin(a)
                if all(math.hypot(px - qx, py - qy) > 21 for qx, qy in spots):
                    spots.append((px, py))
            for px, py in sorted(spots, key=lambda q: q[1]):
                hd = math.degrees(math.atan2(H / 2 - py, W / 2 - px)) + rng.uniform(-70, 70)
                top.append(f'<ellipse cx="{num(px + 2)}" cy="{num(py + 3)}" rx="9" ry="7.5" fill="#000" opacity=".2"/>'
                           f'<g transform="translate({num(px)} {num(py)}) rotate({num(hd)}) scale(1.3)">'
                           f'{standing_penguin(rng)}</g>')
        tops.append("".join(top))
    return dict(rocks=rocks, swimmers=swimmers,
                hidden_pads={i for i, (px, py, pr) in enumerate(pads)
                             if any(math.hypot(px - x, py - y) < pr + r + 8 for x, y, r, _ in rocks)},
                floor="".join(floor), tops="".join(tops))


ARCTIC_DEFS = (
    '<filter id="rockBlur" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="5"/></filter>'
    '<radialGradient id="rockG" cx=".36" cy=".3" r=".78"><stop offset="0" stop-color="#a3adb0"/>'
    '<stop offset=".5" stop-color="#727e82"/><stop offset="1" stop-color="#434d52"/></radialGradient>'
    '<radialGradient id="fur" cx=".42" cy=".38" r=".7"><stop offset="0" stop-color="#fdfbf5"/>'
    '<stop offset=".65" stop-color="#ede6d6"/><stop offset="1" stop-color="#d3c9b5"/></radialGradient>'
    '<radialGradient id="mist"><stop offset="0" stop-color="#fff" stop-opacity=".9"/>'
    '<stop offset=".6" stop-color="#eef9f7" stop-opacity=".45"/><stop offset="1" stop-color="#fff" stop-opacity="0"/>'
    '</radialGradient>'
)


# ─────────────────────────────── choreography ───────────────────────────────
# Nobody rides on rails, and nobody swims through anybody else.
#
# 1. Timetables. Each group (a koi, the orca pod, the line of penguins) has a
#    loop and a timetable for it: whole laps per PERIOD, with slow surges and
#    small bursts of speed. The timetables are tuned (simulated annealing) so
#    that groups tend to reach the places where their loops cross at different
#    moments.
# 2. Steering. Every swimmer is then simulated: it follows its loop by pure
#    pursuit, speeds up or slows down to keep to its timetable, never turns
#    tighter than its body allows, looks ahead to dodge and give way to anyone
#    on a collision course, and swerves around rocks.
# 3. Contacts. Whatever still touches is pushed apart (the bigger body moves
#    less), and nobody ever ends up on a rock: a small collision system.
# 4. Baking. The simulation runs for two PERIODs; the second is kept, faded into
#    the first so the pond loops seamlessly, and baked into
#    <animateMotion keyPoints="…" keyTimes="…">.

PERIOD = 180.0   # s · after this the whole pond repeats exactly
STEP = 1 / 16    # s · simulation step
BAKE = 8         # one keyframe every BAKE steps (0.5 s)
LOOK = 2.5       # s · how far ahead swimmers watch for collisions

BODY = {  # collision circles along the body: (offset along the heading / L, radius / W)
    "koi": [(0.17, 0.95), (-0.15, 0.95), (-0.5, 0.65), (-0.88, 0.95)],
    "orca": [(0.15, 1.0), (-0.15, 1.0), (-0.45, 0.7), (-0.78, 1.45)],
    "penguin": [(0.1, 0.8), (-0.2, 1.0), (-0.55, 0.6)],
}


class Timetable:
    """Where a group is on its loop at time t: whole laps per PERIOD, with surges and bursts."""

    def __init__(self, members, rng):
        lead = members[0]
        self.members = members
        self.laps = max(1, round(PERIOD * lead.speed / lead.route.length))
        self.D = PERIOD / self.laps
        self.phase = lead.phase
        for f in members:
            f.lag = (lead.phase - f.phase) % 1.0
            v = f.route.length / self.D
            f.period *= f.speed / v          # tail beats keep pace with the new speed
            f.speed = v
            f.circles = [(o * f.L, r * f.W + 3) for o, r in BODY[f.kind]]
            f.reach = max(abs(o) + r for o, r in f.circles)
        self.mods = [[rng.uniform(0.06, 0.16), rng.randint(2, 5), rng.uniform(0, TAU)],   # slow surges
                     [rng.uniform(0.02, 0.06), rng.randint(6, 11), rng.uniform(0, TAU)]]  # little bursts

    def at(self, t):
        u, k = self.phase + t / self.D, 1.0
        for a, n, ps in self.mods:
            w = TAU * n / PERIOD
            u -= a * (math.cos(w * t + ps) - math.cos(ps)) / (w * self.D)
            k += a * math.sin(w * t + ps)
        return u, k

    def bodies(self, t):
        U, _ = self.at(t)
        out = []
        for f in self.members:
            (x, y), (tx, ty) = f.route.at((U - f.lag) % 1.0)
            out.append((x, y, f.reach + 6, [(x + tx * o, y + ty * o, r + 6) for o, r in f.circles]))
        return out


def clash(A, B):
    """How much two sets of bodies overlap (0 when they keep their distance)."""
    cost = 0.0
    for x1, y1, r1, c1 in A:
        for x2, y2, r2, c2 in B:
            if math.hypot(x1 - x2, y1 - y2) > r1 + r2:
                continue
            for a in c1:
                for b in c2:
                    gap = math.hypot(a[0] - b[0], a[1] - b[1]) - a[2] - b[2]
                    if gap < 0:
                        cost += gap * gap
    return cost


def plan_timetables(groups, rng, rounds=400):
    """Simulated annealing over phases and surges so groups meet at crossings as little as possible."""
    times = [k * 1.0 for k in range(int(PERIOD))]
    pos = [[g.bodies(t) for t in times] for g in groups]
    n = len(groups)
    pair = {(i, j): sum(clash(pos[i][k], pos[j][k]) for k in range(len(times)))
            for i in range(n) for j in range(i + 1, n)}
    total = sum(pair.values())
    temp = max(total, 1.0) * 0.03
    for _ in range(rounds):
        if total == 0:
            break
        i = rng.randrange(n)
        g = groups[i]
        saved = (g.phase, [m[:] for m in g.mods])
        g.phase = (g.phase + rng.gauss(0, 0.06)) % 1.0
        for m, top in zip(g.mods, (0.22, 0.08)):
            m[0] = min(max(m[0] + rng.gauss(0, 0.03), 0.0), top)
            m[2] += rng.gauss(0, 0.5)
        new_pos = [g.bodies(t) for t in times]
        new_pair = {key: sum(clash(new_pos[k], pos[key[1] if key[0] == i else key[0]][k]) for k in range(len(times)))
                    for key in pair if i in key}
        new_total = total - sum(pair[key] for key in new_pair) + sum(new_pair.values())
        if new_total <= total or rng.random() < math.exp((total - new_total) / temp):
            pos[i], total = new_pos, new_total
            pair.update(new_pair)
        else:
            g.phase, g.mods = saved
        temp *= 0.99
    return total


def repel(mine, theirs, space, heading, gain):
    """Push away from nearby circles; also report how hard to brake if they are ahead."""
    px = py = 0.0
    brake = 1.0
    ch, sh = heading
    for x1, y1, r1 in mine:
        for x2, y2, r2 in theirs:
            ex, ey = x1 - x2, y1 - y2
            dist = math.hypot(ex, ey) or 1e-6
            gap = dist - r1 - r2
            if gap < space:
                push = ((space - gap) / space) ** 2 * gain
                px += ex / dist * push
                py += ey / dist * push
                if -(ex * ch + ey * sh) / dist > 0.4:
                    brake = min(brake, 0.25 + 0.75 * max(0.0, gap) / space)
    return px, py, brake


def smooth_loop(vals, half):
    """Circular moving average of a list of (x, y) over ±half samples."""
    n, w = len(vals), 2 * half + 1
    sx = sum(vals[k % n][0] for k in range(-half, half + 1))
    sy = sum(vals[k % n][1] for k in range(-half, half + 1))
    out = []
    for m in range(n):
        out.append((sx / w, sy / w))
        a, b = vals[(m - half) % n], vals[(m + half + 1) % n]
        sx += b[0] - a[0]
        sy += b[1] - a[1]
    return out


def relax(cast, rocks, rounds=24, fish=True):
    """Contacts, solved on the whole loop at once: wherever two bodies (or a body and a
    rock) still touch, both trails are nudged apart, and the nudge is spread over
    about a second before and after, so swimmers veer early and smoothly instead of
    bouncing. Repeats until nobody touches."""
    n = len(cast[0].track)

    def bodies_at(f, m):
        (x0, y0), (x1, y1) = f.track[(m - 2) % n], f.track[(m + 2) % n]
        h = math.atan2(y1 - y0, x1 - x0)
        x, y = f.track[m]
        return x, y, [(x + math.cos(h) * o, y + math.sin(h) * o, r) for o, r in f.circles]

    for rnd in range(rounds):
        disp = [[(0.0, 0.0)] * n for _ in cast]
        hits = 0
        for m in range(0, n, 2):
            now = [bodies_at(f, m) for f in cast]
            for i, f in enumerate(cast):
                xi, yi, bi = now[i]
                for j in range(i + 1, len(cast) if fish else 0):
                    g = cast[j]
                    xj, yj, bj = now[j]
                    if math.hypot(xi - xj, yi - yj) > f.reach + g.reach + 8:
                        continue
                    pad = 2.0 if f.group == g.group else 6.0
                    best = None
                    for a in bi:
                        for c in bj:
                            dx, dy = a[0] - c[0], a[1] - c[1]
                            d = math.hypot(dx, dy) or 1e-6
                            gap = d - a[2] - c[2] - pad
                            if gap < 0 and (best is None or gap < best[0]):
                                best = (gap, dx / d, dy / d)
                    if best:
                        hits += 1
                        gap, ux, uy = best
                        mi, mj = f.L ** 2, g.L ** 2
                        ki, kj = -gap * mj / (mi + mj), -gap * mi / (mi + mj)
                        di, dj = disp[i][m], disp[j][m]
                        disp[i][m] = (di[0] + ux * ki, di[1] + uy * ki)
                        disp[j][m] = (dj[0] - ux * kj, dj[1] - uy * kj)
                for rx, ry, rr in rocks:
                    worst = None
                    for a in bi:
                        dx, dy = a[0] - rx, a[1] - ry
                        d = math.hypot(dx, dy) or 1e-6
                        gap = d - a[2] - rr - 6
                        if gap < 0 and (worst is None or gap < worst[0]):
                            worst = (gap, dx / d, dy / d)
                    if worst:
                        hits += 1
                        di = disp[i][m]
                        disp[i][m] = (di[0] - worst[1] * worst[0], di[1] - worst[2] * worst[0])
        if not hits:
            break
        for i, f in enumerate(cast):
            d = disp[i]
            for m in range(1, n, 2):
                a, b = d[m - 1], d[(m + 1) % n]
                d[m] = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            late = rnd >= rounds - 6                       # later rounds: tighter, more exact fixes
            spread, half = (1.4, 3) if late else (2.5, 8)
            d = smooth_loop(smooth_loop(d, half), half)
            f.track = [(x + spread * dx, y + spread * dy) for (x, y), (dx, dy) in zip(f.track, d)]


def no_spurts(track, speed, limit=2.2, tries=40):
    """Iron out any step that would be faster than `limit` × the cruising speed."""
    n = len(track)
    track = list(track)
    for _ in range(tries):
        bad = [k for k in range(n) if math.dist(track[k], track[(k + 1) % n]) > limit * speed * STEP]
        if not bad:
            break
        for k in bad:
            for m in range(k - 3, k + 5):
                a, b, c = track[(m - 1) % n], track[m % n], track[(m + 1) % n]
                track[m % n] = ((a[0] + 2 * b[0] + c[0]) / 4, (a[1] + 2 * b[1] + c[1]) / 4)
    return track


def even_pace(track, half=12, passes=3):
    """Same trail, gentler pace: smooth how far the swimmer moves each step (±0.75 s),
    then lay it back along the trail, so there are no sudden spurts."""
    n = len(track)
    seg = [math.dist(track[k], track[(k + 1) % n]) for k in range(n)]
    pace = [(v, 0.0) for v in seg]
    for _ in range(passes):
        pace = smooth_loop(pace, half)
    cum, total = [0.0], 0.0
    for v in seg:
        total += v
        cum.append(total)
    scale = total / (sum(v for v, _ in pace) or 1.0)
    out, walked, k = [], 0.0, 0
    for m in range(n):
        while k < n - 1 and cum[k + 1] < walked:
            k += 1
        a, b = track[k], track[(k + 1) % n]
        f = (walked - cum[k]) / (seg[k] or 1.0)
        out.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
        walked += pace[m][0] * scale
    return out


def steer(i, f, tb, t, cast, bodies, rocks):
    """One swimmer's wishes for this step: a direction to head for, and a speed."""
    poly, npts, length = f.route.poly, len(f.route.poly), f.route.length
    # follow the loop: pure pursuit of a point a little further along than where I am
    near = [(k % npts) for k in range(f.idx - 30, f.idx + 50)]
    f.idx = min(near, key=lambda k: (poly[k][0] - f.x) ** 2 + (poly[k][1] - f.y) ** 2)
    if math.dist(poly[f.idx], (f.x, f.y)) > 1.5 * f.L:          # lost the way: look everywhere
        f.idx = min(range(npts), key=lambda k: (poly[k][0] - f.x) ** 2 + (poly[k][1] - f.y) ** 2)
    here = f.route.cum[f.idx]
    (cx, cy), (gtx, gty) = f.route.at((here + max(1.6 * f.L, 1.2 * f.speed)) / length)
    # keep to the timetable: hurry when behind it, ease off when ahead of it
    U, k = tb.at(t)
    behind = (((U - f.lag) % 1.0) * length - here + length / 2) % length - length / 2
    goal = min(max(f.speed * k + (0.3 if f.lag == 0 else 0.6) * behind, 0.35 * f.speed), 1.8 * f.speed)
    ch, sh = math.cos(f.h), math.sin(f.h)
    d = math.hypot(cx - f.x, cy - f.y) or 1.0
    wx, wy, brake = (cx - f.x) / d + 0.3 * gtx, (cy - f.y) / d + 0.3 * gty, 1.0
    vx, vy = ch * f.s, sh * f.s
    for j, g in enumerate(cast):
        if g is f:
            continue
        same = g.group == f.group
        space = 5.0 if same else 0.3 * f.L + 8
        rx, ry = g.x - f.x, g.y - f.y
        if math.hypot(rx, ry) > f.reach + g.reach + space + (f.s + g.s) * LOOK:
            continue
        px, py, br = repel(bodies[i], bodies[j], space, (ch, sh), 1.0 if same else 2.5)
        wx, wy = wx + px, wy + py
        if same:
            continue
        brake = min(brake, br)
        # on a collision course? find the moment of closest approach and dodge it early
        gvx, gvy = math.cos(g.h) * g.s, math.sin(g.h) * g.s
        rvx, rvy = gvx - vx, gvy - vy
        rv2 = rvx * rvx + rvy * rvy
        tau = min(max(-(rx * rvx + ry * rvy) / rv2, 0.0), LOOK) if rv2 > 1e-6 else 0.0
        gap = min(math.hypot(a[0] + vx * tau - b[0] - gvx * tau, a[1] + vy * tau - b[1] - gvy * tau) - a[2] - b[2]
                  for a in bodies[i] for b in bodies[j])
        if gap < space:
            urgency = (1 - tau / LOOK) * min(1.0, (space - gap) / space)
            ox, oy = -rx - rvx * tau, -ry - rvy * tau          # where they'll be, seen from me
            od = math.hypot(ox, oy) or 1.0
            side = 1.0 if (ch * oy - sh * ox) >= 0 else -1.0  # dodge to the side I'm already on
            wx += (-sh * side + ox / od) * urgency * 1.8
            wy += (ch * side + oy / od) * urgency * 1.8
            if rx * ch + ry * sh > 0 and (g.L > f.L or rx * math.cos(g.h) + ry * math.sin(g.h) > 0):
                brake = min(brake, 1 - 0.7 * urgency)        # give way to bigger ones and to those ahead
    look = max(2.0 * f.L, f.s * LOOK)
    for rx_, ry_, rr in rocks:                                  # swerve before reaching a rock
        tx_, ty_ = rx_ - f.x, ry_ - f.y
        along = tx_ * ch + ty_ * sh
        if along < -rr or along > look + rr:
            continue
        lateral = ch * ty_ - sh * tx_                           # + : the rock is on my left
        if abs(lateral) < rr + f.W + 14:
            urgency = 1 - max(0.0, along - rr) / look
            side = -1.0 if lateral > 0 else 1.0
            wx += -sh * side * urgency * 3.0
            wy += ch * side * urgency * 3.0
    px, py, br = repel(bodies[i], rocks, 0.3 * f.L + 8, (ch, sh), 3.0)
    return wx + px, wy + py, goal * min(brake, br)


def choreograph(groups, rocks, seed):
    rng = random.Random(seed * 131 + 3)
    tables = [Timetable(g, rng) for g in groups]
    plan_timetables(tables, rng)
    cast = [f for tb in tables for f in tb.members]
    table_of = {id(f): tb for tb in tables for f in tb.members}
    for f in cast:
        U, _ = table_of[id(f)].at(0.0)
        (f.x, f.y), (tx, ty) = f.route.at((U - f.lag) % 1.0)
        f.h, f.s, f.log = math.atan2(ty, tx), f.speed, []
        f.idx = min(range(len(f.route.poly)), key=lambda k: math.dist(f.route.poly[k], (f.x, f.y)))
    rock_circles = [(x, y, r) for x, y, r, _ in rocks]
    steps = int(round(PERIOD / STEP))
    for n in range(2 * steps):
        t = n * STEP
        bodies = [[(f.x + math.cos(f.h) * o, f.y + math.sin(f.h) * o, r) for o, r in f.circles] for f in cast]
        wishes = [steer(i, f, table_of[id(f)], t, cast, bodies, rock_circles) for i, f in enumerate(cast)]
        for f, (wx, wy, goal) in zip(cast, wishes):
            dh = (math.atan2(wy, wx) - f.h + math.pi) % TAU - math.pi
            limit = max(f.s, 0.3 * f.speed) / (0.85 * f.L) * STEP
            f.h += max(-limit, min(limit, dh * 3.0 * STEP))
            acc = 0.9 * f.speed * STEP
            f.s += max(-2.5 * acc, min(acc, max(goal, 0.15 * f.speed) - f.s))
            f.x += math.cos(f.h) * f.s * STEP
            f.y += math.sin(f.h) * f.s * STEP
        for f in cast:
            f.log.append((f.x, f.y))

    blend = int(round(8 / STEP))
    for f in cast:
        first, second = f.log[:steps], f.log[steps:]
        track = []
        for k in range(steps):           # the last 8 s fade into the first lap: a seamless loop
            x, y = second[k]
            if k >= steps - blend:
                w = (k - steps + blend + 1) / blend
                w = w * w * (3 - 2 * w)
                x, y = x + (first[k][0] - x) * w, y + (first[k][1] - y) * w
            track.append((x, y))
        track = track[-1:] + track[:-1]  # track[m] is now the position at time m·STEP
        for _ in range(2):               # soften the steering into a smooth glide
            track = [(sum(track[(m + o) % steps][0] for o in range(-3, 4)) / 7,
                      sum(track[(m + o) % steps][1] for o in range(-3, 4)) / 7) for m in range(steps)]
        f.track = track
    relax(cast, rock_circles)
    for f in cast:
        f.track = even_pace(f.track)
    relax(cast, rock_circles, rounds=10)
    for f in cast:
        f.track = no_spurts(f.track, f.speed)
    relax(cast, rock_circles, rounds=8, fish=False)     # last word: nobody is left on a rock
    for f in cast:
        f.track = no_spurts(f.track, f.speed, limit=2.6)
        keys = f.track[::BAKE]
        route = Route(keys)
        fr = [route.cum[m * 64] / route.length for m in range(len(keys))] + [1.0]
        kt = [m / len(keys) for m in range(len(keys))] + [1.0]
        fmt = lambda v: f"{v:.4f}".rstrip("0").rstrip(".") or "0"
        f.motion_xml = (f'<animateMotion dur="{PERIOD:.0f}s" repeatCount="indefinite" rotate="auto" '
                        f'calcMode="linear" keyTimes="{";".join(map(fmt, kt))}" '
                        f'keyPoints="{";".join(map(fmt, fr))}" path="{route.d}"/>')
    return cast


def pose(fish, t):
    """Position and heading of a simulated swimmer at time t (s)."""
    tr, n = fish.track, len(fish.track)
    m = (t / STEP) % n
    i = int(m)
    (x0, y0), (x1, y1) = tr[i], tr[(i + 1) % n]
    f = m - i
    return (x0 + (x1 - x0) * f, y0 + (y1 - y0) * f), math.atan2(y1 - y0, x1 - x0)


def min_gaps(cast):
    """Smallest distance between two swimmers of different groups over the whole loop (debug)."""
    worst = float("inf")
    for m in range(0, len(cast[0].track), 4):
        t = m * STEP
        bodies = []
        for f in cast:
            (x, y), h = pose(f, t)
            bodies.append([(x + math.cos(h) * o * f.L, y + math.sin(h) * o * f.L, r * f.W)
                           for o, r in BODY[f.kind]])
        for i in range(len(cast)):
            for j in range(i + 1, len(cast)):
                if cast[i].group == cast[j].group:
                    continue
                for x1, y1, r1 in bodies[i]:
                    for x2, y2, r2 in bodies[j]:
                        worst = min(worst, math.hypot(x1 - x2, y1 - y2) - r1 - r2)
    return worst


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
        k.kind, k.group, k.phase = "koi", k.uid, (-k.begin / k.dur) % 1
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
    arc = arctic(seed, kois, pads)
    groups = [[k] for k in kois]
    for name in ("pod", "line"):
        members = [f for f in arc["swimmers"] if f.group == name]
        if members:
            groups.append(members)
    choreograph(groups, arc["rocks"], seed)

    def on_rock(x, y, pad=8):
        return any(math.hypot(x - rx, y - ry) < rr + pad for rx, ry, rr, _ in arc["rocks"])

    def clear_spot(x, y, margin=40):
        return (margin < x < W - margin and 30 < y < H - 30 and
                all(math.hypot(x - px, y - py) > pr + 10 for px, py, pr in pads))

    # ripples: the koi rises to "kiss" the surface; orcas come up to breathe
    ripples, spouts = [], []
    breathers = [(k, 0.38, 4 if i == 0 else 3) for i, k in enumerate(kois[:2])]
    breathers += [(o, 0.24, 4 if o.uid == "o0" else 3) for o in arc["swimmers"] if o.kind == "orca"]
    for fish, nose, count in breathers:
        chosen = []
        for _ in range(300):
            if len(chosen) == count:
                break
            t = rng.uniform(0, PERIOD - 6)
            if any(abs(t - c) < 25 for c in chosen):
                continue
            (px, py), h = pose(fish, t)
            hx, hy = px + math.cos(h) * nose * fish.L, py + math.sin(h) * nose * fish.L
            if clear_spot(hx, hy) and not on_rock(hx, hy, 20):
                chosen.append(t)
                if fish.kind == "koi":
                    ripples.append(ripple(hx, hy, PERIOD, t / PERIOD, 0, rng.uniform(34, 46)))
                else:
                    ripples.append(ripple(hx, hy, PERIOD, t / PERIOD, 0, rng.uniform(40, 52), rings=2))
                    spouts.append(spout(hx, hy, PERIOD, t / PERIOD, 0))
    for _ in range(3):  # stray drops
        for _ in range(100):
            x, y = rng.uniform(60, W - 60), rng.uniform(40, H - 40)
            if clear_spot(x, y):
                d = rng.uniform(7, 12)
                drop = ripple(x, y, d, 0.08, -rng.uniform(0, d), rng.uniform(22, 32), rings=2)
                if not on_rock(x, y, 30):
                    ripples.append(drop)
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
    defs.append(ARCTIC_DEFS)
    for k in kois + arc["swimmers"]:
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
                          'fill="url(#padShadow)"/>' for i, (x, y, r) in enumerate(pads) if i not in arc["hidden_pads"])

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
        glint = (f'<ellipse cx="{num(x)}" cy="{num(y)}" rx="{rng.uniform(1.5, 4):.1f}" '
                      f'ry="{rng.uniform(.6, 1.2):.1f}" fill="#fff" opacity="0">'
                      f'<animate attributeName="opacity" values="0;0;.7;0;0" '
                      f'keyTimes="0;{a:.3f};{a + .06:.3f};{a + .16:.3f};1" dur="{d:.1f}s" '
                 f'begin="{-rng.uniform(0, d):.1f}s" repeatCount="indefinite"/></ellipse>')
        if not on_rock(x, y):
            glints.append(glint)

    swimmers = list(reversed(kois)) + arc["swimmers"]
    shadows = "".join(f'<use href="#{k.uid}" transform="translate({k.depth[0][0]} {k.depth[0][1]})" '
                      f'filter="url(#sh{k.uid})"/>' for k in swimmers)
    fish = "".join(f'<use href="#{k.uid}" opacity="{k.depth[3]}"/>' for k in swimmers)
    pads_svg = "".join(svg for i, svg in enumerate(lily_pad(rng, i, x, y, r, i in lotus)
                                                  for i, (x, y, r) in enumerate(pads)) if i not in arc["hidden_pads"])

    names = [k.variety for k in kois]
    stamp = f"{MONTHS[day.month - 1][:3].lower()} {day.day:02d} · {day.year}"
    title = "Animated koi pond, made 100% with code"
    desc = ("Top-down view of a pond: " + ", ".join(names) +
            " swim between lily pads, lotus flowers and floating petals, with orcas, swimming penguins"
            " and polar bears resting on rocks. Generated by koi/generate_pond.py.")
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
           f'role="img" aria-labelledby="ttl dsc"><title id="ttl">{title}</title><desc id="dsc">{desc}</desc>'
           f'<!-- 🎏 generated by koi/generate_pond.py · seed {seed} · do not edit by hand -->'
           f'<defs>{"".join(defs)}</defs>'
           f'<g clip-path="url(#pond)">'
           f'<rect width="{W}" height="{H}" fill="url(#water)"/><rect width="{W}" height="{H}" fill="url(#glow)"/>'
           f'<g>{"".join(floor)}</g><g>{"".join(light)}</g>'
           f'<g>{arc["floor"]}{pad_shadows}{"".join(petals_bg)}</g>'
           f'<g>{shadows}</g><g>{fish}</g>'
           f'<g>{"".join(ripples)}</g>'
           f'<g>{pads_svg}</g><g>{arc["tops"]}</g><g>{"".join(spouts)}</g>'
           f'<g>{"".join(petals_fg)}</g><g>{"".join(glints)}</g>'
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
