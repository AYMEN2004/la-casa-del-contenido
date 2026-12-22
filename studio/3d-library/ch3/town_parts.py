"""Building blocks for the Channel 3 town: houses, clocktower, props. Used by build_town_set.py.

House space: facade on y=0 looking at -Y, body behind it (+Y), ground at z=0, x centred.
"""
import math
import random

import bpy
from mathutils import Matrix, Vector

import ch3_lib as L
from ch3_lib import MB, catmull, superellipse

TURN = Matrix.Rotation(math.pi / 2, 4, "Z")  # local (x, y) -> (-y, x)


def at(x, y, z=0.0, deg=0.0):
    return Matrix.Translation((x, y, z)) @ Matrix.Rotation(math.radians(deg), 4, "Z")


def xz_quad(b, x0, x1, z0, z1, y, mat, xf=None):
    b.add([(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)], [(0, 1, 2, 3)], mat, xf=xf, smooth=False)


# ---------------------------------------------------------------- house details
def window(b, m, x, z, w, h, xf=None, lit=False, box=False, arch=False, frame="cream"):
    """Glass sits behind a chunky frame so it reads as a recess. z is the sill height."""
    f, t = 0.085, 0.11
    fm = m[frame]
    xz_quad(b, x - w / 2, x + w / 2, z, z + h, -.012, m["glass_lit" if lit else "glass"], xf)
    b.box((x - w / 2 - f, -t, z - f), (x - w / 2, .02, z + h + f), fm, r=.018, seg=1, xf=xf)
    b.box((x + w / 2, -t, z - f), (x + w / 2 + f, .02, z + h + f), fm, r=.018, seg=1, xf=xf)
    b.box((x - w / 2, -t, z + h), (x + w / 2, .02, z + h + f), fm, r=.018, seg=1, xf=xf)
    b.box((x - w / 2 - f - .05, -t - .07, z - f - .03), (x + w / 2 + f + .05, .02, z), fm, r=.02, seg=1, xf=xf)
    b.box((x - .02, -.05, z), (x + .02, .0, z + h), fm, r=0, xf=xf, smooth=False)
    b.box((x - w / 2, -.05, z + h * .52), (x + w / 2, .0, z + h * .52 + .04), fm, r=0, xf=xf, smooth=False)
    if box:
        planter(b, m, x, -.24, z - .33, w + .12, .25, .22, xf=xf, seed=int(abs(x * 31 + z * 7)), bush=.16)


def planter(b, m, x, y, z, w, d, h, xf=None, seed=0, bush=.24, body="planter"):
    """Timber trough with blocky bushes and a few flowers."""
    rng = random.Random(seed)
    b.box((x - w / 2, y - d / 2, z), (x + w / 2, y + d / 2, z + h), m[body], r=.02, seg=1, xf=xf)
    b.box((x - w / 2 - .025, y - d / 2 - .025, z + h - .06), (x + w / 2 + .025, y + d / 2 + .025, z + h), m[body],
          r=.015, seg=1, xf=xf)
    n = max(2, round(w / (bush * 1.35)))
    for i in range(n):
        bx = x - w / 2 + w * (i + .5) / n
        s = bush * rng.uniform(.85, 1.15)
        b.box((bx - s * .72, y - s * .7, z + h - .05), (bx + s * .72, y + s * .7, z + h + s * 1.15),
              m["leaf" if i % 2 else "leaf2"], r=s * .32, seg=2, xf=xf)
        k = s * .17
        fx, fz = bx + rng.uniform(-.4, .4) * s, z + h + s * rng.uniform(.4, .85)
        b.box((fx - k, y - s * .7 - k * .8, fz - k), (fx + k, y - s * .7 + k, fz + k),
              m[rng.choice(("red", "yellow", "cream"))], r=k * .4, seg=1, xf=xf)


