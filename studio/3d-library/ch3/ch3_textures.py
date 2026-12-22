"""Pillow texture generator for Channel 3 (runs in the Studio venv, not inside Blender).

Face art is drawn in Zack's design units (1 unit = 100 px of the reference photo):
x is screen-right from the face centre, z is height above the ground.
"""
import math
import random
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

TEX = Path(__file__).resolve().parent / "textures"
SIZE, SS = 1024, 4
FACE_X0, FACE_Z1, FACE_SPAN = -0.8, 6.25, 1.6  # must match face_uv() in build_zack_rig.py

SKIN, INK, BROW, MOUTH = "#EFC4A4", "#1E1A1D", "#241F22", "#3B2623"
WHITE, TONGUE, INSIDE = "#FFFFFF", "#D9685F", "#4A1F22"


class Face:
    def __init__(self):
        self.im = Image.new("RGB", (SIZE * SS, SIZE * SS), SKIN)
        self.d = ImageDraw.Draw(self.im)
        self.k = SIZE * SS / FACE_SPAN

    def p(self, x, z):
        return ((x - FACE_X0) * self.k, (FACE_Z1 - z) * self.k)

    def oval(self, x, z, rx, rz, fill):
        a, b = self.p(x - rx, z + rz), self.p(x + rx, z - rz)
        self.d.ellipse([*a, *b], fill=fill)

    def poly(self, pts, fill):
        self.d.polygon([self.p(*q) for q in pts], fill=fill)

    def line(self, pts, w, fill):
        """Round-capped polyline."""
        q = [self.p(*a) for a in pts]
        r = w * self.k / 2
        self.d.line(q, fill=fill, width=round(2 * r), joint="curve")
        for x, y in q:
            self.d.ellipse([x - r, y - r, x + r, y + r], fill=fill)

    def curve(self, a, b, c, w, fill, n=40):
        """Quadratic bezier stroke."""
        self.line([tuple((1 - t) ** 2 * a[i] + 2 * t * (1 - t) * b[i] + t * t * c[i] for i in (0, 1))
                   for t in (j / n for j in range(n + 1))], w, fill)

    # -- shared features
    def bandage(self):
        cx, cz, ang = 0.545, 5.12, math.radians(24)

        def rot(u, v):
            return cx + u * math.cos(ang) - v * math.sin(ang), cz + u * math.sin(ang) + v * math.cos(ang)

        def pill(hw, hh, fill):
            self.line([rot(-hw + hh, 0), rot(hw - hh, 0)], 2 * hh, fill)

        pill(0.182, 0.081, "#D9B79F")
        pill(0.172, 0.071, "#F7ECE0")
        self.poly([rot(-0.062, -0.071), rot(0.062, -0.071), rot(0.062, 0.071), rot(-0.062, 0.071)], "#E9D6C4")
        for u in (-0.03, 0.03):
            for v in (-0.03, 0.03):
                x, z = rot(u, v)
                self.oval(x, z, 0.0085, 0.0085, "#CDB29C")

    def brow(self, side, inner, outer, w=0.066, mid=0.012):
        m = ((inner[0] + outer[0]) / 2, (inner[1] + outer[1]) / 2 + mid * 2)
        self.curve((side * inner[0], inner[1]), (side * m[0], m[1]), (side * outer[0], outer[1]), w, BROW)

    def lid_eye(self, x, z=5.50, rx=0.066, rz=0.118, lid=0.055, tilt=0.0, look=0.0):
        """Dark eye cut flat by a heavy upper lid. tilt > 0 raises the screen-right end."""
        lz = z + lid
        self.oval(x + look, z, rx, rz, INK)
        self.oval(x + look - 0.022, z + 0.012, 0.017, 0.022, WHITE)
        self.poly([(x - 0.17, lz - tilt), (x + 0.17, lz + tilt), (x + 0.17, lz + 0.14 + tilt),
                   (x - 0.17, lz + 0.14 - tilt)], SKIN)
        self.line([(x - 0.115, lz - tilt * 0.7), (x + 0.115, lz + tilt * 0.7)], 0.030, INK)

    def wide_eye(self, x, z=5.49, rx=0.135, rz=0.165, pupil=0.042, look=(0, 0)):
        self.oval(x, z, rx + 0.02, rz + 0.02, INK)
        self.oval(x, z, rx, rz, WHITE)
        self.oval(x + look[0], z + look[1], pupil, pupil * 1.15, INK)
        self.oval(x + look[0] - pupil * .35, z + look[1] + pupil * .4, pupil * .3, pupil * .3, WHITE)

    def drop(self, x, z, r, fill="#7CCBF2", edge="#3E9FD6"):
        for s, c in ((r + 0.012, edge), (r, fill)):
            self.oval(x, z, s, s, c)
            self.poly([(x - s * .93, z + s * .35), (x + s * .93, z + s * .35), (x, z + s * 2.5)], c)
        self.oval(x - r * .35, z + r * .1, r * .22, r * .3, WHITE)

    def teeth_mouth(self, pts_top, pts_bot, bars=5):
        """Clenched-teeth mouth between two edges."""
        self.poly(pts_top + pts_bot[::-1], WHITE)
        n = len(pts_top) - 1
        for i in range(1, bars):
            t = i / bars * n
            a, f = int(t), t - int(t)
            top = [pts_top[a][j] * (1 - f) + pts_top[min(a + 1, n)][j] * f for j in (0, 1)]
            bot = [pts_bot[a][j] * (1 - f) + pts_bot[min(a + 1, n)][j] * f for j in (0, 1)]
            self.line([top, bot], 0.012, MOUTH)
        mid = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(pts_top, pts_bot)]
        self.line(mid, 0.013, MOUTH)
        self.line(pts_top + pts_bot[::-1] + [pts_top[0]], 0.030, MOUTH)

    def save(self, name):
        self.im.resize((SIZE, SIZE), Image.LANCZOS).save(TEX / name, optimize=True)


