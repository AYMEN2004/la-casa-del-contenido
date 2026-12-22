"""Channel 3 hero: builds zack_hero_master.blend, its textures and preview renders.

One command does everything:
    python build_zack_rig.py            (Studio venv: draws textures, then launches Blender headless)
Extra flags after the script name: --no-render, --sheet (expression/turnaround QA renders)

Design units: 1.0 = 100 px of zack_reference.jpg, ground at z=0, Zack faces -Y.
Everything is multiplied by S on output, giving a 1.9 m character.
"""
import math
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
OUT = HERE / "zack_hero_master.blend"
S = 0.28

try:
    import bpy
except ImportError:
    bpy = None

if bpy is None:
    import ch3_textures
    ch3_textures.make_zack_textures()
    sys.exit(subprocess.call([BLENDER, "--background", "--factory-startup", "--python-exit-code", "1",
                              "--python", str(Path(__file__).resolve()), "--", *sys.argv[1:]]))

import random

from mathutils import Matrix, Vector

import ch3_lib as L
from ch3_lib import MB, catmull, superellipse
from zack_utils import EXPRESSIONS, set_zack_expression

TEX = HERE / "textures"
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


# ================================================================ materials
def load_img(name):
    im = bpy.data.images.load(str(TEX / name))
    im.use_fake_user = True
    return im


def face_material():
    """All 7 faces live in one shader, picked by the head's keyable "expression" property."""
    mat = L.make_mat("Zack_Face", "#EFC4A4", rough=0.5, spec=0.3)
    nt = mat.node_tree
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.attribute_type = "OBJECT"
    attr.attribute_name = "expression"
    attr.location = (-1100, 700)
    prev = None
    for i, name in enumerate(EXPRESSIONS):
        img = L.image_node(mat, load_img(f"face_{name}.png"), (-900, 300 - i * 290), extension="EXTEND")
        img.name = img.label = f"face_{name}"
        if prev is None:
            prev = img.outputs["Color"]
            continue
        cmp_ = nt.nodes.new("ShaderNodeMath")
        cmp_.operation = "COMPARE"
        cmp_.inputs[1].default_value = i
        cmp_.inputs[2].default_value = 0.5
        cmp_.location = (-600 + i * 170, 520)
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.location = (-600 + i * 170, 250)
        nt.links.new(attr.outputs["Fac"], cmp_.inputs[0])
        nt.links.new(cmp_.outputs[0], mix.inputs[0])
        a, b = [s for s in mix.inputs if s.type == "RGBA"][:2]
        nt.links.new(prev, a)
        nt.links.new(img.outputs["Color"], b)
        prev = next(s for s in mix.outputs if s.type == "RGBA")
    b = L.bsdf_of(mat)
    b.location, nt.nodes["Material Output"].location = (800, 250), (1100, 250)
    nt.links.new(prev, b.inputs["Base Color"])
    nt.nodes.active = nt.nodes["face_deadpan"]
    return mat


def textured(name, img, rough, alpha=False):
    mat = L.make_mat(name, "#FFFFFF", rough=rough, spec=0.35)
    n = L.image_node(mat, load_img(img), extension="EXTEND")
    b = L.bsdf_of(mat)
    mat.node_tree.links.new(n.outputs["Color"], b.inputs["Base Color"])
    if alpha:
        mat.node_tree.links.new(n.outputs["Alpha"], b.inputs["Alpha"])
    return mat


def materials():
    m = {
        "face": face_material(),
        "hoodie": textured("Zack_HoodieFront", "zack_hoodie.png", 0.62),
        "emblem": textured("Zack_ChestEmblem", "zack_chest_emblem.png", 0.5, alpha=True),
        "skin": L.make_mat("Zack_Skin", "#EFC4A4", 0.5, 0.3),
        "black": L.make_mat("Zack_HoodieBlack", "#17181C", 0.62, 0.35),
        "black2": L.make_mat("Zack_HoodieTrim", "#212329", 0.6, 0.35),
        "cyan": L.make_mat("Zack_Cyan", "#1DB5E4", 0.5, 0.35),
        "pants": L.make_mat("Zack_Pants", "#333C4A", 0.65, 0.3),
        "pants2": L.make_mat("Zack_PantsPocket", "#2C3440", 0.65, 0.3),
        "shoe": L.make_mat("Zack_ShoeUpper", "#111622", 0.42, 0.45),
        "hair": L.make_mat("Zack_Hair", "#232A38", 0.38, 0.5),
        "glasses": L.make_mat("Zack_Glasses", "#38353A", 0.4, 0.5),
    }
    return m