def door(b, m, x, w=.92, h=1.95, mat="wood", xf=None):
    f = .10
    b.box((x - w / 2, -.05, .10), (x + w / 2, .02, h), m[mat], r=.015, seg=1, xf=xf)
    for s, z0, z1 in ((-1, .28, .95), (1, .28, .95), (-1, 1.08, h - .16), (1, 1.08, h - .16)):
        cx = x + s * w * .22
        b.box((cx - w * .15, -.085, z0), (cx + w * .15, -.03, z1), m["wood2"], r=.02, seg=1, xf=xf)
    for s in (-1, 1):
        cx = x + s * (w / 2 + f / 2)
        b.box((cx - f / 2, -.13, .06), (cx + f / 2, .02, h + .02), m["cream"], r=.02, seg=1, xf=xf)
    b.box((x - w / 2 - f - .05, -.17, h), (x + w / 2 + f + .05, .02, h + .15), m["cream"], r=.025, seg=1, xf=xf)
    b.box((x - w / 2 - .2, -.42, 0), (x + w / 2 + .2, .02, .11), m["stone"], r=.03, seg=1, xf=xf)
    b.ball((x + w * .37, -.10, 1.0), .042, m["brass"], sub=2, xf=xf)


def shop_window(b, m, x, w, lit=True):
    window(b, m, x, .72, w, 1.12, lit=lit)
    b.box((x - w / 2 - .1, -.10, .12), (x + w / 2 + .1, .02, .52), m["cream"], r=.02, seg=1)


def awning(b, m, x0, x1, z, colour, depth=.85):
    """Striped canopy with a scalloped valance."""
    n = max(4, round((x1 - x0) / .24))
    n += 1 - n % 2
    sw = (x1 - x0) / n
    for i in range(n):
        a = x0 + sw * i
        mat = m[colour if i % 2 == 0 else "white"]
        poly = [(0, z), (-depth, z - .42), (-depth, z - .50), (0, z - .06)]
        b.prism(poly, -(a + sw), -a, mat, xf=TURN, smooth=False)
        # rounded drop at the front edge
        pts = [(a, z - .42), (a + sw, z - .42), (a + sw, z - .58)]
        pts += [(a + sw / 2 + sw / 2 * math.cos(t), z - .58 - sw * .42 * math.sin(t))
                for t in (math.pi * k / 6 for k in range(1, 6))]
        pts.append((a, z - .58))
        b.prism(pts, -depth - .03, -depth + .005, mat, smooth=False)


def roof(b, half, y0, y1, z_eave, rise, mat, trim, xf=None, over=.28, th=.13):
    """Pitched roof, ridge along Y. Shingles run down each slope."""
    k = rise / half
    cs = 1 / math.sqrt(1 + k * k)
    zr = z_eave + rise

    def uv(co, n):
        return co.y / 2.0, abs(co.x) / cs / 2.0
    xe = half + over
    for s in (-1, 1):
        poly = [(0, zr), (s * xe, zr - k * xe), (s * xe, zr - k * xe + th / cs), (0, zr + th / cs)]
        b.prism(poly, y0, y1, mat, r=.025, seg=1, uv=uv, xf=xf)
        for y in (y0, y1):  # barge boards
            q = [(0, zr - .10), (s * (xe - .02), zr - k * xe - .10), (s * (xe - .02), zr - k * xe + .05), (0, zr + .06)]
            b.prism(q, y - .035, y + .035, trim, xf=xf, smooth=False)
    b.box((-.09, y0 - .02, zr + th / cs - .08), (.09, y1 + .02, zr + th / cs + .06), mat, r=.04, seg=1, xf=xf,
          uv=lambda c, n: (c.y / 2, .1))


def chimney(b, m, x, y, z0, z1):
    b.box((x - .24, y - .24, z0), (x + .24, y + .24, z1), m["chimney"], r=.03, seg=1)
    b.box((x - .31, y - .31, z1 - .06), (x + .31, y + .31, z1 + .10), m["stone"], r=.03, seg=1)
    b.box((x - .13, y - .13, z1 + .08), (x + .13, y + .13, z1 + .26), m["brick"], r=.03, seg=1)


