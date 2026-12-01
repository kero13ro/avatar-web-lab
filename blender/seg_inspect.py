"""Inspect a part-segmented GLB against the original v2 (free, local).

blender -b -P blender/seg_inspect.py -- web/models/v2-seg-X.glb 完成檔/out.png [out.json]
Part colours are for inspection only; the original texture is untouched.
"""
import colorsys
import json
import math
import random
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector, kdtree

src, png = sys.argv[sys.argv.index("--") + 1 :][:2]
out_json = (sys.argv[sys.argv.index("--") + 1 :] + [None, None, None])[2]
ORIG = "web/models/v2.glb"
HEAD_Z = 0.27  # local z (-0.5..0.5); hair tail is ~0.30


def load(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=path)
    return [o for o in bpy.data.objects if o.type == "MESH"]


def world_co(o):
    M = o.matrix_world
    return np.array([tuple(M @ v.co) for v in o.data.vertices])


# ---- original: texture-luminance hair classification (measurement only) ----
ob = load(ORIG)[0]
me = ob.data
oc = world_co(ob)
img = next(n.image for n in me.materials[0].node_tree.nodes if n.type == "TEX_IMAGE")
W, H = img.size
px = np.array(img.pixels[:], dtype=np.float32).reshape(H, W, 4)[:, :, :3]
uvs = np.array([tuple(u.uv) for u in me.uv_layers.active.data])
lv = np.array([l.vertex_index for l in me.loops])
ix = np.clip((uvs[:, 0] * (W - 1)).astype(int), 0, W - 1)
iy = np.clip((uvs[:, 1] * (H - 1)).astype(int), 0, H - 1)
vcol = np.zeros((len(oc), 3))
cnt = np.zeros(len(oc))
np.add.at(vcol, lv, px[iy, ix])
np.add.at(cnt, lv, 1)
vcol /= np.maximum(cnt, 1)[:, None]
lum = vcol @ np.array([0.2126, 0.7152, 0.0722])
ed = np.array([(e.vertices[0], e.vertices[1]) for e in me.edges])
deg = np.bincount(np.r_[ed[:, 0], ed[:, 1]], minlength=len(oc)) + 1
for _ in range(12):
    acc = lum.copy()
    np.add.at(acc, ed[:, 0], lum[ed[:, 1]])
    np.add.at(acc, ed[:, 1], lum[ed[:, 0]])
    lum = acc / deg
ORIG_TRIS = sum(len(p.vertices) - 2 for p in me.polygons)
head = oc[:, 2] > HEAD_Z
lo, hi = np.percentile(lum[head], [15, 85])
is_hair = (lum < (lo + hi) / 2) & head
print("orig verts", len(oc), "head", int(head.sum()), "hair(lum)", int(is_hair.sum()))
kd_o = kdtree.KDTree(len(oc))
for i, p in enumerate(oc):
    kd_o.insert(Vector(p), i)
kd_o.balance()

# ---- segmented file ----
objs = sorted(load(src), key=lambda o: [int(s) for s in o.name.replace("tripo_part_", "part_").split("_")[1:2]])
names = [o.name.split("_primitive")[0] for o in objs]
coords = [world_co(o) for o in objs]
allc = np.vstack(coords)
pid = np.concatenate([np.full(len(c), i) for i, c in enumerate(coords)])
kd_s = kdtree.KDTree(len(allc))
for i, p in enumerate(allc):
    kd_s.insert(Vector(p), i)
kd_s.balance()
R = {"parts": {}}
tris = [sum(len(p.vertices) - 2 for p in o.data.polygons) for o in objs]
# coverage of original hair / head-nonhair vertices by each part
own = np.array([pid[kd_s.find(Vector(oc[i]))[1]] for i in range(len(oc))])
ndist = np.array([kd_s.find(Vector(oc[i]))[2] for i in range(len(oc))])
R["orig_to_seg_dist"] = {"median": float(np.median(ndist)), "p99": float(np.percentile(ndist, 99)), "max": float(ndist.max())}
sd = np.array([kd_o.find(Vector(p))[2] for p in allc])
sidx = np.array([kd_o.find(Vector(p))[1] for p in allc])
R["seg_to_orig_dist"] = {"median": float(np.median(sd)), "p99": float(np.percentile(sd, 99)), "max": float(sd.max())}
R["verts_total"] = [int(len(allc)), int(len(oc))]
R["tris_total"] = [int(sum(tris)), ORIG_TRIS]
nh = int(is_hair.sum())
nn = int((head & ~is_hair).sum())
for i, o in enumerate(objs):
    c = coords[i]
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bnd = sum(1 for e in bm.edges if e.is_boundary)
    bm.free()
    frac_hair_own = float(is_hair[sidx[pid == i]].mean())
    R["parts"][names[i]] = dict(
        verts=len(c), tris=tris[i], bbox_min=np.round(c.min(0), 3).tolist(), bbox_max=np.round(c.max(0), 3).tolist(),
        boundary_edges=bnd, hair_vert_share_of_part=round(frac_hair_own, 3),
        covers_orig_hair=round(float((own[is_hair] == i).sum() / nh), 3),
        covers_orig_head_nonhair=round(float((own[head & ~is_hair] == i).sum() / nn), 3))
