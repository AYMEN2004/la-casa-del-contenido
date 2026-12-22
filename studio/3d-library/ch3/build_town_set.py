"""Channel 3 master set: builds in_this_town_master.blend + previews/town_with_zack_preview.png.

Assembles CLAUDE-3D's modular town_parts.py + ch3_lib.py + ch3_textures.py and appends Zack
standing at the center of the golden cobblestone plaza facing the 9:16 vertical Short camera.
Includes switchable Lighting_SunnyTown (default) and Lighting_MoodyWorld (night twist) collections.
"""
import math
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
OUT = HERE / "in_this_town_master.blend"
ZACK_BLEND = HERE / "zack_hero_master.blend"
PREVIEW_OUT = HERE / "previews" / "town_with_zack_preview.png"

try:
    import bpy
except ImportError:
    bpy = None

if bpy is None:
    import ch3_textures
    if not (HERE / "textures" / "town_cobble.png").exists():
        ch3_textures.make_town_textures()
    sys.exit(
        subprocess.call(
            [
                BLENDER,
                "--background",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "--python",
                str(Path(__file__).resolve()),
                "--",
                *sys.argv[1:],
            ]
        )
    )

from mathutils import Vector

import ch3_lib as L
from ch3_lib import MB
import town_parts as TP

TEX = HERE / "textures"
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def load_img(name, colorspace="sRGB"):
    im = bpy.data.images.load(str(TEX / name))
    im.colorspace_settings.name = colorspace
    im.use_fake_user = True
    return im


