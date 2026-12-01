"""Turn the Hi3D hair/face split into a real separate hair: Hair, Head (face+ears+neck+scalp).

blender -b -P blender/hair_split.py -- in.glb out.glb [preview_prefix]

Free, local. Vertex positions of the original surface are never edited except the hair rim lift.
Coordinates are the normalized part-file space (z -0.5..0.5, face toward -Y); scale to the
main model is ~1.71 (docs/hair-split-plan.md).
"""
import heapq
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).parent))

HAIR_PART, FACE_PART = "part_12", "part_1"
# head ellipsoid, measured on the main model (docs/hair-split-measure.md) divided by 1.71
CENTER = np.array([0.0, -0.0216, 0.3905])
RADII = np.array([0.0602, 0.0784, 0.0825])
P = dict(
    # ear = skin-coloured faces inside this box, grown N rings
    ear_box=((0.040, 0.110), (-0.045, 0.020), (0.335, 0.425)),
    ear_s=0.110, ear_lum=0.20, ear_min_faces=40, ear_grow=2,
    # neck = faces inside a cylinder below neck_z_top, connected to the lowest ones
    neck_z_top=0.345, neck_axis_y=-0.010, neck_r=0.042, neck_s=0.070,
    # scalp
    scalp_behind_face=0.0015,  # sits this far behind the face mask
    scalp_under_hair=0.002,    # and this far under the innermost hair layer
    scalp_smooth_iters=60, scalp_pull=0.04,
    # re-assign faces along the cut by texture luminance (skin bright, hair dark), band = N face rings
    refine_rings=3, refine_lum=0.25, refine_iters=3, island_faces=30,
    # hair rim lift
    push=0.005, push_radius=0.016, push_normal_mix=0.6, push_dark_only=True,
)


def log(*a):
    print("HS", *a, flush=True)


# ---------------------------------------------------------------- helpers
def mesh_arrays(me):
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    pi = np.empty(len(me.polygons) * 3, dtype=np.int32)  # tris only (Hi3D output is triangulated)
    me.polygons.foreach_get("vertices", pi)
    return co.reshape(-1, 3), pi.reshape(-1, 3)


def weld(co, tol=1e-6):
    """Coincident vertices (UV/normal seam duplicates) share an id, so fields stay continuous."""
    _, inv = np.unique(np.round(co / tol).astype(np.int64), axis=0, return_inverse=True)
    return inv.ravel()


def vert_smooth(me, vals, iters):
    ed = np.empty(len(me.edges) * 2, dtype=np.int32)
    me.edges.foreach_get("vertices", ed)
    ed = ed.reshape(-1, 2)
    deg = np.bincount(ed.ravel(), minlength=len(vals)) + 1
    for _ in range(iters):
        a = vals.copy()
        np.add.at(a, ed[:, 0], vals[ed[:, 1]])
        np.add.at(a, ed[:, 1], vals[ed[:, 0]])
        vals = a / (deg if vals.ndim == 1 else deg[:, None])
    return vals


def extract(src, mask, name):
    """New object holding only the faces where mask is True (copies UVs, normals, material)."""
    o = src.copy()
    o.data = src.data.copy()
    o.name = o.data.name = name
    bpy.context.scene.collection.objects.link(o)
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if not mask[f.index]], context="FACES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    bm.to_mesh(o.data)
    bm.free()
    return o


def face_components(tris, wid, allowed):
    """Connected components (via shared welded edges) of the allowed faces."""
    par = {}

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a

    owner = {}
    for fi in np.nonzero(allowed)[0]:
        par[fi] = fi
    for fi in np.nonzero(allowed)[0]:
        w = wid[tris[fi]]
        for a, b in ((w[0], w[1]), (w[1], w[2]), (w[2], w[0])):
            k = (min(a, b), max(a, b))
            if k in owner:
                par[find(fi)] = find(owner[k])
            else:
                owner[k] = fi
    comps = {}
    for fi in par:
        comps.setdefault(find(fi), []).append(fi)
    return list(comps.values())


def grow(tris, wid, sel, rings, limit):
    sel = sel.copy()
    for _ in range(rings):
        vs = np.zeros(wid.max() + 1, bool)
        vs[wid[tris[sel]].ravel()] = True
        sel |= vs[wid[tris]].any(1) & limit
    return sel