def house(name, coll, m, wall, roof_mat, style="gable", w=3.8, d=3.6, h=4.2, rise=1.9, door_x=.95, shop=None,
          boxes=True, chim=None, trim="cream", door_mat="wood", dormers=1, seed=0, scale=1.0):
    """style 'gable': pointed front. 'side': roof slopes to the street, with dormers. shop: awning colour or None."""
    rng = random.Random(seed)
    b = MB()
    W, T, half = m[wall], m[trim], w / 2
    if style == "gable":
        b.prism([(-half, 0), (half, 0), (half, h), (0, h + rise), (-half, h)], 0, d, W, r=.03, seg=1)
        roof(b, half, -.30, d + .2, h, rise, m[roof_mat], T)
    else:
        # ridge parallel to the street: build sideways, then turn into place
        dep = Matrix.Translation((0, d / 2, 0)) @ TURN
        b.prism([(-d / 2, 0), (d / 2, 0), (d / 2, h), (0, h + rise), (-d / 2, h)], -half, half, W, r=.03, seg=1, xf=dep)
        roof(b, d / 2, -half - .2, half + .2, h, rise, m[roof_mat], T, xf=dep)
        for i in range(dormers):
            cx = (i + .5) / dormers * w - half
            z0 = h + .12
            b.prism([(cx - .48, z0), (cx + .48, z0), (cx + .48, z0 + .85), (cx, z0 + 1.28), (cx - .48, z0 + .85)],
                    .16, d / 2, W, r=.02, seg=1)
            roof(b, .48, -.02, d / 2, z0 + .85, .43, m[roof_mat], T, xf=Matrix.Translation((cx, .04, 0)), over=.17, th=.09)
            window(b, m, cx, z0 + .22, .44, .60, xf=Matrix.Translation((0, .16, 0)), lit=rng.random() < .5)

    # stone plinth, floor band, eave board and corner boards
    b.box((-half - .05, -.06, 0), (half + .05, d + .05, .30), m["stone"], r=.03, seg=1)
    b.box((-half - .05, -.08, 2.38), (half + .05, d + .02, 2.56), T, r=.03, seg=1)
    if style == "side":
        b.box((-half - .03, -.07, h - .22), (half + .03, .05, h - .04), T, r=.03, seg=1)
    for s in (-1, 1):
        b.box((s * half - .08, -.05, .30), (s * half + .08, .11, h - .02), T, r=.02, seg=1)

    # upper floor
    zu, hh = 2.92, min(1.05, h - 3.15)
    for cx in (-w * .235, w * .235):
        window(b, m, cx, zu, .72, hh, lit=rng.random() < .55, box=boxes)
    if style == "gable" and rise > 1.3:
        window(b, m, 0, h + .28, .50, .66, lit=rng.random() < .5)

    # ground floor
    door(b, m, door_x, mat=door_mat)
    sx = -math.copysign(w * .235, door_x)
    if shop:
        shop_window(b, m, sx, 1.25)
        awning(b, m, sx - .92, sx + .92, 2.40, shop)
    else:
        window(b, m, sx, .95, .92, 1.0, lit=rng.random() < .6)
        planter(b, m, sx, -.32, 0, 1.15, .42, .36, seed=seed + 3, bush=.27)

    # side walls get windows so the set holds up from other angles
    for deg, px in ((-90, -half), (90, half)):
        for cy in (d * .3, d * .72):
            y = d - cy if deg < 0 else cy
            window(b, m, 0, zu, .62, hh, xf=at(px, y, 0, deg), lit=rng.random() < .4)
            window(b, m, 0, .95, .62, .95, xf=at(px, y, 0, deg), lit=rng.random() < .4)
    if chim:
        chimney(b, m, chim[0], chim[1], h + .2, h + rise + .55)
    return b.obj(name, coll, scale)


