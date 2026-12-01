"""Try several hair-rim parameter sets, render close-ups, print a summary.

blender -b -P blender/hair_split_sweep.py -- in.glb out_prefix
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import bpy

import hair_split as H
import hair_split_preview as V

SETS = {
    "a": dict(push=0.0, push_radius=0.012),
    "b": dict(push=0.003, push_radius=0.012),
    "c": dict(push=0.005, push_radius=0.016),
    "d": dict(push=0.008, push_radius=0.020),
    "e": dict(push=0.012, push_radius=0.024),
}
src, out = sys.argv[sys.argv.index("--") + 1 :][:2]
base = dict(H.P)
for name, over in SETS.items():
    H.P.clear()
    H.P.update(base)
    H.P.update(over)
    r = H.run(src)
    cam = V.setup(500)
    V.shoot(cam, f"{out}-{name}-front35.png", "front35", center=(0, -0.05, 0.42), scale=0.17)
    V.shoot(cam, f"{out}-{name}-side.png", "side", center=(0, -0.04, 0.40), scale=0.2)
    V.VIEWS["f60"] = (60, 0)
    V.shoot(cam, f"{out}-{name}-f60.png", "f60", center=(0, -0.06, 0.42), scale=0.17)
    print("HS SET", name, over, "pen", r["pen"])