# ---------------------------------------------------------------- stages
def load(src):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=src)
    ob = {}
    for o in bpy.data.objects:
        if o.type == "MESH":
            n = o.name.split("_primitive")[0]
            o.name = o.data.name = n
            ob[n] = o
    for o in ob.values():  # bake the importer's Y-up -> Z-up node rotation into the vertices
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = Matrix.Identity(4)
        o.data.transform(mw)
    for o in [o for o in bpy.data.objects if o.type == "EMPTY"]:
        bpy.data.objects.remove(o)
    for im in bpy.data.images:  # 4K textures do not finish decoding in headless Chrome
        if max(im.size) > 2048:
            im.scale(2048, 2048)
    return ob


def make_materials(src_mat):
    """Plain texture materials; the import has Mix(COLOR_0) debug colour we must not carry."""
    imgs = [n for n in src_mat.node_tree.nodes if n.type == "TEX_IMAGE"]
    nrm = next(n.image for n in imgs if n.outputs[0].links and n.outputs[0].links[0].to_node.type == "NORMAL_MAP")
    base = next(n.image for n in imgs if n.image != nrm)
    out = {}
    for name in ("Skin", "Hair"):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        bsdf = nt.nodes["Principled BSDF"]
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = base
        nt.links.new(t.outputs[0], bsdf.inputs["Base Color"])
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = nrm
        nrm.colorspace_settings.name = "Non-Color"
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = 0.3
        nt.links.new(n.outputs[0], nm.inputs["Color"])
        nt.links.new(nm.outputs[0], bsdf.inputs["Normal"])
        bsdf.inputs["Roughness"].default_value = 0.7
        bsdf.inputs["Metallic"].default_value = 0.0
        out[name] = m
    return out, base