print("RESULT", json.dumps(R, ensure_ascii=False, indent=1))
if out_json:
    json.dump(R, open(out_json, "w"), ensure_ascii=False, indent=1)

# ---- render ----
random.seed(3)
cols = []
for i in range(len(objs)):
    h = (i * 0.618 + 0.05) % 1
    cols.append(colorsys.hsv_to_rgb(h, 0.85, 0.95) + (1,))
orig_mats = [list(o.data.materials) for o in objs]
cmats = []
for i in range(len(objs)):
    m = bpy.data.materials.new(f"c{i}")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = cols[i]
    b.inputs["Roughness"].default_value = 1
    cmats.append(m)


def set_mode(color):
    for i, o in enumerate(objs):
        o.data.materials.clear()
        for m in (cmats[i:i + 1] if color else orig_mats[i]):
            o.data.materials.append(m)


scn = bpy.context.scene
scn.render.engine = "BLENDER_EEVEE"
scn.render.resolution_x = scn.render.resolution_y = 600
scn.world = bpy.data.worlds.new("w")
scn.world.color = (0.85, 0.85, 0.85)
sun = bpy.data.objects.new("s", bpy.data.lights.new("s", "SUN"))
sun.data.use_shadow = False
sun.data.energy = 2.5
sun.rotation_euler = (math.radians(50), 0, math.radians(20))
scn.collection.objects.link(sun)
cam = bpy.data.objects.new("c", bpy.data.cameras.new("c"))
cam.data.type = "ORTHO"
scn.collection.objects.link(cam)
scn.camera = cam
tgt = bpy.data.objects.new("t", None)
scn.collection.objects.link(tgt)
tc = cam.constraints.new("TRACK_TO")
tc.target, tc.track_axis, tc.up_axis = tgt, "TRACK_NEGATIVE_Z", "UP_Y"
tmat = bpy.data.materials.new("txt")
tmat.use_nodes = True
tmat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0, 0, 0, 1)
tmat.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1
D = {"front": (0, -3, 0), "side": (-3, 0, 0), "back": (0, 3, 0), "under": (0, 1.2, -1.5)}
head_ids = [i for i, c in enumerate(coords) if c[:, 2].max() > HEAD_Z + 0.05]
files = []


def shot(tag, view, ctr, scale, color, only=None, labels=False, txt=0.03):
    set_mode(color)
    for i, o in enumerate(objs):
        o.hide_render = only is not None and i not in only
    tgt.location = ctr
    d = Vector(D[view]).normalized()
    cam.location = Vector(ctr) + d * 3
    cam.data.ortho_scale = scale
    bpy.context.view_layer.update()
    made = []
    if labels:
        for i in (only if only is not None else range(len(objs))):
            c = coords[i]
            # label at the vertex of the part closest to the camera, so it is never hidden
            p = c[np.argmax(c @ np.array(d))]
            bpy.ops.object.text_add(location=Vector(p) + d * 0.05)
            t = bpy.context.object
            t.data.body = str(int(names[i].split("_")[-1]))
            t.data.size = txt
            t.data.align_x = t.data.align_y = "CENTER"
            t.data.materials.append(tmat)
            t.rotation_euler = cam.matrix_world.to_euler()
            made.append(t)
    scn.render.filepath = f"/tmp/_si_{tag}.png"
    bpy.ops.render.render(write_still=True)
    files.append(scn.render.filepath)
    for t in made:
        bpy.data.objects.remove(t)


hc = (0, 0, 0.38)
hp = head_ids
shot("a", "front", (0, 0, 0), 1.15, True, labels=True, txt=0.035)
shot("b", "side", (0, 0, 0), 1.15, True, labels=True, txt=0.035)
shot("c", "back", (0, 0, 0), 1.15, True, labels=True, txt=0.035)
shot("d", "front", hc, 0.3, True, only=hp, labels=True, txt=0.015)
shot("e", "side", hc, 0.3, True, only=hp, labels=True, txt=0.015)
shot("f", "front", hc, 0.3, False, only=hp)
shot("g", "side", hc, 0.3, False, only=hp)
shot("h", "under", hc, 0.3, True, only=hp, labels=True, txt=0.015)

ims = [bpy.data.images.load(f) for f in files]
w, h = ims[0].size
arr = [np.array(i.pixels[:], dtype=np.float32).reshape(h, w, 4) for i in ims]
top = np.concatenate(arr[4:], axis=1)  # image rows are bottom-up
bot = np.concatenate(arr[:4], axis=1)
res = bpy.data.images.new("out", w * 4, h * 2)
res.pixels = np.concatenate([top, bot], axis=0).ravel().tolist()
res.filepath_raw = png
res.file_format = "PNG"
res.save()
print("saved", png)
