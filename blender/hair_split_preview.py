"""Blender preview renders for hair_split (shadows off, textured, ortho)."""
import math

import bpy
from mathutils import Vector

VIEWS = {  # name: (azimuth deg from -Y front toward +X, elevation deg)
    "front": (0, 5), "front35": (35, 8), "side": (90, 5), "back": (180, 5), "top": (0, 80), "back34": (145, 20),
    "under": (0, -60),
}
CENTER, SCALE = (0, 0, 0.38), 0.30


def setup(res):
    scn = bpy.context.scene
    scn.render.engine = "BLENDER_EEVEE"
    scn.render.resolution_x = scn.render.resolution_y = res
    scn.world = bpy.data.worlds.new("w")
    scn.world.color = (0.55, 0.55, 0.55)
    scn.view_settings.view_transform = "Standard"
    for i, rot in enumerate([(0.9, 0.2, 0.6), (0.9, 0.2, 3.6)]):
        sun = bpy.data.objects.new(f"sun{i}", bpy.data.lights.new(f"sun{i}", "SUN"))
        sun.data.energy, sun.data.use_shadow = 2.0, False
        sun.rotation_euler = rot
        scn.collection.objects.link(sun)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scn.collection.objects.link(cam)
    cam.data.type = "ORTHO"
    scn.camera = cam
    return cam


def shoot(cam, path, view, center=CENTER, scale=SCALE):
    az, el = VIEWS[view]
    a, e = math.radians(az), math.radians(el)
    d = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
    cam.location = Vector(center) + d * 3
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    cam.data.ortho_scale = scale
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


def render_set(prefix, r, views=("front", "front35", "side", "back", "top", "back34"), res=600, skin_views=("front", "side", "back34", "under")):
    """Writes <prefix>-<view>.png and <prefix>-skin-<view>.png (Hair hidden)."""
    cam = setup(res)
    for v in views:
        shoot(cam, f"{prefix}-{v}.png", v)
    r["hair"].hide_render = True
    for v in skin_views:
        shoot(cam, f"{prefix}-skin-{v}.png", v)
    r["hair"].hide_render = False
    for o in bpy.data.objects:
        if o.type == "MESH" and o.name not in ("Head", "Hair"):
            o.hide_render = True