# ---------------------------------------------------------------- clocktower
def clocktower(coll, m, scale=1.0):
    b = MB()
    rng = random.Random(5)
    W, T = m["tower"], m["tower_trim"]
    hw = 1.12
    b.box((-hw - .22, -hw - .22, 0), (hw + .22, hw + .22, .8), m["tower_brick"], r=.06, seg=2)
    b.box((-hw, -hw, .7), (hw, hw, 8.4), W, r=.06, seg=2)
    for z in (3.2, 5.9):
        b.box((-hw - .09, -hw - .09, z), (hw + .09, hw + .09, z + .2), T, r=.04, seg=1)
    for k in range(4):
        R = Matrix.Rotation(k * math.pi / 2, 4, "Z")
        for i in range(17):  # corner quoins
            q = .42 if i % 2 else .28
            b.box((-hw - .035, -hw - .035, .9 + i * .44), (-hw + q, -hw + .1, 1.28 + i * .44), T, r=.025, seg=1, xf=R)
        for _ in range(11):  # scattered exposed bricks
            x, z = rng.uniform(-.55, .45), rng.uniform(1.0, 8.0)
            b.box((x - .16, -hw - .025, z), (x + .16, -hw + .05, z + .15), m["tower_brick"], r=.02, seg=1, xf=R)
        for z in (4.1, 6.7):
            window(b, m, 0, z, .34, .85, xf=R @ Matrix.Translation((0, -hw, 0)), lit=True, frame="tower_trim")
    door(b, m, 0, w=.95, xf=Matrix.Translation((0, -hw - .22, 0)))

    # belfry with the clock on all four sides
    c = 1.36
    b.box((-c - .10, -c - .10, 8.2), (c + .10, c + .10, 8.48), T, r=.06, seg=2)
    b.box((-c, -c, 8.42), (c, c, 11.1), W, r=.07, seg=2)
    b.box((-c - .17, -c - .17, 11.0), (c + .17, c + .17, 11.3), T, r=.07, seg=2)
    R0, zc, n = .98, 9.78, 48
    for k in range(4):
        R = Matrix.Rotation(k * math.pi / 2, 4, "Z")
        ring = [(math.cos(a) * R0, -c - .03, zc + math.sin(a) * R0) for a in (2 * math.pi * i / n for i in range(n))]
        b.add(ring, [list(range(n))], m["clock"], xf=R, smooth=False,
              uv=lambda co, nn: (.5 + co.x / (2 * R0) * .97, .5 + (co.z - zc) / (2 * R0) * .97))
        b.tube([(math.cos(a) * (R0 + .04), -c - .02, zc + math.sin(a) * (R0 + .04))
                for a in (2 * math.pi * i / 40 for i in range(40))], .085, T, k=8, closed=True, xf=R)
        for deg, ln, wd in ((-60, .50, .055), (60, .74, .038)):  # ten past ten
            hand = R @ Matrix.Translation((0, -c, zc)) @ Matrix.Rotation(math.radians(deg), 4, "Y")
            b.box((-wd, -.085, -.12), (wd, -.05, ln), m["ink"], r=.015, seg=1, xf=hand)
        b.cyl((0, -c - .11, zc), (0, -c - .02, zc), .085, m["ink"], k=14, xf=R)

    # pyramid roof
    e, z0, z1 = c + .30, 11.28, 14.3
    v = [(-e, -e, z0), (e, -e, z0), (e, e, z0), (-e, e, z0), (0, 0, z1)]
    slope = math.hypot(e, z1 - z0)
    for k in range(4):
        R = Matrix.Rotation(k * math.pi / 2, 4, "Z")
        b.add([v[0], v[1], v[4]], [(0, 1, 2)], m["roof_gold"], xf=R, smooth=False,
              uv=lambda co, nn: (co.x / 2.0, (z1 - co.z) / (z1 - z0) * slope / 2.0))
    b.add(v[:4], [(3, 2, 1, 0)], T, smooth=False)
    b.box((-e - .03, -e - .03, z0 - .1), (e + .03, e + .03, z0 + .06), T, r=.03, seg=1)
    b.cyl((0, 0, z1 - .25), (0, 0, z1 + .55), .07, m["brass"], r1=.03, k=8)
    b.ball((0, 0, z1 + .1), .16, m["brass"])
    return b.obj("Clocktower", coll, scale)


# ---------------------------------------------------------------- props
def tree(name, coll, m, h=3.0, seed=0, scale=1.0):
    """Chunky trunk with stacked rounded-cube foliage."""
    rng = random.Random(seed)
    b = MB()
    b.box((-.13, -.13, 0), (.13, .13, h * .55), m["trunk"], r=.05, seg=2)
    r = h * .27
    parts = [(0, 0, h * .60, 1.0), (-.55, .1, h * .52, .66), (.58, -.1, h * .55, .64), (.05, -.55, h * .53, .60),
             (0, .55, h * .56, .62), (.12, .05, h * .84, .72)]
    for i, (x, y, z, s) in enumerate(parts):
        q = r * s
        spin = Matrix.Translation((x * r * 1.25, y * r * 1.25, z)) @ Matrix.Rotation(rng.uniform(-.3, .3), 4, "Z")
        b.box((-q, -q, -q * .86), (q, q, q * .86), m["leaf" if i % 2 else "leaf2"], r=q * .36, seg=3, xf=spin)
    b.box((-.42, -.42, 0), (.42, .42, .16), m["stone"], r=.03, seg=1)
    b.box((-.34, -.34, .1), (.34, .34, .19), m["soil"], r=.03, seg=1)
    return b.obj(name, coll, scale)