# ================================================================ body parts
def torso_uv(co, n):
    return (co.x + 1.2) / 2.4, (co.z - 2.35) / 2.4


def build_torso(m, coll):
    b = MB()
    D = 0.60
    # slight chest taper so it reads as a soft toy, not a cardboard box
    def taper(v):
        t = (v.z - 2.4) / 2.3
        v.x *= 1.0 - 0.02 * t
        return v
    b.box((-1.11, -D, 2.45), (1.11, D, 4.70), m["hoodie"], r=0.11, seg=3, uv=torso_uv, xf=taper)
    b.box((-1.135, -D - .025, 2.33), (1.135, D + .025, 2.585), m["black2"], r=0.07, seg=3)
    # kangaroo pocket
    pocket = [(-.80, 2.60), (.80, 2.60), (.80, 2.78), (.60, 3.18), (.50, 3.29), (-.50, 3.29), (-.60, 3.18), (-.80, 2.78)]
    b.prism(pocket, -D - .075, -D + .02, m["black"], r=0.032, seg=3)
    for s in (-1, 1):  # stitched pocket openings
        b.tube([(s * .765, -D - .078, 2.80), (s * .575, -D - .078, 3.175)], 0.016, m["black2"], k=6)
    # chest emblem decal
    e, z = 0.225, 3.98
    b.add([(-e, -D - .004, z - e), (e, -D - .004, z - e), (e, -D - .004, z + e), (-e, -D - .004, z + e)],
          [(0, 1, 2, 3)], m["emblem"], uv=lambda c, n: ((c.x + e) / (2 * e), (c.z - z + e) / (2 * e)))

    # hood: a draped outer roll and a tucked inner roll, both dipping into a V at the front
    def ring(rx, ry, z_back, z_side, z_front, sharp, n=36):
        pts = []
        for i in range(n):
            a = 2 * math.pi * i / n
            x, y = math.sin(a) * rx, math.cos(a) * ry
            f = max(0.0, -math.cos(a))
            bk = max(0.0, math.cos(a))
            pts.append((x, y, z_side + (z_front - z_side) * f ** sharp + (z_back - z_side) * bk))
        return pts
    b.tube(ring(0.88, 0.72, 4.88, 4.83, 4.44, 1.7), 0.205, m["black"], k=10, closed=True, ry=0.17)
    b.tube(ring(0.76, 0.66, 5.00, 4.95, 4.55, 1.7), 0.115, m["black2"], k=8, closed=True, ry=0.13)
    # hood bag hanging down the back
    bag = []
    for t in range(9):
        u = t / 8
        w = 0.88 * math.sin(math.pi * (0.16 + 0.80 * (1 - u) * 0.62 + 0.0)) ** 0.8
        z = 4.98 - 1.25 * u
        d = 0.30 * math.sin(math.pi * min(1, 0.25 + u * .72))
        bag.append([(x * w / 1.0, D - .06 + max(0, y) * 1.0 * d * 2 + min(0, y) * .1, z)
                    for x, y in superellipse(1, 1, 2.6, 18)])
    b.loft(bag, m["black"])
    # drawstrings
    for s in (-1, 1):
        x = s * 0.30
        b.tube(catmull([(x * 1.0, -.86, 4.50), (x, -.80, 4.36), (x, -D - .045, 4.18), (x, -D - .035, 3.78)], 8),
               0.028, m["black2"], k=6)
        b.cyl((x, -D - .035, 3.80), (x, -D - .035, 3.63), 0.040, m["shoe"], k=8)
    return b.obj("Zack_Torso", coll, S)


def build_neck(m, coll):
    b = MB()
    rings = [[(x, y - .06, z) for x, y in superellipse(.50, .50, 2.4, 16)] for z in (4.42, 4.95)]
    b.loft(rings, m["skin"])
    return b.obj("Zack_Neck", coll, S, weighted=False)


ZB, ZT, HX, HY = 4.68, 6.28, 0.745, 0.72