def make_textured_mat(name, img_name, *, tint=None, rough=0.65, spec=0.3, height_img=None, bump_str=0.22):
    mat = L.make_mat(name, tint or "#FFFFFF", rough=rough, spec=spec)
    nt = mat.node_tree
    bsdf = L.bsdf_of(mat)
    img_n = L.image_node(mat, load_img(img_name), (-520, 260))
    if tint:
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 0.85
        mix.inputs[7].default_value = L.lin(tint)
        mix.location = (-240, 260)
        nt.links.new(img_n.outputs["Color"], mix.inputs[6])
        nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    else:
        nt.links.new(img_n.outputs["Color"], bsdf.inputs["Base Color"])
    if height_img:
        h_n = L.image_node(mat, load_img(height_img, colorspace="Non-Color"), (-520, -60))
        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = bump_str
        bump.inputs["Distance"].default_value = 0.04
        bump.location = (-220, -60)
        nt.links.new(h_n.outputs["Color"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def build_materials():
    m = {
        # Architectural trim & base
        "cream": L.make_mat("Town_Cream", "#FBF7EC", rough=0.58),
        "white": L.make_mat("Town_White", "#FFFFFF", rough=0.52),
        "stone": L.make_mat("Town_Stone", "#C7C3BA", rough=0.78),
        "curb": L.make_mat("Town_Curb", "#D8D2C5", rough=0.76),
        "wood": L.make_mat("Town_Wood", "#8A5635", rough=0.68),
        "wood2": L.make_mat("Town_WoodDark", "#6B3F25", rough=0.70),
        "brass": L.make_mat("Town_Brass", "#E5B443", rough=0.30, metallic=0.85),
        "iron": L.make_mat("Town_Iron", "#242B35", rough=0.45, metallic=0.65),
        "ink": L.make_mat("Town_Ink", "#1A202C", rough=0.40),
        "cord": L.make_mat("Town_Cord", "#3A4252", rough=0.75),
        "glass": L.make_mat("Town_Glass", "#8AC6E8", rough=0.14, spec=0.7),
        "glass_lit": L.make_mat("Town_GlassLit", "#FFF2B2", rough=0.18, emit="#FFE89C", emit_strength=0.65),
        "lamp": L.make_mat("Town_LampGlass", "#FFF6C8", rough=0.2, emit="#FFE58A", emit_strength=1.1),
        "planter": L.make_mat("Town_Planter", "#B86E42", rough=0.72),
        "soil": L.make_mat("Town_Soil", "#5C402E", rough=0.90),
        "trunk": L.make_mat("Town_Trunk", "#7D4E32", rough=0.80),
        "leaf": L.make_mat("Town_Leaf1", "#5BB85D", rough=0.68),
        "leaf2": L.make_mat("Town_Leaf2", "#47A24C", rough=0.70),
        "cloud": L.make_mat("Town_Cloud", "#FFFFFF", rough=0.90, emit="#FFFFFF", emit_strength=0.22),
        "chimney": L.make_mat("Town_Chimney", "#B8B0A6", rough=0.82),
        "brick": L.make_mat("Town_Brick", "#C96A52", rough=0.80),
        # Pennant & awning vibrant palette
        "red": L.make_mat("Town_Red", "#E84B4B", rough=0.52),
        "orange": L.make_mat("Town_Orange", "#F38A2E", rough=0.52),
        "yellow": L.make_mat("Town_Yellow", "#F7C948", rough=0.52),
        "green": L.make_mat("Town_Green", "#49BE78", rough=0.52),
        "blue": L.make_mat("Town_Blue", "#3E9CE8", rough=0.52),
        "purple": L.make_mat("Town_Purple", "#9863E6", rough=0.52),
        # Pastel house facades (matching zack_reference.jpg & Ref 2!)
        "wall_yellow": L.make_mat("Wall_Yellow", "#F6D98B", rough=0.65),
        "wall_mint": L.make_mat("Wall_Mint", "#9ADBB6", rough=0.65),
        "wall_coral": L.make_mat("Wall_Coral", "#F2A592", rough=0.65),
        "wall_blue": L.make_mat("Wall_Blue", "#9BC9EE", rough=0.65),
        "wall_cream": L.make_mat("Wall_Cream", "#F7EBD2", rough=0.65),
        "wall_peach": L.make_mat("Wall_Peach", "#F4C29B", rough=0.65),
        # Clocktower
        "tower": L.make_mat("Tower_Yellow", "#F4CE6A", rough=0.62),
        "tower_trim": L.make_mat("Tower_Trim", "#FBF5E4", rough=0.56),
        "tower_brick": L.make_mat("Tower_Brick", "#DEB155", rough=0.74),
        "clock": make_textured_mat("Tower_ClockFace", "town_clock_face.png", rough=0.45, spec=0.2),
        # Roof shingles & Cobblestone plaza
        "roof_gold": make_textured_mat("Roof_Gold", "town_roof_tiles.png", tint="#E3A842", rough=0.62),
        "roof_coral": make_textured_mat("Roof_Coral", "town_roof_tiles.png", tint="#D97352", rough=0.62),
        "roof_mint": make_textured_mat("Roof_Mint", "town_roof_tiles.png", tint="#5C9D78", rough=0.62),
        "roof_slate": make_textured_mat("Roof_Slate", "town_roof_tiles.png", tint="#5A7EA3", rough=0.62),
        "cobble": make_textured_mat(
            "Town_Cobble",
            "town_cobble.png",
            rough=0.72,
            spec=0.28,
            height_img="town_cobble_height.png",
            bump_str=0.25,
        ),
    }
    return m


def build_ground(coll, m):
    b = MB()
    # Wide golden cobblestone plaza street (UV tiled cleanly every 3.2m)
    b.box(
        (-18.0, -14.0, -0.25),
        (18.0, 26.0, 0.0),
        m["cobble"],
        r=0.0,
        uv=lambda co, n: (co.x / 3.2, co.y / 3.2),
        smooth=False,
    )
    # Raised sidewalks along left and right rows of buildings
    for sx in (-1, 1):
        x0, x1 = (3.4, 14.0) if sx > 0 else (-14.0, -3.4)
        b.box((x0, -12.0, 0.0), (x1, 22.0, 0.14), m["curb"], r=0.03, seg=1)
    # Rear cross-walk curb around the clocktower square
    b.box((-14.0, 12.6, 0.0), (14.0, 24.0, 0.14), m["curb"], r=0.03, seg=1)
    return b.obj("Town_Plaza_Ground", coll, weighted=False)


def place(ob, x, y, z=0.0, deg=0.0):
    ob.location = (x, y, z)
    ob.rotation_euler = (0.0, 0.0, math.radians(deg))
    return ob


def build_town():
    t0 = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    m = build_materials()

    town_coll = L.new_coll("Town_Square")
    props_coll = L.new_coll("Town_Props", town_coll)
    sky_coll = L.new_coll("Town_Clouds", town_coll)

    build_ground(town_coll, m)

    # Left street row (facing +X toward the plaza -> deg = +90)
    left_specs = [
        ("House_L1", 1.2, "wall_yellow", "roof_coral", "gable", 3.9, 4.1, 1.8, "orange", 11),
        ("House_L2", 5.5, "wall_mint", "roof_mint", "side", 4.1, 4.4, 1.6, None, 12),
        ("House_L3", 9.8, "wall_coral", "roof_coral", "gable", 3.8, 3.9, 1.9, "red", 13),
    ]
    for name, y, wall, rmat, style, w, h, rise, shop, seed in left_specs:
        ob = TP.house(name, town_coll, m, wall, rmat, style=style, w=w, d=3.8, h=h, rise=rise, shop=shop, chim=(-1.1, 1.8), seed=seed)
        place(ob, -4.6, y, 0.14, deg=90)

    # Right street row (facing -X toward the plaza -> deg = -90)
    right_specs = [
        ("House_R1", 1.2, "wall_blue", "roof_slate", "gable", 3.9, 4.2, 1.8, "blue", 21),
        ("House_R2", 5.5, "wall_peach", "roof_coral", "side", 4.1, 4.0, 1.7, "green", 22),
        ("House_R3", 9.8, "wall_cream", "roof_gold", "gable", 3.8, 4.3, 1.8, None, 23),
    ]
    for name, y, wall, rmat, style, w, h, rise, shop, seed in right_specs:
        ob = TP.house(name, town_coll, m, wall, rmat, style=style, w=w, d=3.8, h=h, rise=rise, shop=shop, chim=(1.0, 1.7), seed=seed)
        place(ob, 4.6, y, 0.14, deg=-90)

    # Background buildings framing the clocktower (facing -Y -> deg = 0)
    bg_l = TP.house("House_BG_L", town_coll, m, "wall_coral", "roof_coral", style="gable", w=3.8, d=3.6, h=3.9, rise=1.7, seed=31)
    place(bg_l, -2.5, 14.2, 0.14, deg=0)
    bg_r = TP.house("House_BG_R", town_coll, m, "wall_yellow", "roof_coral", style="gable", w=3.9, d=3.6, h=4.1, rise=1.8, shop="orange", seed=32)
    place(bg_r, 3.2, 14.0, 0.14, deg=0)

    # Iconic Yellow Clocktower (slightly off-center right, full golden spire framed cleanly in 9:16!)
    tower = TP.clocktower(town_coll, m, scale=0.66)
    place(tower, 1.85, 13.8, 0.14, deg=-10)

    # Stylized trees & streetlamps lining the sidewalks
    for idx, (x, y, h) in enumerate([(-3.9, -0.9, 2.8), (3.9, -0.8, 2.9), (-3.9, 7.6, 3.1), (3.9, 7.8, 2.8)]):
        t = TP.tree(f"Town_Tree_{idx+1}", props_coll, m, h=h, seed=40 + idx)
        place(t, x, y, 0.14)
    for idx, (x, y) in enumerate([(-3.55, 3.3), (3.55, 3.4), (-3.55, 11.4), (3.55, 11.4)]):
        lamp = TP.streetlamp(f"Town_Lamp_{idx+1}", props_coll, m)
        place(lamp, x, y, 0.14)

    # Colorful overhead pennant flag strings crisscrossing the street
    TP.bunting("Bunting_1", props_coll, m, (-4.5, 2.8, 4.4), (4.5, 4.0, 4.5), sag=0.75, size=0.34, seed=1)
    TP.bunting("Bunting_2", props_coll, m, (-4.5, 6.8, 4.6), (4.5, 5.9, 4.4), sag=0.70, size=0.34, seed=4)
    TP.bunting("Bunting_3", props_coll, m, (-4.5, 9.6, 4.4), (4.5, 10.6, 4.6), sag=0.72, size=0.34, seed=7)

    # Puffy blocky white clouds in the sunny blue sky
    TP.cloud("Cloud_L", sky_coll, m, (-5.5, 21.0, 10.5), 4.6, seed=1)
    TP.cloud("Cloud_R", sky_coll, m, (5.8, 22.0, 11.2), 5.0, seed=2)
    TP.cloud("Cloud_Mid", sky_coll, m, (0.2, 26.0, 13.0), 4.2, seed=3)

    # --- Switchable Lighting Collections ---
    # 1. Sunny Town (Default — matches zack_reference.jpg & Ref 2!)
    sunny_world = L.sky_world("World_SunnyTown", "#BCE4FF", "#4DA3F5", strength=1.05, low=-0.02, high=0.55)
    moody_world = L.sky_world("World_MoodyWorld", "#14224A", "#060823", strength=0.65, low=-0.05, high=0.50)
    scene.world = sunny_world

    sunny_coll = L.new_coll("Lighting_SunnyTown")
    L.add_light("Sunny_SunKey", "SUN", sunny_coll, (8.0, -10.0, 14.0), target=(0.0, 2.0, 1.0), energy=3.4, color="#FFF6E2", angle=0.06)
    L.add_light("Sunny_BounceFill", "AREA", sunny_coll, (-4.5, -5.0, 3.2), target=(0.0, 0.0, 1.1), energy=85, color="#D8EEFF", size=4.5)
    L.add_light("Sunny_WarmGroundBounce", "AREA", sunny_coll, (0.0, -3.2, 0.8), target=(0.0, 0.0, 1.1), energy=32, color="#FFE3A8", size=3.5)

    # 2. Moody World (Disabled by default — toggle ON for dark/superpower/sad twist episodes!)
    moody_coll = L.new_coll("Lighting_MoodyWorld")
    L.add_light("Moody_MoonKey", "SUN", moody_coll, (-6.0, -8.0, 12.0), target=(0.0, 1.0, 1.0), energy=1.1, color="#8CB8FF", angle=0.08)
    L.add_light("Moody_CyanRim", "AREA", moody_coll, (2.8, 1.8, 2.4), target=(0.0, 0.0, 1.1), energy=95, color="#26C6FF", size=1.8)
    L.add_light("Moody_AmberFill", "AREA", moody_coll, (-2.5, -2.5, 2.0), target=(0.0, 0.0, 1.1), energy=38, color="#FF9E44", size=2.0)
    moody_coll.hide_viewport = True
    moody_coll.hide_render = True

    # Append Zack Hero Collection from zack_hero_master.blend
    if ZACK_BLEND.exists():
        with bpy.data.libraries.load(str(ZACK_BLEND), link=False) as (data_from, data_to):
            if "Zack" in data_from.collections:
                data_to.collections = ["Zack"]
        for c in data_to.collections:
            if c is not None:
                scene.collection.children.link(c)
        # Ensure Zack stands cleanly at plaza center (0, 0, 0)
        rig = bpy.data.objects.get("Zack_Rig")
        if rig is not None:
            rig.location = (0.0, 0.0, 0.0)
            rig.rotation_euler = (0.0, 0.0, 0.0)

    # 9:16 Vertical Shorts Camera framing Zack cleanly in the sunny town square with full clocktower spire
    cam_coll = L.new_coll("Cameras")
    cam = L.add_camera("Cam_Short_Vertical", cam_coll, loc=(0.0, -4.55, 1.22), target=(0.0, 1.5, 1.58), lens=34.0)
    scene.camera = cam

    # Pack all textures so the .blend transfers cleanly to Google Colab NVIDIA GPU
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT))
    print(f"SAVED: {OUT} | tris={L.tri_count(bpy.data.objects)} | elapsed={time.time()-t0:.1f}s")

    if "--no-render" not in ARGS:
        PREVIEW_OUT.parent.mkdir(parents=True, exist_ok=True)
        L.cycles_preview(scene, 720, 1280, samples=20)
        scene.render.filepath = str(PREVIEW_OUT)
        t1 = time.time()
        bpy.ops.render.render(write_still=True)
        print(f"RENDERED: {PREVIEW_OUT} in {time.time()-t1:.1f}s")


if __name__ == "__main__":
    build_town()