EX = 0.245  # eye spacing from centre, measured from the reference


def face_deadpan(f):
    for s in (-1, 1):
        f.lid_eye(s * EX)
        f.brow(s, (0.135, 5.775), (0.40, 5.765))
    f.curve((-0.165, 5.030), (0, 5.050), (0.165, 5.030), 0.032, MOUTH)


def face_shocked(f):
    for s in (-1, 1):
        f.wide_eye(s * EX, pupil=0.040)
        f.brow(s, (0.13, 5.83), (0.40, 5.80), mid=0.05)
    f.oval(0, 4.985, 0.125, 0.150, MOUTH)
    f.oval(0, 4.985, 0.098, 0.123, INSIDE)
    f.oval(0, 4.915, 0.070, 0.045, TONGUE)


def face_smirk(f):
    f.lid_eye(-EX, look=0.025)
    f.lid_eye(EX, lid=0.045, look=0.025)
    f.brow(-1, (0.135, 5.745), (0.40, 5.760))
    f.brow(1, (0.135, 5.79), (0.41, 5.845), mid=0.035)
    f.curve((-0.15, 5.005), (0.08, 4.965), (0.225, 5.115), 0.034, MOUTH)
    f.curve((0.195, 5.140), (0.235, 5.125), (0.252, 5.090), 0.024, MOUTH)


def face_sad(f):
    for s in (-1, 1):
        f.oval(s * EX, 5.475, 0.088, 0.120, INK)
        f.oval(s * EX - 0.028, 5.520, 0.030, 0.036, WHITE)
        f.oval(s * EX + 0.030, 5.430, 0.016, 0.018, WHITE)
        # upper lid droops towards the outside
        f.poly([(s * 0.10, 5.66), (s * 0.40, 5.66), (s * 0.40, 5.525), (s * 0.10, 5.605)], SKIN)
        f.line([(s * 0.135, 5.592), (s * 0.355, 5.533)], 0.028, INK)
        f.brow(s, (0.125, 5.845), (0.39, 5.735), mid=0.0)
    f.curve((-0.145, 4.965), (0, 5.095), (0.145, 4.965), 0.034, MOUTH)
    f.curve((-0.05, 4.915), (0, 4.93), (0.05, 4.915), 0.018, "#C98F74")
    f.drop(-0.30, 5.225, 0.040)