def build_head(m, coll):
    prof, R, T = [], 0.30, 0.46  # (z, inset) with rounded chin and crown
    for i in range(1, 8):
        a = math.pi / 2 * i / 7
        prof.append((ZB + R - R * math.cos(a), R - R * math.sin(a)))
    for i in range(1, 6):
        t = i / 6
        prof.append((ZB + R + (ZT - T - ZB - R) * t, -0.012 * math.sin(math.pi * t)))
    for i in range(7):
        a = math.pi / 2 * i / 7
        prof.append((ZT - T + T * math.sin(a), T - T * math.cos(a)))
    rings = [[(x, y, z) for x, y in superellipse(HX - ins, HY - ins, 2.75, 40, phase=math.pi / 40)]
             for z, ins in prof]
    b = MB()

    def face_uv(co, n):  # straight-on projection; the back samples plain skin
        v = (co.z - (6.25 - 1.6)) / 1.6
        return ((co.x + 0.8) / 1.6 if n.y < 0.05 else 0.004, v)
    b.loft(rings, m["face"], uv=face_uv)
    ob = b.obj("Zack_Head", coll, S, weighted=False)
    ob["expression"] = 0
    ob.id_properties_ui("expression").update(min=0, max=len(EXPRESSIONS) - 1,
                                             description=", ".join(f"{i}={n}" for i, n in enumerate(EXPRESSIONS)))
    return ob


def build_glasses(m, coll):
    b = MB()

    def wrap(x, z):  # hug the curve of the face
        return (x, -HY - 0.075 + 0.16 * abs(x) ** 2.4, z)

    for s in (-1, 1):
        cx, cz, w, h = s * 0.375, 5.475, 0.300, 0.215
        pts = []
        for x, z in superellipse(w, h, 4.2, 28, phase=math.pi / 28):
            squeeze = 1.0 + 0.05 * (z / h)  # slightly wider at the brow line
            pts.append(wrap(cx + x * squeeze, cz + z))
        b.tube(pts, 0.030, m["glasses"], k=8, closed=True)
        # hinge + temple arm back over the ear
        hx = s * 0.700
        p = wrap(hx, 5.60)
        b.tube([(hx, p[1], 5.60), (s * .775, -.52, 5.60), (s * .800, -.35, 5.60), (s * .800, .05, 5.59),
                (s * .775, .26, 5.50)], 0.026, m["glasses"], k=6, ry=0.036)
    b.tube([wrap(-.095, 5.53), (-.045, -HY - .092, 5.565), (.045, -HY - .092, 5.565), wrap(.095, 5.53)],
           0.026, m["glasses"], k=8)
    return b.obj("Zack_Glasses", coll, S, weighted=False)


