"""Shared Blender mesh/material helpers for the Channel 3 master assets.

Used by build_zack_rig.py and build_town_set.py (Blender 5.3, runs headless).
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector


# ---------------------------------------------------------------- colour / materials
def lin(hex_color):
    """sRGB hex -> linear RGBA for shader inputs."""
    h = hex_color.lstrip("#")
    out = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return (*out, 1.0)


def bsdf_of(mat):
    return next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


def make_mat(name, color, rough=0.55, spec=0.4, metallic=0.0, emit=None, emit_strength=0.0):
    mat = bpy.data.materials.new(name)
    b = bsdf_of(mat)
    b.inputs["Base Color"].default_value = lin(color)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Specular IOR Level"].default_value = spec
    b.inputs["Metallic"].default_value = metallic
    if emit:
        b.inputs["Emission Color"].default_value = lin(emit)
        b.inputs["Emission Strength"].default_value = emit_strength
    mat.diffuse_color = lin(color)  # Workbench viewport colour
    return mat


def image_node(mat, image, location=(-500, 200), interpolation="Linear", extension="REPEAT"):
    n = mat.node_tree.nodes.new("ShaderNodeTexImage")
    n.image = image
    n.interpolation = interpolation
    n.extension = extension
    n.location = location
    return n


# ---------------------------------------------------------------- mesh builder
class MB:
    """Accumulates primitives into one mesh with several material slots."""

    def __init__(self):
        self.v, self.f, self.m, self.uv, self.smooth = [], [], [], [], []
        self.mats = []

    def slot(self, mat):
        if mat not in self.mats:
            self.mats.append(mat)
        return self.mats.index(mat)

    def add(self, verts, faces, mat, xf=None, uv=None, smooth=True):
        """mat: material or fn(center)->material. uv: fn(co, normal)->(u, v). xf: Matrix or fn."""
        verts = [Vector(v) for v in verts]
        raw = verts
        if xf is not None:
            verts = [xf(v.copy()) if callable(xf) else xf @ v for v in verts]
        base = len(self.v)
        self.v += verts
        for f in faces:
            c = sum((raw[i] for i in f), Vector()) / len(f)
            a, b, d = raw[f[0]], raw[f[1]], raw[f[2]]
            n = (b - a).cross(d - a)
            n = n.normalized() if n.length > 1e-12 else Vector((0, 0, 1))
            self.f.append([base + i for i in f])
            self.m.append(self.slot(mat(c) if callable(mat) else mat))
            self.uv.append([uv(raw[i], n) for i in f] if uv else [(0.0, 0.0)] * len(f))
            self.smooth.append(smooth)

    def add_bm(self, bm, mat, **kw):
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.verts.index_update()
        self.add([v.co.copy() for v in bm.verts], [[v.index for v in f.verts] for f in bm.faces], mat, **kw)
        bm.free()

    # -- primitives
    def box(self, lo, hi, mat, r=0.05, seg=2, cuts=(), **kw):
        """Bevelled axis-aligned box. cuts: [(co, normal)] extra edge loops for clean material splits."""
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        lo, hi = Vector(lo), Vector(hi)
        size, mid = hi - lo, (hi + lo) / 2
        for v in bm.verts:
            v.co = Vector((v.co.x * size.x, v.co.y * size.y, v.co.z * size.z)) + mid
        if r > 0:
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=min(r, min(size) * 0.48), segments=seg,
                            profile=0.5, affect="EDGES", clamp_overlap=True)
        for co, no in cuts:
            bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
                                   plane_co=co, plane_no=no, dist=1e-5)
        self.add_bm(bm, mat, **kw)

    def prism(self, poly, y0, y1, mat, r=0.0, seg=2, **kw):
        """Polygon given in XZ, extruded along Y."""
        bm = bmesh.new()
        a = [bm.verts.new((x, y0, z)) for x, z in poly]
        b = [bm.verts.new((x, y1, z)) for x, z in poly]
        bm.faces.new(a)
        bm.faces.new(b[::-1])
        n = len(poly)
        for i in range(n):
            bm.faces.new((a[i], b[i], b[(i + 1) % n], a[(i + 1) % n]))
        if r > 0:
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=r, segments=seg, profile=0.5,
                            affect="EDGES", clamp_overlap=True)
        self.add_bm(bm, mat, **kw)

    def loft(self, rings, mat, closed=False, cap=True, **kw):
        """rings: list of equal-length point loops. closed: last ring joins the first."""
        k = len(rings[0])
        verts = [p for ring in rings for p in ring]
        faces = []
        nr = len(rings)
        for i in range(nr if closed else nr - 1):
            j = (i + 1) % nr
            for a in range(k):
                b = (a + 1) % k
                faces.append([i * k + a, i * k + b, j * k + b, j * k + a])
        if cap and not closed:
            for ri, ring in ((0, rings[0]), (nr - 1, rings[-1])):
                c = sum((Vector(p) for p in ring), Vector()) / k
                ci = len(verts)
                verts.append(c)
                for a in range(k):
                    faces.append([ri * k + a, ci, ri * k + (a + 1) % k])
        bm = bmesh.new()
        bv = [bm.verts.new(p) for p in verts]
        for f in faces:
            bm.faces.new([bv[i] for i in f])
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
        self.add_bm(bm, mat, **kw)

    def tube(self, pts, radius, mat, k=8, closed=False, ry=None, **kw):
        """Sweep an ellipse along points. radius: float or fn(t)."""
        pts = [Vector(p) for p in pts]
        n = len(pts)
        rings, prev = [], None
        for i, p in enumerate(pts):
            if closed:
                t = pts[(i + 1) % n] - pts[i - 1]
            else:
                t = pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]
            t.normalize()
            ref = prev if prev is not None else (Vector((0, 0, 1)) if abs(t.z) < 0.9 else Vector((0, 1, 0)))
            u = (ref - t * ref.dot(t)).normalized()
            prev = u
            w = t.cross(u)
            r = radius(i / max(1, n - 1)) if callable(radius) else radius
            r2 = ry if ry is not None else r
            rings.append([p + u * math.cos(a) * r2 + w * math.sin(a) * r
                          for a in (2 * math.pi * j / k for j in range(k))])
        self.loft(rings, mat, closed=closed, **kw)

    def cyl(self, p0, p1, r0, mat, r1=None, k=12, **kw):
        r1 = r0 if r1 is None else r1
        self.tube([p0, p1], lambda t: r0 + (r1 - r0) * t, mat, k=k, **kw)

    def ball(self, c, r, mat, sub=2, **kw):
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=1.0)
        r = Vector(r) if hasattr(r, "__len__") else Vector((r, r, r))
        c = Vector(c)
        for v in bm.verts:
            v.co = Vector((v.co.x * r.x, v.co.y * r.y, v.co.z * r.z)) + c
        self.add_bm(bm, mat, **kw)

    # -- output
    def mesh(self, name, scale=1.0):
        me = bpy.data.meshes.new(name)
        me.from_pydata([v * scale for v in self.v], [], self.f)
        for m in self.mats:
            me.materials.append(m)
        me.polygons.foreach_set("material_index", self.m)
        me.polygons.foreach_set("use_smooth", self.smooth)
        layer = me.uv_layers.new(name="UVMap")
        layer.data.foreach_set("uv", [c for face in self.uv for co in face for c in co])
        me.validate()
        me.update()
        return me

    def obj(self, name, coll, scale=1.0, weighted=True):
        ob = bpy.data.objects.new(name, self.mesh(name, scale))
        coll.objects.link(ob)
        if weighted:
            add_weighted_normals(ob)
        return ob


def add_weighted_normals(ob):
    """Keeps big flat faces flat while the bevels shade round."""
    m = ob.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
    m.keep_sharp = True
    m.weight = 100


def superellipse(rx, ry, n, k, phase=0.0):
    out = []
    for j in range(k):
        a = 2 * math.pi * j / k + phase
        c, s = math.cos(a), math.sin(a)
        out.append((math.copysign(abs(c) ** (2 / n), c) * rx, math.copysign(abs(s) ** (2 / n), s) * ry))
    return out


def catmull(pts, n):
    """n+1 samples of a Catmull-Rom spline through pts."""
    pts = [Vector(p) for p in pts]
    ext = [pts[0] * 2 - pts[1]] + pts + [pts[-1] * 2 - pts[-2]]
    segs = len(pts) - 1
    out = []
    for i in range(n + 1):
        x = i / n * segs
        s = min(int(x), segs - 1)
        t = x - s
        a, b, c, d = ext[s:s + 4]
        out.append(0.5 * ((2 * b) + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t
                          + (3 * b - a - 3 * c + d) * t ** 3))
    return out


# ---------------------------------------------------------------- scene helpers
def new_coll(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or bpy.context.scene.collection).children.link(c)
    return c


def look_at(ob, target):
    ob.rotation_euler = (Vector(target) - ob.location).to_track_quat("-Z", "Y").to_euler()


def add_light(name, kind, coll, loc, target=None, energy=100, color="#FFFFFF", size=1.0, angle=0.05):
    d = bpy.data.lights.new(name, kind)
    d.energy = energy
    d.color = lin(color)[:3]
    if kind == "AREA":
        d.size = size
    elif kind == "SUN":
        d.angle = angle
    else:
        d.shadow_soft_size = size
    ob = bpy.data.objects.new(name, d)
    ob.location = loc
    coll.objects.link(ob)
    if target is not None:
        look_at(ob, target)
    return ob


def add_camera(name, coll, loc, target, lens):
    d = bpy.data.cameras.new(name)
    d.lens = lens
    d.sensor_width = 36
    d.clip_end = 500
    ob = bpy.data.objects.new(name, d)
    ob.location = loc
    coll.objects.link(ob)
    look_at(ob, target)
    return ob


def sky_world(name, horizon, zenith, strength=1.0, low=-0.05, high=0.6):
    w = bpy.data.worlds.new(name)
    w.use_fake_user = True
    nt = w.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    bg.inputs["Strength"].default_value = strength
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = low
    mr.inputs["From Max"].default_value = high
    ramp.color_ramp.elements[0].color = lin(horizon)
    ramp.color_ramp.elements[1].color = lin(zenith)
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    nt.links.new(mr.outputs["Result"], ramp.inputs[0])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    return w


def cycles_preview(scene, w, h, samples=24):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 4
    scene.cycles.transparent_max_bounces = 8
    scene.render.resolution_x, scene.render.resolution_y = w, h
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"  # keeps the locked hex colours true
    scene.view_settings.look = "None"


def tri_count(objects):
    """Evaluated triangles, counting every instance."""
    dg = bpy.context.evaluated_depsgraph_get()
    total = 0
    for ob in objects:
        if ob.type == "MESH":
            me = ob.evaluated_get(dg).data
            total += sum(len(p.vertices) - 2 for p in me.polygons)
    return total