def face_cringe(f):
    # one eye squeezed shut, the other side-eyeing, clenched wobbly grimace, sweat
    f.line([(-0.345, 5.575), (-0.165, 5.495), (-0.345, 5.415)], 0.036, INK)
    f.oval(EX, 5.49, 0.128, 0.112, INK)
    f.oval(EX, 5.49, 0.108, 0.092, WHITE)
    f.oval(EX + 0.055, 5.485, 0.038, 0.044, INK)
    f.poly([(0.09, 5.70), (0.40, 5.70), (0.40, 5.555), (0.09, 5.535)], SKIN)
    f.line([(0.125, 5.535), (0.365, 5.553)], 0.028, INK)
    f.brow(-1, (0.12, 5.715), (0.385, 5.775), mid=0.0)
    f.brow(1, (0.13, 5.80), (0.40, 5.795), mid=0.045)
    top = [(-0.225, 5.065), (-0.11, 5.095), (0.0, 5.062), (0.11, 5.092), (0.225, 5.050)]
    bot = [(-0.215, 4.930), (-0.11, 4.960), (0.0, 4.927), (0.11, 4.957), (0.215, 4.920)]
    f.teeth_mouth(top, bot, bars=6)
    f.drop(-0.525, 5.10, 0.045)


def face_scared(f):
    # cold tint creeping down the forehead
    tint = Image.new("L", f.im.size, 0)
    td = ImageDraw.Draw(tint)
    y0, y1 = f.p(0, 6.25)[1], f.p(0, 5.62)[1]
    for y in range(int(y1)):
        td.line([(0, y), (f.im.width, y)], fill=int(165 * min(1, max(0, (y1 - y) / (y1 - y0) * 1.5))))
    f.im.paste(Image.new("RGB", f.im.size, "#9DB4D6"), (0, 0), tint)
    f.d = ImageDraw.Draw(f.im)
    for s in (-1, 1):
        f.wide_eye(s * EX, pupil=0.026, rx=0.140, rz=0.155, look=(-s * 0.02, -0.01))
        f.brow(s, (0.115, 5.860), (0.385, 5.735), mid=0.0)
    n = 24
    top = [(-0.19 + 0.38 * i / n, 5.045 + 0.018 * math.sin(i / n * math.pi * 6)
            - 0.09 * (2 * i / n - 1) ** 2) for i in range(n + 1)]
    bot = [(-0.19 + 0.38 * i / n, 4.900 + 0.018 * math.sin(i / n * math.pi * 6 + 0.6)
            - 0.02 * (2 * i / n - 1) ** 2) for i in range(n + 1)]
    f.teeth_mouth(top, bot, bars=6)
    f.drop(-0.515, 5.175, 0.040)
    f.drop(-0.435, 4.945, 0.030)


def face_angry(f):
    for s in (-1, 1):
        x = s * EX
        f.oval(x, 5.475, 0.074, 0.112, INK)
        f.oval(x - 0.022, 5.470, 0.018, 0.022, WHITE)
        f.poly([(s * 0.08, 5.70), (s * 0.40, 5.70), (s * 0.40, 5.595), (s * 0.08, 5.470)], SKIN)
        f.line([(s * 0.125, 5.487), (s * 0.360, 5.580)], 0.036, INK)
        f.brow(s, (0.085, 5.660), (0.395, 5.815), w=0.078, mid=0.0)
    f.line([(-0.022, 5.665), (-0.018, 5.605)], 0.014, "#C98F74")
    f.line([(0.022, 5.665), (0.018, 5.605)], 0.014, "#C98F74")
    top = [(-0.20, 4.985), (-0.10, 5.060), (0.0, 5.080), (0.10, 5.060), (0.20, 4.985)]
    bot = [(-0.20, 4.915), (-0.10, 4.945), (0.0, 4.955), (0.10, 4.945), (0.20, 4.915)]
    f.teeth_mouth(top, bot, bars=6)