LAMP_Z = 3.02


def streetlamp(name, coll, m, scale=1.0):
    b = MB()
    K = m["iron"]
    b.box((-.17, -.17, 0), (.17, .17, .16), K, r=.03, seg=1)
    b.cyl((0, 0, .1), (0, 0, .55), .10, K, r1=.065, k=10)
    b.cyl((0, 0, .5), (0, 0, 2.72), .048, K, k=10)
    for z in (.56, 2.50):
        b.cyl((0, 0, z), (0, 0, z + .07), .085, K, k=10)
    b.box((-.30, -.025, 2.40), (.30, .025, 2.45), K, r=.012, seg=1)
    b.box((-.17, -.17, 2.70), (.17, .17, 2.77), K, r=.02, seg=1)
    b.box((-.135, -.135, 2.77), (.135, .135, 3.20), m["lamp"], r=.02, seg=1)
    for sx in (-1, 1):
        for sy in (-1, 1):
            b.box((sx * .15 - .018, sy * .15 - .018, 2.75), (sx * .15 + .018, sy * .15 + .018, 3.22), K, r=0, smooth=False)
    s = .24
    v = [(-s, -s, 3.20), (s, -s, 3.20), (s, s, 3.20), (-s, s, 3.20), (0, 0, 3.46)]
    b.add(v, [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4), (3, 2, 1, 0)], K, smooth=False)
    b.ball((0, 0, 3.47), .05, K, sub=2)
    return b.obj(name, coll, scale)


def cloud(name, coll, m, loc, width, seed=0):
    """Puffy, slightly squared-off cumulus with a flat base."""
    rng = random.Random(seed)
    b = MB()
    lumps = [(0, 0, .30, .34), (-.27, .03, .19, .24), (.27, -.02, .21, .25), (-.47, 0, .09, .14), (.47, .02, .10, .15),
             (-.12, -.12, .16, .24), (.13, -.13, .15, .23), (.10, .08, .42, .22)]
    for x, y, z, r in lumps:
        r *= rng.uniform(.94, 1.08)

        def squarish(v, c=Vector((x, y, z)), r=r):
            d = v.normalized()
            q = (abs(d.x) ** 2.6 + abs(d.y) ** 2.6 + abs(d.z) ** 2.6) ** (-1 / 2.6)
            p = c + d * q * r
            p.z = p.z if p.z > .04 else .04 + (p.z - .04) * .16
            return p * width
        b.ball((0, 0, 0), 1.0, m["cloud"], sub=4, xf=squarish)
    ob = b.obj(name, coll, weighted=False)
    ob.location = loc
    ob.visible_shadow = False
    return ob


FLAGS = ("red", "orange", "yellow", "green", "blue", "purple")


def bunting(name, coll, m, p0, p1, sag, size=.34, seed=0):
    """Pennant string from p0 to p1 with a natural sag."""
    rng = random.Random(seed)
    p0, p1 = Vector(p0), Vector(p1)

    def pt(t):
        p = p0.lerp(p1, t)
        p.z -= sag * 4 * t * (1 - t)
        return p
    b = MB()
    b.tube([pt(i / 24) for i in range(25)], .014, m["cord"], k=5)
    n = int((p1 - p0).length / (size * 1.28))
    along = (p1 - p0)
    along.z = 0
    side = along.normalized().cross(Vector((0, 0, 1)))
    for i in range(n):
        t = (i + .5) / n
        half = size * .43 / (p1 - p0).length
        a, c = pt(t - half), pt(t + half)
        tip = (a + c) / 2 + Vector((0, 0, -size * 1.12)) + side * rng.uniform(-.09, .09)
        o = side * .008
        b.add([a - o, c - o, tip - o, a + o, c + o, tip + o],
              [(0, 1, 2), (5, 4, 3), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)],
              m[FLAGS[(i + seed) % len(FLAGS)]], smooth=False)
    return b.obj(name, coll, weighted=False)
