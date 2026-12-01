"""同一張概念圖 → fal 上多家 image-to-3D 並行生成 → web/models/<名稱>.glb

用法：python3 gen3d.py 完成檔/xxx.png [名稱 ...] [--name 輸出名]   （不給名稱 = 全跑；--name 只能配一家）
多視角：python3 gen3d.py front.png,left.png,back.png tripo-mv --name v2   （順序 front, left, back, right；2～4 張）
綁骨：python3 gen3d.py --rig web/models/tripo.glb   → tripo-rigged*.glb
分件：python3 gen3d.py --split web/models/v2.glb    → v2-seg-tripo.glb、v2-seg-hi3d.glb（各 $0.40）
材質：python3 gen3d.py --tame web/models/v2*.glb      → 法線 0.3、粗糙度 0.7、金屬 0（免費，本機）
任何一家失敗就 exit 1，讓 make 停下來。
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
for line in (ROOT / ".env").read_text().splitlines() if (ROOT / ".env").exists() else []:
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

MODELS = {
    "hunyuan": ("hunyuan-3d/v3.6/image-to-3d", lambda u: {"image_url": u, "face_count": 80000, "enable_pbr": True, "texture_resolution": "2k"}),
    "tripo": ("tripo3d/h3.1/image-to-3d", lambda u: {"image_url": u, "face_limit": 50000, "texture_quality": "detailed", "pbr": True}),
    "tripo-mv": ("tripo3d/h3.1/multiview-to-3d", lambda u: {"image_urls": u, "face_limit": 50000, "texture_quality": "detailed", "pbr": True}),
    "meshy": ("meshy/v7.1/image-to-3d", lambda u: {"image_url": u, "target_polycount": 50000, "enable_pbr": True, "pose_mode": "a-pose", "enable_rigging": True}),
    "rodin": ("fal-ai/hyper3d/rodin/v2.5", lambda u: {"image_urls": [u], "quality_mesh_option": "50K Triangle", "material": "PBR", "TAPose": True}),
    "trellis": ("fal-ai/trellis-2", lambda u: {"image_url": u, "decimation_target": 50000, "texture_size": 2048}),
}

# 依 fal 價目表（2026-12）用實際參數估價；fal 用量 API 要 admin key 才查得到實際帳單
TRIPO_COST = lambda a: ((0.20 if a.get("texture") is False else 0.40 if a.get("texture_quality") == "detailed" else 0.30)
                        + (0.20 if a.get("geometry_quality") == "detailed" else 0) + (0.05 if a.get("quad") else 0))
MULTIVIEW = {"tripo-mv"}
COST = {
    "hunyuan-3d/v3.6/image-to-3d": lambda a: (0.60 if a.get("generate_type") == "Geometry" else 1.40) + (0.60 if a.get("view_images") else 0),
    "tripo3d/h3.1/image-to-3d": TRIPO_COST,
    "tripo3d/h3.1/multiview-to-3d": TRIPO_COST,  # same price table as image-to-3d
    "meshy/v7.1/image-to-3d": lambda a: 0.80 + (0.40 if a.get("should_texture", True) else 0)
    + (0.20 if a.get("enable_rigging") else 0) + (0.12 if a.get("enable_animation") else 0),
    "fal-ai/hyper3d/rodin/v2.5": lambda a: 0.40 + (0.80 if "HighPack" in str(a.get("addons")) else 0),
    "fal-ai/trellis-2": lambda a: {512: 0.25, 1024: 0.30, 1536: 0.35}[a.get("resolution", 1024)],
    "meshy/rigging": lambda a: 0.20 + (0.12 if a.get("enable_animation") else 0),
    "fal-ai/nano-banana-2": lambda a: 0.08 * a.get("num_images", 1),
    "tripo3d/tripo/segment": lambda a: 0.40,  # $0.01/unit; Tripo bills segmentation as 40 credits (upper bound)
    "hitem3d/hi3d/split": lambda a: 0.40,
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


def run(name, image_url, out_name=None):
    endpoint, args = MODELS[name]
    out_name = out_name or name
    if endpoint not in COST:  # fail before paying, not after
        return out_name, f"FAILED: no COST rule for {endpoint}"
    try:
        result = fal_client.subscribe(endpoint, arguments=(a := args(image_url)))
    except Exception as e:  # 一家失敗不影響其他家（失敗不計費）
        return out_name, f"FAILED: {e}"
    out = ROOT / "web/models"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{out_name}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False))
    usd = log_cost(endpoint, {k: v for k, v in a.items() if "url" not in k}, out_name)
    urls = dict((url, key) for key, url in glb_urls(result))  # url 去重
    for i, (url, key) in enumerate(urls.items()):  # meshy 綁骨時還有 rigged / walking / running
        dest = out / (f"{out_name}.glb" if i == 0 else f"{out_name}-{key}.glb")
        urllib.request.urlretrieve(url, dest)
    if endpoint.startswith("tripo3d/") and endpoint.endswith("-to-3d"):  # segment input is already fixed
        fix_tripo(out / f"{out_name}.glb")
    return out_name, f"${usd:.2f}", [f"{p} ({(out / p).stat().st_size // 1024} KB)" for p in sorted(os.listdir(out)) if p.startswith(out_name) and p.endswith(".glb")]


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


def tame_material(glb):
    """Bake web-friendly material defaults into the glb so any renderer gets them, not just our viewer.

    Hair and head are one shell; the normal map is noisy along the hairline and the roughness map
    makes hair glossy, which shows jagged highlights. Metalness maps are noise on stylized skin.
    Idempotent.
    """
    b = Path(glb).read_bytes()
    n = struct.unpack("<I", b[12:16])[0]
    j, rest = json.loads(b[20 : 20 + n]), b[20 + n :]
    for m in j.get("materials", []):
        if "normalTexture" in m:
            m["normalTexture"]["scale"] = 0.3
        pbr = m.setdefault("pbrMetallicRoughness", {})
        if pbr.pop("metallicRoughnessTexture", None) is not None:
            pbr["roughnessFactor"] = 0.7
        pbr["metallicFactor"] = 0
    js = json.dumps(j, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    Path(glb).write_bytes(struct.pack("<4sII", b"glTF", 2, 20 + len(js) + len(rest)) + struct.pack("<I4s", len(js), b"JSON") + js + rest)
    # drop the now-unused ORM texture; keep leaf nodes (bone tips) intact
    subprocess.run(["pnpm", "dlx", "@gltf-transform/cli", "prune", glb, glb, "--keep-leaves", "true"],
                   check=True, capture_output=True)


def rig(glb):
    """現成 glb → meshy/rigging → web/models/<名稱>-rigged.glb（含 walking / running）。"""
    name = Path(glb).stem + "-rigged"
    MODELS[name] = ("meshy/rigging", lambda u: {"model_url": u, "enable_animation": True})
    res = run(name, fal_client.upload_file(glb))
    print(*res)
    print(f"累計花費 ${ledger_total():.2f}（costs.csv）")
    return 1 if res[1].startswith("FAILED") else 0


SPLITTERS = {
    "seg-tripo": ("tripo3d/tripo/segment", lambda u: {"mesh_url": u}),
    "seg-hi3d": ("hitem3d/hi3d/split", lambda u: {"mesh_url": u, "model": "general", "level": "high", "export_format": "glb"}),
}


def split(glb):
    """現成 glb → 兩家分件服務並行 → web/models/<名稱>-seg-{tripo,hi3d}.glb。"""
    MODELS.update(SPLITTERS)
    url, stem = fal_client.upload_file(glb), Path(glb).stem
    with ThreadPoolExecutor(len(SPLITTERS)) as pool:
        results = list(pool.map(lambda n: run(n, url, f"{stem}-{n}"), SPLITTERS))
    for res in results:
        print(*res, flush=True)
    print(f"累計花費 ${ledger_total():.2f}（costs.csv）")
    return 1 if any(r[1].startswith("FAILED") for r in results) else 0


if __name__ == "__main__":
    if sys.argv[1] == "--split":  # python3 gen3d.py --split web/models/v2.glb
        sys.exit(split(sys.argv[2]))
    if sys.argv[1] == "--rig":  # python3 gen3d.py --rig web/models/tripo.glb
        sys.exit(rig(sys.argv[2]))
    if sys.argv[1] == "--tame":  # python3 gen3d.py --tame web/models/v2*.glb (free, local)
        for g in sys.argv[2:]:
            tame_material(g)
            print(g, f"{Path(g).stat().st_size // 1024} KB")
        sys.exit(0)
    argv, out_name = sys.argv[1:], None
    if "--name" in argv:
        i = argv.index("--name")
        out_name = argv[i + 1]
        del argv[i : i + 2]
    names = argv[1:] or [n for n in MODELS if n not in MULTIVIEW]
    if out_name and len(names) != 1:
        sys.exit("--name 只能配一家模型")
    images = argv[0].split(",")
    if (len(images) > 1) != all(n in MULTIVIEW for n in names):
        sys.exit(f"多張圖只能配多視角模型 {sorted(MULTIVIEW)}，多視角模型也必須給多張圖")
    if len(images) > 4:
        sys.exit("多視角最多 4 張圖")
    urls = [fal_client.upload_file(i) for i in images]
    image_url = urls if len(urls) > 1 else urls[0]
    failed = False
    with ThreadPoolExecutor(len(names)) as pool:
        for res in pool.map(lambda n: run(n, image_url, out_name), names):
            print(*res, flush=True)
            failed |= res[1].startswith("FAILED")
    print(f"累計花費 ${ledger_total():.2f}（costs.csv）")
    sys.exit(1 if failed else 0)