FACES = {n: globals()[f"face_{n}"] for n in
         ("deadpan", "shocked", "smirk", "sad", "cringe", "scared", "angry")}


def chest_emblem():
    n = SIZE * SS
    mask = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(mask)

    def disc(cx, cy, r, v):
        d.ellipse([(cx - r) * n, (cy - r) * n, (cx + r) * n, (cy + r) * n], fill=v)

    disc(0.43, 0.56, 0.36, 255)
    disc(0.565, 0.455, 0.305, 0)
    cx, cy, R = 0.715, 0.285, 0.205
    pts = []
    for i in range(400):  # concave 4-point spark (astroid)
        a = 2 * math.pi * i / 400
        c, s = math.cos(a), math.sin(a)
        pts.append(((cx + math.copysign(abs(c) ** 3.4, c) * R) * n,
                    (cy + math.copysign(abs(s) ** 3.4, s) * R * 1.12) * n))
    d.polygon(pts, fill=255)
    im = Image.new("RGBA", (SIZE, SIZE), (247, 248, 250, 0))
    im.putalpha(mask.resize((SIZE, SIZE), Image.LANCZOS))
    im.save(TEX / "zack_chest_emblem.png", optimize=True)


def hoodie_front():
    """Torso colour-block, projected straight through in XZ. Matches torso_uv() in build_zack_rig.py."""
    n = SIZE * SS
    x0, z1, span = -1.2, 4.75, 2.4
    im = Image.new("RGB", (n, n), "#17181C")
    d = ImageDraw.Draw(im)

    def p(x, z):
        return ((x - x0) / span * n, (z1 - z) / span * n)

    for s in (-1, 1):
        poly = [(s * 1.3, 3.98), (s * 1.12, 3.97), (s * 0.54, 3.62), (s * 0.54, 3.18),
                (s * 0.80, 2.74), (s * 0.80, 2.2), (s * 1.3, 2.2)]
        q = [p(*a) for a in poly]
        d.polygon(q, fill="#1DB5E4")
        d.line(q[:6], fill="#0C0D10", width=int(0.018 / span * n), joint="curve")
    im.resize((SIZE, SIZE), Image.LANCZOS).save(TEX / "zack_hoodie.png", optimize=True)


