"""修 AI 自動綁骨的腿部權重：大腿內側黏在一起 → 同時吃左右腿骨 → 走路時拉出「蹼」。

blender -b -P blender/fix_weights.py -- in.glb out.glb
1. 胯下以下：只留同側腿骨權重（x>0 = Left），胯下往下 5cm 漸進過渡。
2. 平滑腿部權重，減輕膝蓋後方塌陷。
"""
import sys

import bpy

CROTCH_BAND = 0.05  # 胯下往下這段距離內漸進分離（往上不動，免得扯破毛衣下擺）
SMOOTH_REPEAT = 4
THIGH_RADIUS = 0.085  # 離大腿骨超過這距離的（寬鬆衣服下擺）不動

src, dst = sys.argv[sys.argv.index("--") + 1 :][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
body = next(o for o in bpy.data.objects if o.type == "MESH")
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
M = body.matrix_world
bone_z = lambda n: (arm.matrix_world @ arm.data.bones[n].head_local).z  # noqa: E731

SIDES = {s: [f"{s}{b}" for b in ("UpLeg", "Leg", "Foot", "ToeBase")] for s in ("Left", "Right")}
idx = {n: body.vertex_groups[n].index for s in SIDES.values() for n in s if n in body.vertex_groups}
crotch = bone_z("LeftUpLeg") - 0.06  # 大腿根部略下方

def dist_to_leg(p, side):
    """點到該側大腿骨（UpLeg head → Leg head）的距離。"""
    a, b = arm.matrix_world @ arm.data.bones[f"{side}UpLeg"].head_local, arm.matrix_world @ arm.data.bones[f"{side}Leg"].head_local
    t = max(0, min(1, (p - a).dot(b - a) / (b - a).length_squared))
    return (p - (a + t * (b - a))).length


fixed = 0
for v in body.data.vertices:
    w = M @ v.co
    t = min(max((crotch - w.z) / CROTCH_BAND, 0), 1)  # 1 = 完全分離
    side = "Left" if w.x > 0 else "Right"
    if t == 0 or (w.z > bone_z(f"{side}Leg") and dist_to_leg(w, side) > THIGH_RADIUS):
        continue
    other = SIDES["Right" if side == "Left" else "Left"]
    for g in v.groups:
        if g.group in {idx[n] for n in other if n in idx} and g.weight > 0:
            g.weight *= 1 - t
            fixed += 1
print("stripped opposite-leg weights:", fixed)

# 鄰點平均平滑（只動腿部頂點；bpy 的 vertex_group_smooth 在 -b 模式 poll 不過）
mesh = body.data
nbr = [[] for _ in mesh.vertices]
for e in mesh.edges:
    a, b = e.vertices
    nbr[a].append(b)
    nbr[b].append(a)
leg_vs = [v.index for v in mesh.vertices if (p := M @ v.co).z < crotch
          and (p.z < bone_z("LeftLeg") or dist_to_leg(p, "Left" if p.x > 0 else "Right") <= THIGH_RADIUS)]
leg_set = set(leg_vs)
for n, gi in idx.items():
    vg = body.vertex_groups[gi]
    w = {v.index: g.weight for v in mesh.vertices for g in v.groups if g.group == gi}
    for _ in range(SMOOTH_REPEAT):
        w = {i: 0.5 * w.get(i, 0) + 0.5 * sum(w.get(j, 0) for j in nbr[i]) / max(len(nbr[i]), 1) for i in leg_vs} | \
            {i: x for i, x in w.items() if i not in leg_set}
    for i, x in w.items():
        vg.add([i], x, "REPLACE")

# 每個頂點權重總和歸一、最多 4 根骨頭（glTF 上限）
for v in mesh.vertices:
    gs = sorted(((g.group, g.weight) for g in v.groups if g.weight > 1e-4), key=lambda t: -t[1])[:4]
    total = sum(x for _, x in gs) or 1
    for g in list(v.groups):
        body.vertex_groups[g.group].remove([v.index])
    for gi, x in gs:
        body.vertex_groups[gi].add([v.index], x / total, "REPLACE")

bpy.ops.export_scene.gltf(filepath=dst, export_format="GLB", export_skins=True, export_animations=True)
print("exported", dst)
