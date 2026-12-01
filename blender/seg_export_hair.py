"""Re-export a segmented GLB with the hair part named Hair and the face part named Head (viewer framing).

blender -b -P blender/seg_export_hair.py -- in.glb out.glb HAIR_PART FACE_PART
"""
import sys

import bpy

src, dst, hair, face = sys.argv[sys.argv.index("--") + 1 :][:4]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
for o in bpy.data.objects:
    if o.type != "MESH":
        continue
    n = o.name.split("_primitive")[0]
    o.name = o.data.name = "Hair" if n == f"part_{hair}" else "Head" if n == f"part_{face}" else n
# 4K textures do not finish decoding in headless Chrome
for im in bpy.data.images:
    if max(im.size) > 2048:
        im.scale(2048, 2048)
# Hi3D bakes per-part debug colors into COLOR_0; three.js would multiply them into the texture.
for me in bpy.data.meshes:
    while me.color_attributes:
        me.color_attributes.remove(me.color_attributes[0])
bpy.ops.export_scene.gltf(filepath=dst, export_format="GLB", export_yup=True)