def build_hair(m, coll):
    b = MB()
    C = Vector((0, 0.05, 5.55))
    mat = m["hair"]

    def lock(pts, w, th, n=9, k=8, root=0.62, up=None):
        """Chunky tapered tuft swept along pts, ending in a point."""
        P = catmull(pts, n)
        rings = []
        for i, p in enumerate(P[:-1]):
            t = i / n
            T = (P[i + 1] - P[max(i - 1, 0)]).normalized()
            N = Vector(up) if up else (p - C)
            N = (N - T * N.dot(T)).normalized()
            B = T.cross(N)
            if t < 0.38:
                q = t / 0.38
                f = root + (1 - root) * math.sin(q * math.pi / 2)
            else:
                f = 1 - ((t - 0.38) / 0.62) ** 1.55
            ring = []
            for x, y in superellipse(1, 1, 1.75, k):
                ring.append(p + B * x * w * f + N * y * th * (f ** .85))
            rings.append(ring)
        # close the tip on a single point
        verts = [q for r in rings for q in r] + [P[-1], P[0]]
        nr = len(rings)
        faces = [[i * k + a, i * k + (a + 1) % k, (i + 1) * k + (a + 1) % k, (i + 1) * k + a]
                 for i in range(nr - 1) for a in range(k)]
        faces += [[(nr - 1) * k + a, (nr - 1) * k + (a + 1) % k, nr * k] for a in range(k)]
        faces += [[(a + 1) % k, a, nr * k + 1] for a in range(k)]
        b.add(verts, faces, mat)

    # scalp shell: full at the back, hairline at the front
    rings = []
    for i in range(12):
        z = 4.98 + (6.42 - 4.98) * (i / 11)
        t = max(0.0, (z - 5.75) / (6.42 - 5.75))
        r = math.sqrt(max(0.02, 1 - t ** 2.4))
        rings.append([(x, y + 0.03, z) for x, y in superellipse(0.805 * r, 0.80 * r, 2.5, 32)])
    vs = [p for r in rings for p in r]
    fs = []
    for i in range(11):
        for a in range(32):
            q = [i * 32 + a, i * 32 + (a + 1) % 32, (i + 1) * 32 + (a + 1) % 32, (i + 1) * 32 + a]
            c = sum((Vector(vs[j]) for j in q), Vector()) / 4
            hairline = 6.10 if c.y < -0.42 else (5.62 if c.y < -0.12 else 5.0)
            if c.z > hairline:
                fs.append(q)
    fs.append([11 * 32 + a for a in range(32)])
    b.add(vs, fs, mat)

    # ---- front fringe, traced from the reference (x = screen right)
    lock([(.28, -.30, 6.46), (-.12, -.74, 6.42), (-.52, -.88, 6.15), (-.78, -.76, 5.76)], .235, .15)
    lock([(.26, -.42, 6.44), (.02, -.80, 6.32), (-.14, -.93, 6.06), (-.20, -.90, 5.78)], .175, .13)
    lock([(.10, -.45, 6.44), (-.22, -.84, 6.28), (-.42, -.95, 6.02), (-.50, -.90, 5.80)], .185, .13)
    lock([(.22, -.40, 6.46), (.44, -.80, 6.32), (.60, -.90, 6.10), (.62, -.86, 5.86)], .185, .13)
    lock([(.24, -.45, 6.42), (.34, -.84, 6.26), (.40, -.94, 6.10), (.36, -.93, 5.95)], .125, .10)
    lock([(.32, -.30, 6.46), (.66, -.64, 6.34), (.84, -.66, 6.08), (.86, -.60, 5.74)], .205, .14)
    # ---- crown sweep and big windswept tips on screen left
    lock([(.24, -.10, 6.40), (-.10, -.30, 6.64), (-.38, -.28, 6.68), (-.62, -.22, 6.87)], .200, .150)
    lock([(.10, -.24, 6.42), (-.36, -.44, 6.54), (-.74, -.42, 6.36), (-1.09, -.34, 6.42)], .215, .160)
    lock([(-.16, -.30, 6.34), (-.62, -.56, 6.30), (-.88, -.50, 6.08), (-1.10, -.44, 5.97)], .215, .150)
    lock([(-.46, -.24, 6.20), (-.82, -.42, 5.98), (-.92, -.40, 5.76), (-1.00, -.36, 5.62)], .180, .120)
    lock([(-.76, -.20, 5.98), (-.85, -.36, 5.72), (-.82, -.40, 5.50), (-.74, -.42, 5.26)], .150, .075)
    # ---- screen right side, flicking out
    lock([(-.16, -.16, 6.46), (.16, -.34, 6.66), (.52, -.34, 6.54), (.86, -.30, 6.24)], .235, .165)
    lock([(.36, -.10, 6.42), (.78, -.32, 6.34), (.95, -.34, 6.10), (1.12, -.30, 5.88)], .215, .145)
    lock([(.62, -.10, 6.16), (.88, -.30, 5.96), (.93, -.32, 5.74), (1.02, -.28, 5.60)], .180, .115)
    lock([(.76, -.20, 5.98), (.85, -.36, 5.72), (.82, -.40, 5.50), (.75, -.42, 5.28)], .150, .075)
    # ---- the loose curl on top
    lock([(.40, -.22, 6.44), (.53, -.26, 6.64), (.47, -.26, 6.82), (.29, -.24, 6.88)], .085, .065, up=(0, -1, 0))
    # ---- top/back volume
    lock([(-.10, .05, 6.40), (-.40, .10, 6.62), (-.70, .12, 6.50), (-.98, .10, 6.52)], .22, .16)
    lock([(.10, .10, 6.40), (.42, .14, 6.60), (.72, .14, 6.40), (.98, .10, 6.20)], .23, .16)
    lock([(.05, .10, 6.42), (-.02, .42, 6.56), (-.06, .72, 6.36), (-.10, 1.00, 6.24)], .24, .16)
    rng = random.Random(11)
    for z0, z1, count, off, w in ((6.34, 5.72, 7, 0.0, .22), (5.98, 5.32, 8, .5, .20), (5.62, 4.90, 7, 0.0, .17)):
        for i in range(count):
            a = math.radians(-8 + 196 * (i + .5 + off * .5) / (count + off * .5))
            ca, sa = math.cos(a), math.sin(a)
            j = rng.uniform(-.05, .05)
            r0 = .50 if z0 > 6.2 else .76
            lock([(ca * r0, .05 + sa * r0, z0), (ca * .82, .05 + sa * .84, (z0 * 2 + z1) / 3),
                  ((ca + j) * .88, .05 + sa * .90, (z0 + z1 * 2) / 3),
                  ((ca + j * 2) * 1.00, .05 + sa * .99, z1 + j)], w, .11, n=7)
    return b.obj("Zack_Hair", coll, S, weighted=False)


