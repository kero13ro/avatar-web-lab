"""Measure the fused hair shell on v2-face.glb and fit a skull ellipsoid (free, no generation).

blender -b -P blender/hair_measure.py -- web/models/v2-face.glb 完成檔/v2-hair-measure.png [out.json]
Hair/skin split by texture luminance is used for measurement only, never to edit the mesh.
"""
import json
import math
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1 :]
src, png = args[0], args[1]
out_json = args[2] if len(args) > 2 else None
EYE_Z, MOUTH_Z, FRONT_Y = 1.495, 1.417, -0.08  # CALIB["v2"]

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
body = bpy.data.objects["char1"]
arm = bpy.data.objects["Armature"]
M = body.matrix_world
me = body.data
hi = body.vertex_groups["Head"].index
hw = np.zeros(len(me.vertices))
for v in me.vertices:
    for g in v.groups:
        if g.group == hi:
            hw[v.index] = g.weight
co = np.array([tuple(M @ v.co) for v in me.vertices])
head = (hw > 0.3) & (co[:, 2] > 1.28)
R = {}

# --- texture-based hair / skin classification (measurement only) ---
img = next(m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].links[0].from_node.image
           for m in me.materials[:1])
W, H = img.size
px = np.array(img.pixels[:], dtype=np.float32).reshape(H, W, 4)[:, :, :3]
uv = me.uv_layers.active.data
loops = np.array([l.vertex_index for l in me.loops])
uvs = np.array([tuple(u.uv) for u in uv])
vcol = np.zeros((len(me.vertices), 3))
cnt = np.zeros(len(me.vertices))
ix = np.clip((uvs[:, 0] * (W - 1)).astype(int), 0, W - 1)
iy = np.clip((uvs[:, 1] * (H - 1)).astype(int), 0, H - 1)  # glTF import already flips v
np.add.at(vcol, loops, px[iy, ix])
np.add.at(cnt, loops, 1)
vcol /= np.maximum(cnt, 1)[:, None]
lum = vcol @ np.array([0.2126, 0.7152, 0.0722])
ed = np.array([(e.vertices[0], e.vertices[1]) for e in me.edges])
deg = np.bincount(np.r_[ed[:, 0], ed[:, 1]], minlength=len(me.vertices)) + 1
for _ in range(12):  # neighbour averaging removes texture speckle
    acc = lum.copy()
    np.add.at(acc, ed[:, 0], lum[ed[:, 1]])
    np.add.at(acc, ed[:, 1], lum[ed[:, 0]])
    lum = acc / deg
head_idx = np.where(head)[0]
# skin is bright and warm; hair is darker. Split at the midpoint of the 15/85 percentiles.
lo, hi_ = np.percentile(lum[head_idx], [15, 85])
thr = (lo + hi_) / 2
is_hair = (lum < thr) & head
R["lum_thr"] = round(float(thr), 3)
R["hair_mean_rgb_linear"] = [round(float(x), 4) for x in vcol[is_hair].mean(0)]
R["head_verts"] = int(head.sum())
R["hair_verts"] = int(is_hair.sum())

# --- hair outer extents relative to head centre axis ---
hb = arm.data.bones["Head"].head_local
cx, cy = 0.0, float(hb[1]) + 0.0
hp = co[head]
R["head_bbox"] = {"x": [round(float(hp[:, 0].min()), 3), round(float(hp[:, 0].max()), 3)],
                  "y": [round(float(hp[:, 1].min()), 3), round(float(hp[:, 1].max()), 3)],
                  "z": [round(float(hp[:, 2].min()), 3), round(float(hp[:, 2].max()), 3)]}
top = float(hp[:, 2].max())
hair_pts = co[is_hair]
hair_band = hair_pts[hair_pts[:, 2] > EYE_Z - 0.02]
R["hair_bbox"] = {"x": [round(float(hair_band[:, 0].min()), 3), round(float(hair_band[:, 0].max()), 3)],
                  "y": [round(float(hair_band[:, 1].min()), 3), round(float(hair_band[:, 1].max()), 3)],
                  "z_top": round(float(hair_band[:, 2].max()), 3)}

# Skin-only anchors: face front depth at brow/cheek, cheek half-width
skin = head & ~is_hair
sp = co[skin]
face = sp[(sp[:, 1] < FRONT_Y) & (abs(sp[:, 0]) < 0.06) & (sp[:, 2] > MOUTH_Z - 0.03) & (sp[:, 2] < EYE_Z + 0.04)]
front_y = float(face[:, 1].min())

# Skull ellipsoid from skin anchors (estimate, not ground truth):
# - half-width a: face/cheek skin half-width (hair covers the real skull sides)
# - z range: chin to (hair top - forehead hair thickness); front y: face skin; back y: hair back - side thickness
chin_z = float(sp[:, 2][(abs(sp[:, 0]) < 0.01) & (sp[:, 1] < 0)].min())
cheek_s = sp[(sp[:, 2] > 1.40) & (sp[:, 2] < 1.48) & (sp[:, 1] < -0.05)]
a = float(np.abs(cheek_s[:, 0]).max())
crown = float(np.percentile(hair_band[:, 2], 99.5))  # ignore the ahoge tuft
HAIR_T_TOP = 0.04
skull_top = crown - HAIR_T_TOP
cz = (chin_z + skull_top) / 2
c_ = (skull_top - chin_z) / 2
y_back_hair = float(np.percentile(hair_band[:, 1], 99.5))
back_y = y_back_hair - (a_side := float(np.abs(hair_band[:, 0]).max()) - a) * 0.9
cyc = (front_y + back_y) / 2
b = (back_y - front_y) / 2
ell = dict(center=[0.0, round(cyc, 4), round(cz, 4)], radii=[round(a, 4), round(b, 4), round(c_, 4)])
R["skull_ellipsoid"] = ell
R["anchors"] = dict(face_front_y=round(front_y, 3), cheek_half_width_skin=round(a, 3),
                    chin_z=round(chin_z, 3), crown_z=round(crown, 3), hair_top_with_ahoge=round(top, 3),
                    hair_back_y=round(y_back_hair, 3), assumed_hair_thickness_top=HAIR_T_TOP)

