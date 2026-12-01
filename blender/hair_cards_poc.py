"""Bangs hair-card proof of concept: add a few floating, tapered strips over the forehead.

blender -b -P blender/hair_cards_poc.py -- web/models/v2-face.glb web/models/v2-hair-poc.glb [preview-prefix]
Cards are placed by raycasting the head shell, so the layout follows the measured surface.
Run `python3 gen3d.py --tame web/models/v2-hair-poc.glb` afterwards (re-export resets the material defaults).
"""
import math
import sys

import bmesh
import bpy
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1 :]
src, dst = args[0], args[1]
preview = args[2] if len(args) > 2 else None

# Layout (world metres, Z-up, face toward -Y); eye z=1.495 from CALIB["v2"]
HAIR_RGB = (0.040, 0.027, 0.021)  # dark-lock colour from the hair texture (the plain mean is skin-contaminated)
XS = [-0.075, -0.05, -0.025, 0.0, 0.025, 0.05, 0.075]  # card centres
Z_TOP, Z_TIP = 1.635, 1.548  # root (inside bangs) and default tip height
TIP_JITTER = [0.0, 0.012, 0.004, 0.016, 0.002, 0.010, 0.0]  # tips hang lower on some cards
WIDTH = 0.034  # root width (> spacing, so neighbours overlap into a fringe)
STANDOFF0, STANDOFF1 = -0.012, 0.012  # root buried in the shell (hides the top edge), tip curls away from the face
ROWS = 8

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
body = bpy.data.objects["char1"]
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
M, Minv = body.matrix_world, body.matrix_world.inverted()
deps = bpy.context.evaluated_depsgraph_get()


def surface_y(x, z):
    """Front-most shell y at (x, z): ray from in front of the face toward +Y."""
    hit, loc, *_ = body.ray_cast(Minv @ Vector((x, -1.0, z)), Minv.to_3x3() @ Vector((0, 1, 0)))
    return (M @ loc).y if hit else None


bm = bmesh.new()
skipped = 0
for ci, cx in enumerate(XS):
    z_tip = Z_TIP - TIP_JITTER[ci]
    rows = []
    for r in range(ROWS + 1):
        t = r / ROWS
        z = Z_TOP + (z_tip - Z_TOP) * t
        x_c = cx * (1 - 0.15 * t)  # tips lean slightly toward the centre line
        w = WIDTH * (1 - t ** 1.5) * 0.5 + 0.0008  # tapers to a point
        ys = [surface_y(x_c + sx * w, z) for sx in (-1, 1)]
        if None in ys:
            rows = None
            break
        off = STANDOFF0 + (STANDOFF1 - STANDOFF0) * t ** 1.5
        rows.append([bm.verts.new((x_c + sx * w, y - off, z)) for sx, y in zip((-1, 1), ys)])
    if rows is None:
        skipped += 1
        continue
    for a, b in zip(rows, rows[1:]):
        bm.faces.new((a[0], a[1], b[1], b[0]))
bm.normal_update()
mesh = bpy.data.meshes.new("HairCards")
bm.to_mesh(mesh)
bm.free()
for p in mesh.polygons:
    p.use_smooth = True
cards = bpy.data.objects.new("HairCards", mesh)  # never named "Head": the viewer frames on that mesh
bpy.context.scene.collection.objects.link(cards)
print("cards", len(XS) - skipped, "skipped", skipped, "verts", len(mesh.vertices))

mat = bpy.data.materials.new("HairCards")
mat.use_nodes = True
bsdf = mat.node_tree.nodes["Principled BSDF"]
bsdf.inputs["Base Color"].default_value = (*HAIR_RGB, 1)
bsdf.inputs["Roughness"].default_value = 0.7
bsdf.inputs["Metallic"].default_value = 0.0
mat.use_backface_culling = False
mesh.materials.append(mat)

# Rigid bind to the Head bone; names come from the actual armature
head_bone = "Head"
assert head_bone in arm.data.bones, [b.name for b in arm.data.bones]
cards.vertex_groups.new(name=head_bone).add(range(len(mesh.vertices)), 1.0, "REPLACE")
cards.parent = arm
cards.matrix_parent_inverse = arm.matrix_world.inverted()
cards.modifiers.new("Armature", "ARMATURE").object = arm

for kb in body.data.shape_keys.key_blocks:  # glTF writes current values as mesh.weights
    kb.value = 0
bpy.ops.export_scene.gltf(filepath=dst, export_format="GLB", export_morph=True, export_skins=True)
print("exported", dst)

if preview:
    import os
    scn = bpy.context.scene
    scn.render.engine = "BLENDER_EEVEE"
    scn.render.resolution_x = scn.render.resolution_y = 500
    scn.world = bpy.data.worlds.new("w")
    scn.world.color = (0.6, 0.6, 0.6)
    sun = bpy.data.objects.new("s", bpy.data.lights.new("s", "SUN"))
    sun.data.use_shadow = False  # grainy self-shadow noise looks like a broken model
    sun.data.energy = 3
    sun.rotation_euler = (math.radians(55), 0, math.radians(-25))
    scn.collection.objects.link(sun)
    cam = bpy.data.objects.new("c", bpy.data.cameras.new("c"))
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 0.42
    scn.collection.objects.link(cam)
    scn.camera = cam
    cz = 1.52
    for tag, hide, yaw in (("cards-front", False, 0), ("cards-yaw35", False, 35), ("nocards-front", True, 0)):
        cards.hide_render = hide
        a = math.radians(yaw)
        cam.location = (math.sin(a) * -2 * -1, -2 * math.cos(a), cz)
        cam.rotation_euler = (math.pi / 2, 0, a)
        scn.render.filepath = f"{preview}-{tag}.png"
        bpy.ops.render.render(write_still=True)
