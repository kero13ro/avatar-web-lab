"""用程式建出風格化半身角色（大眼、柔膚、鮑伯頭、尖耳），輸出 .blend 與 web/avatar.glb。

執行：blender -b -P blender/build_avatar.py [-- --preview]
也可貼進 blender-mcp 的 execute_code。座標：臉朝 -Y，頭半徑 ≈ 1。
"""
import math
import sys
from pathlib import Path

import bmesh
import bpy

ROOT = Path(__file__).resolve().parent.parent
bpy.ops.wm.read_factory_settings(use_empty=True)


def mat(name, color, rough=0.5, sss=0.0, emit=0.0):
    m = bpy.data.materials.new(name)
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Subsurface Weight"].default_value = sss  # glTF 不帶 SSS，web 端靠打光補
    if emit:
        p.inputs["Emission Color"].default_value = (*color, 1)
        p.inputs["Emission Strength"].default_value = emit
    return m


SKIN = mat("Skin", (0.95, 0.58, 0.50), 0.55, sss=0.3)
HAIR = mat("Hair", (0.16, 0.07, 0.05), 0.35)
EYE_WHITE = mat("EyeWhite", (0.95, 0.94, 0.92), 0.2)
IRIS = mat("Iris", (0.22, 0.09, 0.05), 0.15)
LASH = mat("Lash", (0.12, 0.04, 0.03), 0.6)
SHINE = mat("Shine", (1, 1, 1), 0.1, emit=2.0)
MOUTH = mat("Mouth", (0.35, 0.08, 0.08), 0.6)
SWEATER = mat("Sweater", (0.82, 0.84, 0.86), 0.95)


def finish(obj, material, subdiv=2, parent=None):
    obj.data.materials.append(material)
    obj.data.shade_smooth()
    if subdiv:
        obj.modifiers.new("Subsurf", "SUBSURF").levels = subdiv
    if parent:
        obj.parent = parent
    return obj


def sphere(name, r, loc, scale=(1, 1, 1), material=SKIN, parent=None, seg=24):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=seg // 2, radius=r, location=loc)
    o = bpy.context.object
    o.name, o.scale = name, scale
    return finish(o, material, parent=parent)


def edit(obj, fn):
    """fn(bm) 直接改 mesh（物件本地座標）。"""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    fn(bm)
    bm.to_mesh(obj.data)
    bm.free()


def trim(obj, pred):
    edit(obj, lambda bm: bmesh.ops.delete(bm, geom=[v for v in bm.verts if pred(v.co)], context="VERTS"))


# --- 頭：下半部收窄成小下巴 ---
head = sphere("Head", 1, (0, 0, 0), (1, 0.95, 1.05), seg=48)


def taper_chin(bm):
    for v in bm.verts:
        if v.co.z < 0:
            f = 1 - 0.22 * (-v.co.z) ** 1.5
            v.co.x *= f
            v.co.y *= f


edit(head, taper_chin)

sphere("Nose", 0.05, (0, -0.89, -0.25), (1, 0.8, 1), parent=head)
sphere("Mouth", 0.08, (0, -0.77, -0.5), (1.3, 0.3, 0.4), MOUTH, parent=head)

# --- 眼睛：每隻眼一個 empty 定方向，子物件用本地座標 ---
for side in (1, -1):
    pivot = bpy.data.objects.new(f"Eye.{'R' if side > 0 else 'L'}", None)
    bpy.context.collection.objects.link(pivot)
    pivot.location = (0.36 * side, -0.80, 0.02)
    pivot.rotation_euler.z = 0.3 * side
    pivot.parent = head
    sphere("EyeWhite", 0.28, (0, 0, 0), (1, 0.45, 1.15), EYE_WHITE, pivot)
    sphere("Iris", 0.17, (0, -0.07, -0.02), (1, 0.4, 1.15), IRIS, pivot)
    sphere("Shine", 0.045, (-0.05 * side, -0.14, 0.07), (1, 0.4, 1), SHINE, pivot, seg=12)
    # 上睫毛：半圈 torus
    bpy.ops.mesh.primitive_torus_add(major_radius=0.29, minor_radius=0.03, major_segments=32, minor_segments=8)
    lash = bpy.context.object
    lash.name = "Lash"
    trim(lash, lambda c: c.y < 0.02)
    lash.rotation_euler.x = math.pi / 2
    lash.location = (0, -0.02, 0)
    lash.scale = (1.05, 1.15, 0.5)
    finish(lash, LASH, 1, pivot)

# --- 尖耳 ---
for side in (1, -1):
    bpy.ops.mesh.primitive_cone_add(vertices=16, radius1=0.18, depth=0.6)
    ear = bpy.context.object
    ear.name = "Ear"
    a = math.radians(70) * side
    ear.rotation_euler.y = a
    ear.location = (side * 0.85 + 0.3 * math.sin(a), 0.05, 0.3 * math.cos(a) - 0.05)
    ear.scale = (1, 0.4, 1)
    finish(ear, SKIN, parent=head)

# --- 頭髮：外殼球挖出臉 → 鮑伯頭 + 齊瀏海 ---
bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=32, radius=1.08)
hair = bpy.context.object
hair.name = "Hair"
hair.scale = (1.02, 0.97, 1.05)
trim(hair, lambda c: c.z < -0.8 or (c.y < -0.3 and abs(c.x) < 0.78 and c.z < 0.4))
hair.modifiers.new("Solid", "SOLIDIFY").thickness = 0.06
finish(hair, HAIR, parent=head)

# --- 脖子 + 寬鬆毛衣 ---
bpy.ops.mesh.primitive_cylinder_add(radius=0.28, depth=0.7, location=(0, 0.05, -1.25))
finish(bpy.context.object, SKIN, 1).name = "Neck"
body = sphere("Sweater", 1, (0, 0.05, -2.45), (1.45, 0.85, 1.05), SWEATER, seg=32)
trim(body, lambda c: c.z < -0.3)
bpy.ops.mesh.primitive_torus_add(major_radius=0.62, minor_radius=0.16, location=(0, 0.05, -1.5))
finish(bpy.context.object, SWEATER).name = "Collar"

# --- 輸出 ---
bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / "blender/avatar.blend"))
bpy.ops.export_scene.gltf(filepath=str(ROOT / "web/avatar.glb"), export_format="GLB", export_apply=True)
assert (ROOT / "web/avatar.glb").stat().st_size > 10_000

if "--preview" in sys.argv:  # 快速看造型，不必開 Blender UI
    scn = bpy.context.scene
    scn.render.engine = "BLENDER_EEVEE"
    scn.render.resolution_x, scn.render.resolution_y = 600, 750
    scn.world = bpy.data.worlds.new("W")
    scn.world.color = (0.05, 0.08, 0.09)
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    scn.collection.objects.link(cam)
    cam.location, cam.rotation_euler = (0, -7, -0.4), (math.radians(90), 0, 0)
    scn.camera = cam
    for name, loc, energy in (("Key", (-3, -4, 3), 800), ("Rim", (3, 4, 2), 600), ("Fill", (4, -4, -1), 200)):
        light = bpy.data.objects.new(name, bpy.data.lights.new(name, "AREA"))
        light.data.energy, light.data.size = energy, 3
        light.location = loc
        light.rotation_euler = (0, 0, 0)
        con = light.constraints.new("TRACK_TO")
        con.target = head
        scn.collection.objects.link(light)
    scn.render.filepath = str(ROOT / "blender/preview.png")
    bpy.ops.render.render(write_still=True)