# Hair thickness = distance from hair surface vertices to the ellipsoid surface (radial, normalised)
def shell_gap(p):
    q = (p - np.array([0, cyc, cz])) / np.array([a, b, c_])
    r = np.linalg.norm(q, axis=1)
    d = np.array([a, b, c_])
    # radial gap along the line from centre, in metres
    u = (p - np.array([0, cyc, cz]))
    ln = np.linalg.norm(u, axis=1)
    return ln - ln / np.maximum(r, 1e-6)

gap = shell_gap(hair_pts[hair_pts[:, 2] > EYE_Z + 0.02])
R["hair_gap_m"] = {"p10": round(float(np.percentile(gap, 10)), 3), "median": round(float(np.median(gap)), 3),
                   "p90": round(float(np.percentile(gap, 90)), 3), "max": round(float(gap.max()), 3)}
# per-direction outer radius from the ellipsoid centre
dirs = {"front(-y)": (0, -1, 0), "back(+y)": (0, 1, 0), "side(+x)": (1, 0, 0), "side(-x)": (-1, 0, 0), "up(+z)": (0, 0, 1)}
cen = np.array([0, cyc, cz])
rad = {}
for k, d in dirs.items():
    d = np.array(d, float)
    rel = hp - cen
    along = rel @ d
    perp = np.linalg.norm(rel - np.outer(along, d), axis=1)
    sel = (perp < 0.03) & (along > 0) & (hp[:, 2] > 1.40)
    outer = float(along[sel].max()) if sel.any() else float("nan")
    ell_r = {"front(-y)": b, "back(+y)": b, "side(+x)": a, "side(-x)": a, "up(+z)": c_}[k]
    rad[k] = [round(outer, 3), round(ell_r, 3), round(outer - ell_r, 3)]
R["radius_hair_vs_ellipsoid_[outer, skull, gap]"] = rad

# --- hairline boundary: edges between hair and skin faces on the head ---
bm = bmesh.new()
bm.from_mesh(me)
bm.verts.ensure_lookup_table()
bm.edges.ensure_lookup_table()
blen = 0.0
bedges = 0
for e in bm.edges:
    i, j = e.verts[0].index, e.verts[1].index
    if head[i] and head[j] and is_hair[i] != is_hair[j]:
        bedges += 1
        blen += (M @ e.verts[0].co - M @ e.verts[1].co).length
R["hairline_edges"] = bedges
R["hairline_len_m"] = round(blen, 3)
fh = sum(1 for f in bm.faces if all(is_hair[v.index] for v in f.verts))
R["hair_faces"] = fh
# shell area in hair region for card-count estimate
area = sum(f.calc_area() for f in bm.faces if all(is_hair[v.index] for v in f.verts)) * (M.to_scale()[0] ** 2)
R["hair_area_m2"] = round(area, 4)
bm.free()
print("MEASURE", json.dumps(R, ensure_ascii=False, indent=1))
if out_json:
    json.dump(R, open(out_json, "w"), ensure_ascii=False, indent=1)

# --- render: front + side, with ellipsoid wireframe ---
bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=1, location=(0, cyc, cz))
el = bpy.context.object
el.name = "SkullEllipsoid"
el.scale = (a, b, c_)
mat = bpy.data.materials.new("el")
mat.use_nodes = True
mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.1, 0.5, 1, 1)
mat.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.35
mat.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (0.1, 0.5, 1, 1)
mat.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 3
mat.surface_render_method = "BLENDED"
wf = el.modifiers.new("wf", "WIREFRAME")
wf.thickness = 0.004
el.show_in_front = True
scn = bpy.context.scene
bm0 = me.materials[0]  # make the shell see-through so the ellipsoid shows inside it
bm0.surface_render_method = "BLENDED"
bm0.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.5
scn.render.engine = "BLENDER_EEVEE"
scn.render.resolution_x, scn.render.resolution_y = 700, 700
scn.world = bpy.data.worlds.new("w")
scn.world.color = (0.8, 0.8, 0.8)
sun = bpy.data.objects.new("s", bpy.data.lights.new("s", "SUN"))
sun.data.use_shadow = False
sun.data.energy = 3
sun.rotation_euler = (math.radians(50), 0, math.radians(20))
scn.collection.objects.link(sun)
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c"))
cam.data.type = "ORTHO"
cam.data.ortho_scale = 0.5
scn.collection.objects.link(cam)
scn.camera = cam
import os
tmp = []
for name, loc, rot in (("front", (0, -2, 1.5), (math.pi / 2, 0, 0)), ("side", (-2, cyc, 1.5), (math.pi / 2, 0, -math.pi / 2))):
    cam.location, cam.rotation_euler = loc, rot
    scn.render.filepath = f"/tmp/_hm_{name}.png"
    bpy.ops.render.render(write_still=True)
    tmp.append(scn.render.filepath)
# stitch via bpy image ops
imgs = [bpy.data.images.load(p) for p in tmp]
w, h = imgs[0].size
res = bpy.data.images.new("out", w * 2, h)
a0 = np.array(imgs[0].pixels[:]).reshape(h, w, 4)
a1 = np.array(imgs[1].pixels[:]).reshape(h, w, 4)
res.pixels = np.concatenate([a0, a1], axis=1).ravel().tolist()
res.filepath_raw = png
res.file_format = "PNG"
res.save()