# ---------------------------------------------------------------- town
def cobblestone(size=2048, cols=9, rows=15):
    """Seamless golden cobbles (4 m tile) plus matching height map for bump."""
    rng = random.Random(7)
    col = Image.new("RGB", (size, size), "#B98A48")
    hgt = Image.new("L", (size, size), 40)
    dc, dh = ImageDraw.Draw(col), ImageDraw.Draw(hgt)
    base = ["#E9C46A", "#E4BB62", "#EDCB78", "#DDB05A", "#D4A359", "#F0D084", "#E2B45E"]
    rh, gap = size / rows, size * 0.0042
    for r in range(rows):
        w = [rng.uniform(0.78, 1.22) for _ in range(cols)]
        k = size / sum(w)
        x = rng.uniform(0, size / cols)
        for wi in w:
            cw = wi * k
            c = tuple(int(base_c[i:i + 2], 16) for base_c in (rng.choice(base),) for i in (1, 3, 5))
            j = rng.uniform(0.95, 1.04)
            c = tuple(min(255, int(v * j)) for v in c)
            pts = []
            n, hx, hy = 48, cw / 2 - gap, rh / 2 - gap
            wob = [rng.uniform(-1, 1) * size * 0.0018 for _ in range(4)]
            for i in range(n):
                a = 2 * math.pi * i / n
                ca, sa = math.cos(a), math.sin(a)
                e = 2 / 5.0
                o = wob[0] * math.cos(2 * a) + wob[1] * math.sin(3 * a) + wob[2] * math.cos(3 * a)
                pts.append((x + cw / 2 + math.copysign(abs(ca) ** e, ca) * (hx + o),
                            (r + .5) * rh + math.copysign(abs(sa) ** e, sa) * (hy + o)))
            tone = rng.randint(196, 240)
            cx, cy = x + cw / 2, (r + .5) * rh
            for ox in (-size, 0, size):
                for oy in (-size, 0, size):
                    q = [(px + ox, py + oy) for px, py in pts]
                    if max(a[0] for a in q) < 0 or min(a[0] for a in q) > size \
                            or max(a[1] for a in q) < 0 or min(a[1] for a in q) > size:
                        continue
                    dc.polygon(q, fill=tuple(int(v * 0.90) for v in c))
                    inner = [((a - cx - ox) * .93 + cx + ox, (b - cy - oy) * .90 + cy + oy - size * .001)
                             for a, b in q]
                    dc.polygon(inner, fill=c)
                    dh.polygon(q, fill=tone)
            x += cw
    # blur with wrap-around so the tile stays seamless
    pad = 64
    big = Image.new("L", (size + 2 * pad, size + 2 * pad))
    for ox in (-size, 0, size):
        for oy in (-size, 0, size):
            big.paste(hgt, (pad + ox, pad + oy))
    hgt = big.filter(ImageFilter.GaussianBlur(size / 340)).crop((pad, pad, pad + size, pad + size))
    noise = Image.effect_noise((size // 4, size // 4), 14).resize((size, size), Image.BICUBIC)
    n3 = Image.merge("RGB", [noise] * 3)
    col = Image.blend(col, ImageChops.overlay(col, n3), 0.35)
    col.save(TEX / "town_cobble.png", optimize=True)
    hgt.save(TEX / "town_cobble_height.png", optimize=True)


def roof_tiles(size=1024, cols=8, rows=8):
    """Seamless near-white shingle map, multiplied by each roof's paint colour."""
    rng = random.Random(3)
    im = Image.new("L", (size, size), 120)
    d = ImageDraw.Draw(im)
    cw, rh = size / cols, size / rows
    for r in range(-1, rows + 1):
        rr = r % rows
        rng.seed(rr * 91 + 5)
        tones = [rng.randint(212, 250) for _ in range(cols)]
        for c in range(-1, cols + 1):
            x = (c + (0.5 if rr % 2 else 0)) * cw
            y = r * rh
            d.rounded_rectangle([x + 3, y - rh * .2, x + cw - 3, y + rh - 5], radius=int(cw * .22),
                                fill=tones[c % cols])
            d.line([(x + cw * .16, y + rh - 8), (x + cw * .84, y + rh - 8)], fill=tones[c % cols] - 28, width=6)
    im.save(TEX / "town_roof_tiles.png", optimize=True)


def clock_face():
    n = SIZE * SS
    im = Image.new("RGB", (n, n), "#FFFDF4")
    d = ImageDraw.Draw(im)
    c = n / 2

    def ray(ang, r0, r1, w, fill):
        a = math.radians(ang - 90)
        d.line([(c + math.cos(a) * r0 * n, c + math.sin(a) * r0 * n),
                (c + math.cos(a) * r1 * n, c + math.sin(a) * r1 * n)], fill=fill, width=int(w * n))

    for i in range(60):
        big = i % 5 == 0
        ray(i * 6, 0.385 if big else 0.425, 0.455, 0.026 if big else 0.008, "#2A2D3A")
    im.resize((SIZE, SIZE), Image.LANCZOS).save(TEX / "town_clock_face.png", optimize=True)


def make_zack_textures():
    TEX.mkdir(exist_ok=True)
    for name, draw in FACES.items():
        f = Face()
        draw(f)
        f.bandage()
        f.save(f"face_{name}.png")
    chest_emblem()
    hoodie_front()


def make_town_textures():
    TEX.mkdir(exist_ok=True)
    cobblestone()
    roof_tiles()
    clock_face()
