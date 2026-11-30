"""同一張概念圖 → fal 上多家 image-to-3D 並行生成 → web/models/<名稱>.glb

用法：python3 gen3d.py 完成檔/xxx.png [名稱 ...]   （不給名稱 = 全跑）
綁骨：python3 gen3d.py --rig web/models/tripo.glb
參數挑「網頁可用」的面數：5 萬面上下、PBR、A-pose。
"""
import csv
import datetime
import json
import os
import struct
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import fal_client

ROOT = Path(__file__).parent
for line in (ROOT / ".env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

MODELS = {
    "hunyuan": ("hunyuan-3d/v3.6/image-to-3d", lambda u: {"image_url": u, "face_count": 80000, "enable_pbr": True, "texture_resolution": "2k"}),
    "tripo": ("tripo3d/h3.1/image-to-3d", lambda u: {"image_url": u, "face_limit": 50000, "texture_quality": "detailed", "pbr": True, "orientation": "align_image"}),
    "meshy": ("meshy/v7.1/image-to-3d", lambda u: {"image_url": u, "target_polycount": 50000, "enable_pbr": True, "pose_mode": "a-pose", "enable_rigging": True}),
    "rodin": ("fal-ai/hyper3d/rodin/v2.5", lambda u: {"image_urls": [u], "quality_mesh_option": "50K Triangle", "material": "PBR", "TAPose": True}),
    "trellis": ("fal-ai/trellis-2", lambda u: {"image_url": u, "decimation_target": 50000, "texture_size": 2048}),
}

# 依 fal 價目表（2026-12）用實際參數估價；fal 用量 API 要 admin key 才查得到實際帳單
COST = {
    "hunyuan-3d/v3.6/image-to-3d": lambda a: (0.60 if a.get("generate_type") == "Geometry" else 1.40) + (0.60 if a.get("view_images") else 0),
    "tripo3d/h3.1/image-to-3d": lambda a: (0.20 if a.get("texture") is False else 0.40 if a.get("texture_quality") == "detailed" else 0.30)
    + (0.20 if a.get("geometry_quality") == "detailed" else 0) + (0.05 if a.get("quad") else 0),
    "meshy/v7.1/image-to-3d": lambda a: 0.80 + (0.40 if a.get("should_texture", True) else 0)
    + (0.20 if a.get("enable_rigging") else 0) + (0.12 if a.get("enable_animation") else 0),
    "fal-ai/hyper3d/rodin/v2.5": lambda a: 0.40 + (0.80 if "HighPack" in str(a.get("addons")) else 0),
    "fal-ai/trellis-2": lambda a: {512: 0.25, 1024: 0.30, 1536: 0.35}[a.get("resolution", 1024)],
    "meshy/rigging": lambda a: 0.20 + (0.12 if a.get("enable_animation") else 0),
    "fal-ai/nano-banana-2": lambda a: 0.08 * a.get("num_images", 1),
}
LEDGER = ROOT / "costs.csv"


def log_cost(endpoint, args, note=""):
    """估價、寫進 costs.csv，回傳金額。"""
    usd = round(COST[endpoint](args), 2)
    new = not LEDGER.exists()
    with LEDGER.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "endpoint", "usd", "note"])
        w.writerow([datetime.datetime.now().isoformat(timespec="minutes"), endpoint, usd, note])
    return usd


def ledger_total():
    with LEDGER.open() as f:
        return round(sum(float(r["usd"]) for r in csv.DictReader(f)), 2)


def glb_urls(obj, key=""):
    """各家回傳格式不同：遞迴找所有 .glb 的 url，連同它所在的欄位名（如 rigged_character_glb）。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from glb_urls(v, key if k == "url" else k)
    elif isinstance(obj, list):
        for v in obj:
            yield from glb_urls(v, key)
    elif isinstance(obj, str) and obj.startswith("http") and ".glb" in obj:
        yield key.removesuffix("_glb"), obj


def run(name, image_url):
    endpoint, args = MODELS[name]
    try:
        result = fal_client.subscribe(endpoint, arguments=(a := args(image_url)))
    except Exception as e:  # 一家失敗不影響其他家（失敗不計費）
        return name, f"FAILED: {e}"
    usd = log_cost(endpoint, {k: v for k, v in a.items() if "url" not in k}, name)
    out = ROOT / "web/models"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False))
    urls = dict((url, key) for key, url in glb_urls(result))  # url 去重
    for i, (url, key) in enumerate(urls.items()):  # meshy 綁骨時還有 rigged / walking / running
        dest = out / (f"{name}.glb" if i == 0 else f"{name}-{key}.glb")
        urllib.request.urlretrieve(url, dest)
    if name == "tripo":
        fix_tripo(out / "tripo.glb")
    return name, f"${usd:.2f}", [f"{p} ({(out / p).stat().st_size // 1024} KB)" for p in sorted(os.listdir(out)) if p.startswith(name) and p.endswith(".glb")]


def fix_tripo(glb):
    """Tripo 輸出面朝 +X（orientation=align_image 無效）且貼圖 4K×3：根節點轉 -90°、貼圖縮到 2K。可重複執行。"""
    b = Path(glb).read_bytes()
    n = struct.unpack("<I", b[12:16])[0]
    j, rest = json.loads(b[20 : 20 + n]), b[20 + n :]
    for nd in j["nodes"]:
        if "mesh" in nd:
            nd.pop("matrix", None)
            nd["rotation"] = [0, -0.7071068, 0, 0.7071068]  # 繞 Y -90°：+X → +Z
    js = json.dumps(j, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    Path(glb).write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(js) + len(rest)) + struct.pack("<I4s", len(js), b"JSON") + js + rest)
    subprocess.run(["pnpm", "dlx", "@gltf-transform/cli", "resize", glb, glb, "--width", "2048", "--height", "2048"],
                   check=True, capture_output=True)


def rig(glb):
    """現成 glb → meshy/rigging → web/models/<名稱>-rigged.glb（含 walking / running）。"""
    name = Path(glb).stem + "-rigged"
    MODELS[name] = ("meshy/rigging", lambda u: {"model_url": u, "enable_animation": True})
    print(*run(name, fal_client.upload_file(glb)))
    print(f"累計花費 ${ledger_total():.2f}（costs.csv）")


if __name__ == "__main__":
    if sys.argv[1] == "--rig":  # python3 gen3d.py --rig web/models/tripo.glb
        sys.exit(rig(sys.argv[2]))
    image_url = fal_client.upload_file(sys.argv[1])
    names = sys.argv[2:] or list(MODELS)
    with ThreadPoolExecutor(len(names)) as pool:
        for res in pool.map(lambda n: run(n, image_url), names):
            print(*res, flush=True)
    print(f"累計花費 ${ledger_total():.2f}（costs.csv）")