def vertex_colors(o, img):
    me = o.data
    W, H = img.size
    px = np.empty(W * H * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(H, W, 4)[:, :, :3]
    uv = np.empty(len(me.loops) * 2, dtype=np.float32)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    lv = np.empty(len(me.loops), dtype=np.int32)
    me.loops.foreach_get("vertex_index", lv)
    ix = np.clip((uv[:, 0] * (W - 1)).astype(int), 0, W - 1)
    iy = np.clip((uv[:, 1] * (H - 1)).astype(int), 0, H - 1)
    col = np.zeros((len(me.vertices), 3))
    cnt = np.zeros(len(me.vertices))
    np.add.at(col, lv, px[iy, ix])
    np.add.at(cnt, lv, 1)
    return col / np.maximum(cnt, 1)[:, None], px, uv, lv


def classify(hair_obj, img):
    """Face mask over the hair part: True = ear or neck (skin), False = hair."""
    me = hair_obj.data
    co, tris = mesh_arrays(me)
    wid = weld(co)
    col, *_ = vertex_colors(hair_obj, img)
    r, g, b = col.T
    s = vert_smooth(me, (r - g) / (r + g + b + 1e-6), 3)  # redness: skin > hair, noisy -> smoothed
    lum = vert_smooth(me, col @ np.array([0.2126, 0.7152, 0.0722]), 2)  # dark hair strands next to the ear
    cen = co[tris].mean(1)
    fs = s[tris].mean(1)
    fl = lum[tris].mean(1)
    skin = np.zeros(len(tris), bool)
    ears = []
    (x0, x1), (y0, y1), (z0, z1) = P["ear_box"]
    for sign in (-1, 1):
        xs = cen[:, 0] * sign
        box = (xs > x0) & (xs < x1) & (cen[:, 1] > y0) & (cen[:, 1] < y1) & (cen[:, 2] > z0) & (cen[:, 2] < z1)
        box &= fl > P["ear_lum"]
        comps = [c for c in face_components(tris, wid, box & (fs > P["ear_s"])) if len(c) >= P["ear_min_faces"]]
        log("ear side", sign, "box faces", int(box.sum()), "fs max", fs[box].max().round(3), "comps", sorted(len(c) for c in face_components(tris, wid, box & (fs > P["ear_s"])))[-4:])
        if comps:
            sel = np.zeros(len(tris), bool)
            sel[max(comps, key=len)] = True
            sel = grow(tris, wid, sel, P["ear_grow"], box)
            skin |= sel
            ears.append(int(sel.sum()))
    zc = cen[:, 2]
    cyl = (cen[:, 0] ** 2 + (cen[:, 1] - P["neck_axis_y"]) ** 2 < P["neck_r"] ** 2) & (zc < P["neck_z_top"]) & (fs > P["neck_s"])
    comps = face_components(tris, wid, cyl)
    neck = np.zeros(len(tris), bool)
    if comps:
        neck[min(comps, key=lambda c: zc[c].min())] = True
    skin |= neck
    log("classify ears", ears, "neck", int(neck.sum()), "of", len(tris))
    return skin


def refine_cut(obj, label, img):
    """Flip faces near the hair/skin cut to whichever side their texture colour belongs to.

    label: True = skin (Head), False = hair. Only a thin band is touched so eyebrows/eyes stay put.
    """
    me = obj.data
    co, tris = mesh_arrays(me)
    wid = weld(co)
    nf = len(tris)
    W, H = img.size
    px = np.empty(W * H * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    lumtex = px.reshape(H, W, 4)[:, :, :3] @ np.array([0.2126, 0.7152, 0.0722])
    uv = np.empty(len(me.loops) * 2, dtype=np.float32)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(nf, 3, 2)  # triangulated: loops are 3 per face in face order
    c = uv.mean(1, keepdims=True)
    pts = np.concatenate([c, (c + uv) / 2], axis=1)  # centroid + 3 midpoints to the corners
    ix = np.clip((pts[..., 0] * (W - 1)).astype(int), 0, W - 1)
    iy = np.clip((pts[..., 1] * (H - 1)).astype(int), 0, H - 1)
    flum = lumtex[iy, ix].mean(1)
    # face adjacency through welded edges
    emap = {}
    for fi in range(nf):
        w = wid[tris[fi]]
        for a, b in ((w[0], w[1]), (w[1], w[2]), (w[2], w[0])):
            emap.setdefault((min(a, b), max(a, b)), []).append(fi)
    nb = [[] for _ in range(nf)]
    for fs in emap.values():
        for a in fs:
            nb[a] += [b for b in fs if b != a]
    seam = [fi for fi in range(nf) if any(label[g] != label[fi] for g in nb[fi])]
    ring = np.full(nf, 99)
    q = list(seam)
    ring[q] = 0
    for fi in q:
        if ring[fi] >= P["refine_rings"]:
            continue
        for g in nb[fi]:
            if ring[g] > ring[fi] + 1:
                ring[g] = ring[fi] + 1
                q.append(g)
    band = ring < P["refine_rings"]
    lab = label.copy()
    lab[band] = flum[band] > P["refine_lum"]
    for _ in range(P["refine_iters"]):  # majority smoothing inside the band
        new = lab.copy()
        for fi in np.nonzero(band)[0]:
            n = nb[fi]
            if n and sum(lab[g] != lab[fi] for g in n) * 2 > len(n):
                new[fi] = not lab[fi]
        lab = new
    flipped_islands = 0
    for want in (True, False):  # tiny islands touching the band merge into the surroundings
        for comp in face_components(tris, wid, lab == want):
            if len(comp) < P["island_faces"] and band[comp].any():
                lab[comp] = not want
                flipped_islands += 1
    log("refine band faces", int(band.sum()), "seam", len(seam), "hair->skin", int((lab & ~label).sum()),
        "skin->hair", int((~lab & label).sum()), "islands", flipped_islands)
    return lab


def skin_uv(face_obj, img):
    """UV of a flat forehead texel, for the scalp (single colour continuous with the face)."""
    me = face_obj.data
    col, px, uv, lv = vertex_colors(face_obj, img)
    co, _ = mesh_arrays(me)
    zone = (co[:, 2] > np.percentile(co[:, 2], 85)) & (abs(co[:, 0]) < 0.035)
    lz = col[zone] @ np.array([0.2126, 0.7152, 0.0722])
    med = col[zone][np.argsort(lz)[int(len(lz) * 0.65)]]  # a bit brighter than median: face top is shaded
    vuv = np.zeros((len(co), 2))
    vuv[lv] = uv
    W, H = img.size
    best, bi = 9, None
    for v in np.nonzero(zone)[0]:
        ix, iy = int(vuv[v, 0] * (W - 1)), int(vuv[v, 1] * (H - 1))
        patch = px[max(iy - 3, 0) : iy + 4, max(ix - 3, 0) : ix + 4].reshape(-1, 3)
        sc = np.abs(patch.mean(0) - med).sum() + patch.std(0).sum() * 4
        if sc < best:
            best, bi = sc, vuv[v].copy()
    log("skin uv", bi, "score", round(best, 4), "median colour", med.round(3))
    return bi


def build_scalp(head_obj, hair_obj, uv):
    """Ellipsoid scalp: hugs the face mask from behind, stays under the innermost hair layer."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=40, radius=1.0)
    for v in bm.verts:
        v.co = Vector(CENTER + np.array(v.co) * RADII)
    bm.faces.ensure_lookup_table()
    uvl = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        for l in f.loops:
            l[uvl].uv = tuple(uv)
        f.smooth = True
    me = bpy.data.meshes.new("Scalp")
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new("Scalp", me)
    bpy.context.scene.collection.objects.link(o)

    c = Vector(CENTER)
    offs = np.array([(v.co - c)[:] for v in me.vertices])
    r0 = np.linalg.norm(offs, axis=1)
    dirs = offs / r0[:, None]

    def bvh(obj):
        b = bmesh.new()
        b.from_mesh(obj.data)
        t = BVHTree.FromBMesh(b)
        b.free()
        return t

    face_t, hair_t = bvh(head_obj), bvh(hair_obj)  # head_obj here = face mask only
    k = np.ones(len(r0))
    pin = np.zeros(len(r0), bool)
    for i, d in enumerate(dirs):
        hit = face_t.ray_cast(c, Vector(d))[0]
        if hit is not None:
            t = (hit - c).length
            if 0.6 * r0[i] < t < 1.7 * r0[i]:
                k[i] = (t - P["scalp_behind_face"]) / r0[i]
                pin[i] = True
    free = ~pin
    for _ in range(P["scalp_smooth_iters"]):
        sm = vert_smooth(me, k, 1)
        k = np.where(free, sm * (1 - P["scalp_pull"]) + P["scalp_pull"], k)
    cap = np.full(len(r0), 9.0)
    for i, d in enumerate(dirs):
        hit = hair_t.ray_cast(c, Vector(d))[0]
        if hit is not None:
            cap[i] = ((hit - c).length - P["scalp_under_hair"]) / r0[i]
    k = np.minimum(k, cap)
    me.vertices.foreach_set("co", (CENTER + offs * k[:, None]).ravel())
    me.update()
    log("scalp pinned", int(pin.sum()), "of", len(r0), "k range", k.min().round(3), k.max().round(3))
    return o


def lift_rim(hair_obj, skin_objs, img):
    """Push hair vertices near the skin seam outward (smooth falloff) so the hair lies over the skin."""
    me = hair_obj.data
    co, tris = mesh_arrays(me)
    wid = weld(co)
    n = wid.max() + 1
    pos = np.zeros((n, 3))
    pos[wid] = co
    from mathutils import kdtree

    skin_co = np.vstack([mesh_arrays(o.data)[0] for o in skin_objs])
    kd = kdtree.KDTree(len(skin_co))
    for i, p in enumerate(skin_co):
        kd.insert(Vector(p), i)
    kd.balance()
    seam = np.zeros(n, bool)
    for i in range(n):
        if kd.find(Vector(pos[i]))[2] < 1e-5:
            seam[i] = True
    # geodesic distance over the welded graph
    adj = [[] for _ in range(n)]
    for t in tris:
        w = wid[t]
        for a, b in ((w[0], w[1]), (w[1], w[2]), (w[2], w[0])):
            if a != b:
                d = float(np.linalg.norm(pos[a] - pos[b]))
                adj[a].append((b, d))
                adj[b].append((a, d))
    dist = np.full(n, np.inf)
    pq = []
    for i in np.nonzero(seam)[0]:
        dist[i] = 0
        pq.append((0.0, i))
    heapq.heapify(pq)
    R = P["push_radius"]
    while pq:
        d, i = heapq.heappop(pq)
        if d > dist[i] or d > R:
            continue
        for j, w in adj[i]:
            if d + w < dist[j]:
                dist[j] = d + w
                heapq.heappush(pq, (dist[j], j))
    # welded outward normals
    fn = np.cross(co[tris[:, 1]] - co[tris[:, 0]], co[tris[:, 2]] - co[tris[:, 0]])
    nrm = np.zeros((n, 3))
    for c in range(3):
        np.add.at(nrm, wid[tris[:, c]], fn)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1), 1e-12)[:, None]
    rad = pos - CENTER
    rad /= np.linalg.norm(rad, axis=1)[:, None]
    nrm *= np.where((nrm * rad).sum(1) < 0, -1, 1)[:, None]  # orient outward
    m = P["push_normal_mix"]
    dirv = nrm * m + rad * (1 - m)
    dirv /= np.linalg.norm(dirv, axis=1)[:, None]
    t = np.clip(dist / R, 0, 1)
    amt = P["push"] * (1 - t * t * (3 - 2 * t))
    amt[~np.isfinite(dist)] = 0
    if P["push_dark_only"]:  # skin-coloured hair vertices stay put so no pale rim is pushed out
        col, *_ = vertex_colors(hair_obj, img)
        vl = col @ np.array([0.2126, 0.7152, 0.0722])
        wl = np.zeros(n)
        wl[wid] = vl
        k = np.clip((P["refine_lum"] + 0.1 - wl) / 0.2, 0, 1)
        amt *= k * k * (3 - 2 * k)
    new = pos + dirv * amt[:, None]
    me.vertices.foreach_set("co", new[wid].ravel())
    me.update()
    log("hair seam verts", int(seam.sum()), "lifted", int((amt > 1e-5).sum()), "of", n)


def penetration(hair_obj, skin_only):
    """Hair vertices that lie closer to the head centre than the face/scalp surface."""
    b = bmesh.new()
    for o in skin_only:
        b.from_mesh(o.data) if len(b.verts) == 0 else None
    # rebuild from joined copy for the BVH
    b.free()
    b = bmesh.new()
    for o in skin_only:
        tmp = bmesh.new()
        tmp.from_mesh(o.data)
        off = len(b.verts)
        vs = [b.verts.new(v.co) for v in tmp.verts]
        b.verts.ensure_lookup_table()
        for f in tmp.faces:
            b.faces.new([vs[v.index] for v in f.verts])
        tmp.free()
    t = BVHTree.FromBMesh(b)
    b.free()
    c = Vector(CENTER)
    bad = 0
    worst = 0.0
    locs = []
    co, _ = mesh_arrays(hair_obj.data)
    for p in co:
        v = Vector(p) - c
        h = t.ray_cast(c, v.normalized())[0]
        if h is not None and v.length < (h - c).length - 1e-4:
            bad += 1
            locs.append(p)
            worst = max(worst, (h - c).length - v.length)
    log("hair verts inside skin:", bad, "of", len(co), "worst depth", round(worst, 4),
        "mean at", np.mean(locs, axis=0).round(3) if locs else None)
    return bad


def run(src, dst=None, quiet=False):
    ob = load(src)
    hair, face = ob[HAIR_PART], ob[FACE_PART]
    mats, base = make_materials(face.data.materials[0])
    for o in ob.values():
        while o.data.color_attributes:
            o.data.color_attributes.remove(o.data.color_attributes[0])
    skin_mask = classify(hair, base)
    n_face = len(face.data.polygons)
    for o in bpy.data.objects:
        o.select_set(False)
    face.select_set(True)
    hair.select_set(True)
    bpy.context.view_layer.objects.active = face
    bpy.ops.object.join()  # faces: part_1 first, then part_12
    allm = face
    label = np.concatenate([np.ones(n_face, bool), skin_mask])
    earneck = np.concatenate([np.zeros(n_face, bool), skin_mask])
    label = refine_cut(allm, label, base)
    hair_new = extract(allm, ~label, "Hair")
    skin_part = extract(allm, label, "Head")
    face = extract(allm, label & ~earneck, "FaceOnly")  # for scalp pinning / UV only
    bpy.data.objects.remove(allm)
    uv = skin_uv(face, base)
    scalp = build_scalp(face, hair_new, uv)
    lift_rim(hair_new, [skin_part], base)
    for o in (skin_part, scalp):
        o.data.materials.clear()
        o.data.materials.append(mats["Skin"])
    hair_new.data.materials.clear()
    hair_new.data.materials.append(mats["Hair"])
    pen = penetration(hair_new, [face, scalp])
    bpy.data.objects.remove(face)
    for o in bpy.data.objects:
        o.select_set(False)
    for o in (skin_part, scalp):
        o.select_set(True)
    bpy.context.view_layer.objects.active = skin_part
    bpy.ops.object.join()
    face = skin_part
    face.name = face.data.name = "Head"
    return dict(head=face, hair=hair_new, pen=pen, mats=mats)


def export(dst):
    for o in bpy.data.objects:
        if o.type == "MESH" and o.data.shape_keys:
            for k in o.data.shape_keys.key_blocks:
                k.value = 0
    bpy.ops.export_scene.gltf(filepath=dst, export_format="GLB", export_yup=True)


if __name__ == "__main__":
    a = sys.argv[sys.argv.index("--") + 1 :]
    r = run(a[0])
    export(a[1])
    if len(a) > 2:
        import hair_split_preview

        hair_split_preview.render_set(a[2], r)