ARM_PIVOT = Vector((1.60, 0, 4.42))
ARM_TILT = math.radians(6.3)


def build_arm(m, coll, s, side):
    b = MB()
    xf = (Matrix.Translation(Vector((s * ARM_PIVOT.x, 0, ARM_PIVOT.z)))
          @ Matrix.Rotation(-s * ARM_TILT, 4, "Y"))
    # local space: pivot at origin, arm hangs down -Z
    w, d = 0.480, 0.50
    b.box((-w, -d, -1.50), (w, d, .27), lambda c: m["black"] if c.z > -0.58 else m["cyan"],
          r=0.10, seg=3, cuts=[((0, 0, -0.58), (0, 0, 1))], xf=xf)
    b.box((-w - .02, -d - .02, -1.76), (w + .02, d + .02, -1.47), m["black2"], r=0.07, seg=3, xf=xf)
    b.box((-w + .02, -d + .03, -2.10), (w - .02, d - .03, -1.70), m["skin"], r=0.10, seg=3, xf=xf)
    return b.obj(f"Zack_Arm_{side}", coll, S)


LEG_PIVOT = Vector((0.565, 0, 2.30))


def build_leg(m, coll, s, side):
    b = MB()

    def splay(v):  # legs drift outwards towards the feet
        v.x += (2.4 - v.z) * 0.062
        v.x *= s
        return v
    x0, x1, d = 0.03, 1.09, 0.53
    b.box((x0, -d, .74), (x1, d, 2.42), m["pants"], r=0.11, seg=3, xf=splay)
    # stacked cuff folds
    b.box((x0 - .015, -d - .03, .74), (x1 + .02, d + .03, .92), m["pants"], r=0.075, seg=3, xf=splay)
    b.box((x0 + .0, -d - .01, .60), (x1 + .01, d + .01, .79), m["pants2"], r=0.07, seg=3, xf=splay)
    # cargo pocket with flap on the outside
    b.box((x1 - .07, -.40, 1.40), (x1 + .085, .34, 1.98), m["pants"], r=0.045, seg=2, xf=splay)
    b.box((x1 - .07, -.43, 1.82), (x1 + .115, .37, 2.06), m["pants2"], r=0.045, seg=2, xf=splay)

    # sneaker, toe pointing -Y
    cx = 0.565 + 2.4 * 0.062
    def outline(z, grow=0.0, k=28):
        ring = []
        for x, y in superellipse(1, 1, 3.0, k, phase=math.pi / k):
            hw = 0.605 + grow - (0.05 * max(0, y))
            ring.append((s * (cx + x * hw), -0.33 + y * (0.90 + grow), z))
        return ring
    sole = [(0.0, -.02), (.03, .02), (.15, .025), (.20, .0), (.205, -.05)]
    b.loft([outline(z, g) for z, g in sole], m["cyan"])
    # upper: tall at the ankle, sloping to a rounded toe cap
    rings, k = [], 14
    for i in range(13):
        t = i / 12
        y = 0.55 - 1.74 * t
        if t < .42:
            h = .80
        else:
            u = (t - .42) / .58
            h = .80 - .37 * (u * u * (3 - 2 * u))
        end = min(1.0, (1 - t) / .20)
        h = .19 + (h - .19) * math.sqrt(max(0.0, 1 - (1 - end) ** 2))
        back = min(1.0, (t + .03) / .10)
        hw = (.585 - .03 * (1 - t)) * (1 - .40 * (1 - end) ** 2) * (1 - .12 * (1 - back) ** 2)
        ring = []
        for j in range(k + 1):
            a = math.pi * j / k
            c, sn = math.cos(a), math.sin(a)
            ring.append((s * (cx + math.copysign(abs(c) ** (2 / 3.4), c) * hw), y,
                         .16 + max(0.0, h - .16) * sn ** (2 / 3.4)))
        rings.append(ring)
    b.loft(rings, m["shoe"])

    def top_z(y):  # height of the upper on the centre line
        t = (0.55 - y) / 1.74
        u = max(0, (t - .42) / .58)
        return .80 - .37 * (u * u * (3 - 2 * u))
    # cyan tongue panel + laces following the slope
    ys = [-.50, -.60, -.70, -.80, -.90, -.98]
    tongue = []
    for i, y in enumerate(ys):
        z, hw = top_z(y), .30 - .05 * i / 5
        tongue.append([(s * (cx + x * hw), y, z + (.035 if yy > 0 else -.05)) for x, yy in
                       superellipse(1, 1, 4, 12, phase=math.pi / 12)])
    b.loft(tongue, m["cyan"])
    for i, y in enumerate((-.60, -.72, -.84, -.955)):
        z, hw = top_z(y) + .035, .355 - .035 * i
        b.tube([(s * (cx + q * hw), y, z - .055 * abs(q) ** 3) for q in (-1, -.8, -.4, 0, .4, .8, 1)],
               .040, m["cyan"], k=8)
    # cyan heel tab
    b.box((cx - .20, .50, .34), (cx + .20, .585, .74), m["cyan"], r=.03, seg=2,
          xf=lambda v: Vector((s * v.x, v.y, v.z)))
    return b.obj(f"Zack_Leg_{side}", coll, S)


