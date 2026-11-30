"""驗證用：從側面渲染動畫的幾個影格，拼成一條 PNG。

blender -b -P blender/preview_walk.py -- in.glb out.png [影格數=6]

陰影一律關掉：Blender 的太陽光陰影在大腿內側（被另一條腿、毛衣擋住的地方）
會產生顆粒狀雜訊，看起來像模型壞掉，其實網頁 viewer 根本沒開陰影。
"""
import math
import sys

import bpy

args = sys.argv[sys.argv.index("--") + 1 :]
src, out = args[0], args[1]
n = int(args[2]) if len(args) > 2 else 6

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
scn = bpy.context.scene
scn.render.engine = "BLENDER_EEVEE"
scn.render.resolution_x, scn.render.resolution_y = 300, 500
scn.world = bpy.data.worlds.new("w")
scn.world.color = (0.5, 0.5, 0.5)
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy, sun.data.use_shadow = 3, False
sun.rotation_euler = (0.8, 0.3, 0.5)
scn.collection.objects.link(sun)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
scn.collection.objects.link(cam)
cam.data.type, cam.data.ortho_scale = "ORTHO", 1.9
cam.rotation_euler = (math.pi / 2, 0, math.pi / 2)
scn.camera = cam

arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
f0, f1 = map(int, arm.animation_data.action.frame_range)
strip = bpy.data.images.new("strip", 300 * n, 500)
pixels = [0.0] * (300 * n * 500 * 4)
for i in range(n):
    scn.frame_set(f0 + int((f1 - f0) * i / n))
    hips = arm.matrix_world @ arm.pose.bones["Hips"].head  # 跟著根位移走，角色不會跑出畫面
    cam.location = (3, hips.y, 0.85)
    scn.render.filepath = f"{out}.tmp.png"
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(scn.render.filepath)
    src_px = list(img.pixels)
    for row in range(500):
        a = row * 300 * 4
        b = (row * 300 * n + i * 300) * 4
        pixels[b : b + 1200] = src_px[a : a + 1200]
    bpy.data.images.remove(img)
strip.pixels = pixels
strip.filepath_raw, strip.file_format = out, "PNG"
strip.save()
print("saved", out)
