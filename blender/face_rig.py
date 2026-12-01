"""在 AI 生成模型上加表情 shape key（眼睛、嘴巴原本只是貼圖）。

blender -b -P blender/face_rig.py -- web/models/tripo-rigged.glb web/models/tripo-face.glb [preview.png]

做法：
- 眨眼：眼睛區域頂點往閉合線壓扁，睫毛貼圖跟著壓成一條線。
- 嘴型：沿嘴唇線切開網格（bisect + split），後面補深色口腔和上牙，shape key 拉開上下唇。
輸出 morph：blink、blinkLeft、blinkRight、mouthOpen、mouthO、mouthWide、smile。
座標是世界座標（Z-up，臉朝 -Y），從正交正面渲染量出來，換模型要重量。
"""
import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

# --- Calibration, picked by input filename prefix (fallback: tripo) ---
CALIB = {
    "tripo": dict(
        eyes=[(-0.071, 1.473), (0.071, 1.473)],  # 左（畫面左 = 角色右）、右眼中心 x, z
        eye_hw=0.045, eye_hh=0.026,  # 半寬、半高（含睫毛線）
        mouth=(-0.004, 1.392),  # 嘴唇線中心 x, z
        mouth_hw=0.027,  # 嘴半寬
        front_y=-0.08,  # y 小於這個才算臉正面（排除後腦勺、頭髮）
        cam_z=1.44,  # 預覽相機高度
        cavity_w=0.75,  # 口腔寬度佔嘴寬的比例
    ),
    "v2": dict(
        eyes=[(-0.052, 1.495), (0.052, 1.495)],
        eye_hw=0.033, eye_hh=0.019,
        mouth=(0.0, 1.417),
        mouth_hw=0.028,
        front_y=-0.08,
        cam_z=1.46,
        cavity_w=0.92,  # wider so the slit corners don't show a hole
    ),
}

args = sys.argv[sys.argv.index("--") + 1 :]
src, dst = args[0], args[1]
preview = args[2] if len(args) > 2 else None
_stem = os.path.basename(src).rsplit(".", 1)[0].removesuffix("-rigged")
C = CALIB.get(_stem.split("-")[0], CALIB["tripo"])
EYES, EYE_HW, EYE_HH = C["eyes"], C["eye_hw"], C["eye_hh"]
MOUTH, MOUTH_HW, FRONT_Y = C["mouth"], C["mouth_hw"], C["front_y"]

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
body = next(o for o in bpy.data.objects if o.type == "MESH")
arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
M, Minv = body.matrix_world, body.matrix_world.inverted()
mx, mz = MOUTH


def smooth(t):  # 0..1 → 0..1，兩端平滑
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


# --- 1. 沿嘴唇線切開 ---
bm = bmesh.new()
bm.from_mesh(body.data)
W = lambda v: M @ v.co  # noqa: E731
region = [f for f in bm.faces if (c := M @ f.calc_center_median()).y < FRONT_Y
          and abs(c.x - mx) < MOUTH_HW * 1.3 and abs(c.z - mz) < 0.008]
plane_co = Minv @ Vector((0, 0, mz))
plane_no = (Minv.to_3x3() @ Vector((0, 0, 1))).normalized()
geom = list({e for f in region for e in f.edges}) + region + list({v for f in region for v in f.verts})
cut = bmesh.ops.bisect_plane(bm, geom=geom, plane_co=plane_co, plane_no=plane_no, dist=1e-5)
slit = [e for e in cut["geom_cut"] if isinstance(e, bmesh.types.BMEdge)
        and all(abs((M @ v.co).x - mx) < MOUTH_HW for v in e.verts)]
bmesh.ops.split_edges(bm, edges=slit)
bm.to_mesh(body.data)
bm.free()
print("slit edges", len(slit))

# 判斷上下唇：split 後同位置有兩個頂點，用所屬面中心在線上或線下決定
mesh = body.data
lower = set()
for p in mesh.polygons:
    c = M @ p.center
    if c.z < mz and c.y < FRONT_Y and abs(c.x - mx) < MOUTH_HW * 1.6 and mz - c.z < 0.05:
        lower.update(p.vertices)
upper_or_on = lambda i: i not in lower  # noqa: E731

# --- 2. 口腔與上牙：跟著 Head 骨頭 ---
mouth_y = sum((M @ v.co).y for v in mesh.vertices
              if abs((M @ v.co).x - mx) < 0.01 and abs((M @ v.co).z - mz) < 0.004) / max(1, sum(
              1 for v in mesh.vertices if abs((M @ v.co).x - mx) < 0.01 and abs((M @ v.co).z - mz) < 0.004))


def inner(name, color, loc, scale):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=1, location=loc)
    o = bpy.context.object
    o.name, o.scale = name, scale
    m = bpy.data.materials.new(name)
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*color, 1)
    m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1.0
    o.data.materials.append(m)
    o.vertex_groups.new(name="Head").add(range(len(o.data.vertices)), 1.0, "REPLACE")
    o.vertex_groups.new(name="_inner").add(range(len(o.data.vertices)), 1.0, "REPLACE")
    return o


# 嘴唇範圍內皮膚最靠後的 y：口腔前緣要在它之後，不然斜看會穿出臉頰
lip_back = max((M @ v.co).y for v in mesh.vertices
               if abs((M @ v.co).x - mx) < MOUTH_HW * 0.8 and abs((M @ v.co).z - mz) < 0.012 and (M @ v.co).y < FRONT_Y)