# ================================================================ rig
def build_rig(coll):
    data = bpy.data.armatures.new("Zack_Rig")
    rig = bpy.data.objects.new("Zack_Rig", data)
    coll.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    bones = [("root", None, (0, 0, 0), (0, .7, 0)),
             ("pelvis", "root", (0, 0, 2.05), (0, 0, 2.42)),
             ("torso", "pelvis", (0, 0, 2.42), (0, 0, 4.50)),
             ("neck", "torso", (0, 0, 4.50), (0, 0, 4.72)),
             ("head", "neck", (0, 0, 4.72), (0, 0, 6.28))]
    tip = Vector((math.sin(ARM_TILT) * 2.1, 0, -math.cos(ARM_TILT) * 2.1))
    for side, s in (("L", 1), ("R", -1)):
        piv = Vector((s * ARM_PIVOT.x, 0, ARM_PIVOT.z))
        bones += [(f"shoulder_{side}", "torso", (s * .25, 0, 4.42), piv),
                  (f"arm_{side}", f"shoulder_{side}", piv, piv + Vector((s * tip.x, 0, tip.z))),
                  (f"leg_{side}", "pelvis", (s * LEG_PIVOT.x, 0, LEG_PIVOT.z), (s * .70, 0, .15))]
    for name, parent, h, t in bones:
        e = data.edit_bones.new(name)
        e.head, e.tail = Vector(h) * S, Vector(t) * S
        # local X = world X for every upright/hanging bone: +/-X rotation is always a forward/back swing
        e.align_roll(Vector((0, -1, 0)) if name != "root" else Vector((0, 0, 1)))
        if parent:
            e.parent = data.edit_bones[parent]
            e.use_connect = False
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in rig.pose.bones:
        pb.rotation_mode = "XYZ"
    data.display_type = "STICK"
    rig.show_in_front = True
    for cname, members in (("Core", ("root", "pelvis", "torso", "neck", "head")),
                           ("Limbs", [b[0] for b in bones[5:]])):
        bc = data.collections.new(cname)
        for n in members:
            bc.assign(data.bones[n])
    return rig


def bone_parent(ob, rig, bone):
    mw = ob.matrix_world.copy()
    ob.parent, ob.parent_type, ob.parent_bone = rig, "BONE", bone
    bpy.context.view_layer.update()
    ob.matrix_world = mw


