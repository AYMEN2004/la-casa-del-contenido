"""Zack helpers for Channel 3 episodes. Works in Blender 5.3 locally and on Colab.

    from zack_utils import append_zack, set_zack_expression, pose_zack
    rig = append_zack("zack_hero_master.blend")
    set_zack_expression("shocked", frame=24)     # keyed, holds until the next key
    pose_zack(rig, "arm_L", (-60, 0, 0), frame=24)

Bones use XYZ Euler rotation. Zack faces -Y, so *_L is +X (screen right).
"""
import math

import bpy

EXPRESSIONS = ("deadpan", "shocked", "smirk", "sad", "cringe", "scared", "angry")
HEAD = "Zack_Head"
RIG = "Zack_Rig"


def _hold_keys(id_data, data_path):
    """Make every key on data_path CONSTANT so faces snap instead of blending."""
    ad = id_data.animation_data
    if not (ad and ad.action):
        return
    for layer in ad.action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for fc in bag.fcurves:
                    if fc.data_path == data_path:
                        for k in fc.keyframe_points:
                            k.interpolation = "CONSTANT"


def set_zack_expression(expr_name, frame=None, head=None):
    """Switch Zack's face. Pass frame= to keyframe the switch."""
    name = expr_name.lower().removeprefix("face_").removesuffix(".png")
    if name not in EXPRESSIONS:
        raise ValueError(f"Unknown expression {expr_name!r}. Use one of {EXPRESSIONS}")
    head = head or bpy.data.objects[HEAD]
    head["expression"] = EXPRESSIONS.index(name)
    head.update_tag()
    if frame is not None:
        head.keyframe_insert('["expression"]', frame=frame)
        _hold_keys(head, '["expression"]')
    # Workbench texture view shows the material's active image node
    nt = head.data.materials[0].node_tree
    nt.nodes.active = nt.nodes[f"face_{name}"]
    return name


def pose_zack(rig, bone, degrees, frame=None):
    """Rotate one bone (local XYZ, degrees) and optionally keyframe it."""
    pb = rig.pose.bones[bone]
    pb.rotation_euler = [math.radians(d) for d in degrees]
    if frame is not None:
        pb.keyframe_insert("rotation_euler", frame=frame)
    return pb


def append_zack(blend_path, collection=None):
    """Append the full Zack collection (meshes + rig + packed faces). Returns the rig object."""
    with bpy.data.libraries.load(str(blend_path), link=False) as (src, dst):
        dst.collections = ["Zack"]
    (collection or bpy.context.scene.collection).children.link(dst.collections[0])
    return next(o for o in dst.collections[0].objects if o.type == "ARMATURE")