print("mouth_y", round(mouth_y, 4), "lip_back", round(lip_back, 4))
cavity = inner("MouthCavity", (0.12, 0.02, 0.03), (mx, lip_back + 0.003 + 0.016, mz - 0.005), (MOUTH_HW * C["cavity_w"], 0.016, 0.013))
teeth = inner("Teeth", (0.75, 0.72, 0.68), (mx, lip_back + 0.006 + 0.004, mz + 0.0005), (MOUTH_HW * 0.5, 0.004, 0.0035))
bpy.ops.object.select_all(action="DESELECT")
for o in (cavity, teeth, body):
    o.select_set(True)
bpy.context.view_layer.objects.active = body
bpy.ops.object.join()
mesh = body.data
inner_idx = {v.index for v in mesh.vertices
             if any(g.group == body.vertex_groups["_inner"].index for g in v.groups)}
body.vertex_groups.remove(body.vertex_groups["_inner"])
M, Minv = body.matrix_world, body.matrix_world.inverted()

# --- 3. shape keys ---
body.shape_key_add(name="Basis")
base = [M @ v.co for v in mesh.vertices]


def key(name, fn):
    """fn(i, world_co) → 新的世界座標或 None（不動）。"""
    sk = body.shape_key_add(name=name, from_mix=False)
    n = 0
    for i, w in enumerate(base):
        if i in inner_idx or w.y > FRONT_Y:
            continue
        new = fn(i, w)
        if new is not None:
            sk.data[i].co = Minv @ new
            n += 1
    print(f"{name}: {n} verts")


def blink_fn(eyes):
    def fn(i, w):
        for ex, ez in eyes:
            dx = (w.x - ex) / (EYE_HW * 1.25)
            if abs(dx) >= 1:
                continue
            zt = ez - 0.3 * EYE_HH  # 閉合線（略低於中心，像自然閉眼）
            top, bot = ez + EYE_HH * 2.0, ez - EYE_HH * 1.6  # 影響範圍：眉毛下緣 ~ 眼袋
            lid_t, lid_b = ez + EYE_HH, ez - EYE_HH  # 上下眼瞼（睫毛線、下緣）
            if not bot < w.z < top:
                continue
            e = 0.0015
            if w.z >= zt:
                L, U, u = lid_t - zt, top - zt, w.z - zt
                f = u / L * e if u <= L else e + (u - L) * (U - e) / (U - L)
            else:
                L, U, u = zt - lid_b, zt - bot, zt - w.z
                f = -(u / L * e if u <= L else e + (u - L) * (U - e) / (U - L))
            # 衰減要平緩：試過「眼寬內全閉 + 外側快速衰減」，剪切太大會撕出三角面
            k = smooth(1 - abs(dx) ** 2 * 0.9)
            return Vector((w.x, w.y, w.z + k * (zt + f - w.z)))
        return None
    return fn


key("blink", blink_fn(EYES))
key("blinkLeft", blink_fn(EYES[1:]))  # 角色左眼 = 畫面右（+x）
key("blinkRight", blink_fn(EYES[:1]))


def mouth_fn(down, up, squeeze=0.0, corner_up=0.0):
    """down/up：下唇往下、上唇往上的量（公尺）；squeeze>0 嘴往中間收，<0 往外拉；corner_up：嘴角上揚。"""
    def fn(i, w):
        dx = (w.x - mx) / (MOUTH_HW * 1.6)
        dz = w.z - mz
        if abs(dx) >= 1 or not -0.05 < dz < 0.03:
            return None
        kx = smooth(1 - abs(dx))
        new = w.copy()
        if i in lower or dz < -1e-4:
            new.z -= down * kx * smooth(1 - (-dz) / 0.05)
        elif upper_or_on(i):
            new.z += up * kx * smooth(1 - dz / 0.02)
        kv = smooth(1 - abs(dz) / 0.03)
        new.x = mx + (w.x - mx) * (1 - squeeze * kx * kv)
        new.z += corner_up * min(abs(dx) * 1.6, 1) ** 2 * kv * smooth(1 - abs(dx))
        return new
    return fn


key("mouthOpen", mouth_fn(0.012, 0.002))
key("mouthO", mouth_fn(0.009, 0.003, squeeze=0.35))
key("mouthWide", mouth_fn(0.004, 0.001, squeeze=-0.2))
key("smile", mouth_fn(0.0, 0.0, squeeze=-0.15, corner_up=0.03))

for kb in body.data.shape_keys.key_blocks:  # 匯出成 mesh.weights 預設值，不歸零 three.js 會全開
    kb.value = 0
bpy.ops.export_scene.gltf(filepath=dst, export_format="GLB", export_morph=True, export_skins=True)
print("exported", dst)

if preview:  # 每個表情各一張臉部特寫，拼成一排
    scn = bpy.context.scene
    scn.render.engine = "BLENDER_EEVEE"
    scn.render.resolution_x = scn.render.resolution_y = 400
    scn.world = bpy.data.worlds.new("w")
    scn.world.color = (0.6, 0.6, 0.6)
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 3
    sun.rotation_euler = (math.radians(70), 0, math.radians(-20))
    scn.collection.objects.link(sun)
    cam = bpy.data.objects.new("c", bpy.data.cameras.new("c"))
    scn.collection.objects.link(cam)
    cam.data.type, cam.data.ortho_scale = "ORTHO", 0.2
    cam.location, cam.rotation_euler = (0, -3, C["cam_z"]), (math.pi / 2, 0, 0)
    scn.camera = cam
    keys = body.data.shape_keys.key_blocks
    for kb in keys:
        for k2 in keys:
            k2.value = 0
        kb.value = 1
        scn.render.filepath = f"{preview}-{kb.name}.png"
        bpy.ops.render.render(write_still=True)