# ================================================================ studio + renders
def studio(coll):
    sky = L.make_mat("Studio_Sky", "#8CCBF3", 0.95, 0.0)
    b = MB()
    prof = [(-9.0, 0.0), (2.2, 0.0)] + [(2.2 + 2 * math.sin(a), 2 - 2 * math.cos(a)) for a in
                                         (math.pi / 2 * i / 10 for i in range(1, 11))] + [(4.2, 12.0)]
    vs = [(x, y, z) for y, z in prof for x in (-14, 14)]
    b.add(vs, [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(prof) - 1)], sky)
    b.obj("Studio_Cyc", coll, weighted=False)
    L.add_light("Key", "AREA", coll, (-2.6, -4.2, 4.0), (0, 0, 1.1), 330, "#FFF1DC", 1.8)
    L.add_light("Fill", "AREA", coll, (3.6, -3.6, 1.9), (0, 0, 1.0), 105, "#DDEBFF", 3.0)
    L.add_light("Rim", "AREA", coll, (1.9, 2.6, 3.4), (0, 0, 1.4), 260, "#EAF5FF", 1.4)
    L.add_light("Backdrop", "AREA", coll, (0, 0.6, 6.5), (0, 4.4, 2.2), 420, "#FFFFFF", 5.0)
    w = L.sky_world("Studio_World", "#CFE8FA", "#9FD2F7", 0.45)
    bpy.context.scene.world = w
    cam = L.add_camera("Zack_Cam_Front", coll, (0, -9.2, 1.42), (0, 0, 0.955), 85)
    bpy.context.scene.camera = cam
    return cam


def render(path, w=900, h=1200, samples=24):
    sc = bpy.context.scene
    L.cycles_preview(sc, w, h, samples)
    sc.render.filepath = str(path)
    t = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"[zack] rendered {Path(path).name} in {time.time() - t:.1f}s")


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.name = "Zack_Master"
    sc.render.fps = 30
    zack = L.new_coll("Zack")
    stud = L.new_coll("Preview_Studio")

    m = materials()
    parts = {"torso": [build_torso(m, zack)], "neck": [build_neck(m, zack)],
             "head": [build_head(m, zack), build_hair(m, zack), build_glasses(m, zack)]}
    for side, s in (("L", 1), ("R", -1)):
        parts[f"arm_{side}"] = [build_arm(m, zack, s, side)]
        parts[f"leg_{side}"] = [build_leg(m, zack, s, side)]
    rig = build_rig(zack)
    for bone, obs in parts.items():
        for ob in obs:
            bone_parent(ob, rig, bone)
    zack["asset"] = "Channel 3 hero, 'In This Town'. Faces -Y, about 1.9 m tall."
    cam = studio(stud)
    set_zack_expression("deadpan")

    # keep the helper with the file so it survives the trip to Colab
    txt = bpy.data.texts.new("zack_utils.py")
    txt.write((HERE / "zack_utils.py").read_text(encoding="utf-8"))
    txt.use_fake_user = True

    meshes = [o for o in zack.objects if o.type == "MESH"]
    for o in meshes:
        print(f"[zack] {o.name:<14} {L.tri_count([o]):>6} tris -> bone {o.parent_bone}")
    print(f"[zack] TOTAL {L.tri_count(meshes)} tris")
    print("[zack] bones:", [(b.name, b.parent.name if b.parent else None) for b in rig.data.bones])
    zs = [(o.matrix_world @ v.co).z for o in meshes for v in o.data.vertices]
    print(f"[zack] height {min(zs):.3f} to {max(zs):.3f} m")

    (HERE / "previews").mkdir(exist_ok=True)
    L.cycles_preview(sc, 900, 1200)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT), compress=True)
    print("[zack] packed:", all(i.packed_file for i in bpy.data.images if i.source == "FILE"))

    if "--no-render" not in ARGS:
        render(HERE / "previews" / "zack_front_preview.png")
    if "--sheet" in ARGS:  # QA only, never saved into the master
        import os
        qa = Path(os.environ["TEMP"]) / "ch3qa"
        qa.mkdir(exist_ok=True)
        for deg in (45, 100, 180):
            rig.rotation_euler.z = math.radians(deg)
            render(qa / f"turn_{deg}.png", 450, 600, 16)
        rig.rotation_euler.z = 0
        from zack_utils import pose_zack
        for b, r in (("arm_L", (-75, 0, 0)), ("arm_R", (35, 0, 0)), ("leg_L", (28, 0, 0)), ("leg_R", (-28, 0, 0)),
                     ("head", (0, 22, 0)), ("torso", (4, 0, 0))):
            pose_zack(rig, b, r)
        rig.rotation_euler.z = math.radians(-30)
        render(qa / "pose.png", 450, 600, 16)
        for pb in rig.pose.bones:
            pb.rotation_euler = (0, 0, 0)
        rig.rotation_euler.z = 0
        cam.location, cam.data.lens = (0, -5.0, 1.62), 125
        L.look_at(cam, (0, 0, 1.58))
        for n in EXPRESSIONS:
            set_zack_expression(n)
            render(qa / f"expr_{n}.png", 400, 400, 16)


main()
