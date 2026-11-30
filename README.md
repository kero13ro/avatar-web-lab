# avatar-web-lab

測試和開發可以在網站上渲染的 3D avatar。風格方向是 Blender 動畫短片那種風格化 3D：大眼睛、柔和的皮膚、冷色調場景配暖色的臉，再加上 rim light。

風格方向參考是 `參考圖/` 裡的 3 張動畫截圖：只放本機、不 commit，也不當作生成輸入。每張參考了哪些特徵，記在 [完成檔/prompts.md](完成檔/prompts.md)。

目前的成果是 `web/models/tripo-face.glb`。它是 Tripo 生成的模型，經過 Meshy 自動綁骨，修正了腿部權重，並加上 7 個表情 morph。在 three.js 裡可以走路、眨眼、張嘴。

## 需求

| 工具 | 版本（已驗證） | 用途 |
|---|---|---|
| Blender | 5.2.2 LTS（`brew install --cask blender`，`blender` 要在 PATH） | 修權重、加表情、第一版建模 |
| Python | 3.9+，加上 `pip install fal-client` | `gen3d.py` |
| pnpm | 10.x | 透過 `pnpm dlx @gltf-transform/cli` 縮小貼圖 |
| fal.ai API key | 寫在 `.env` 的 `FAL_KEY=`（已 gitignore） | 生成圖片與 3D 模型、綁骨（付費） |
| Chrome | 任一版本 | 看結果；headless 截圖驗證 |

## 流程

```
概念圖 (nano-banana-2)                     完成檔/*.png、prompt 存在 完成檔/prompts.md
  │  fal-image-gen skill，1:1 正面 A-pose
  ▼
image-to-3D (Tripo H3.1)                   gen3d.py → web/models/tripo.glb
  │  自動修正：根節點轉 -90°、貼圖 4K→2K
  ▼
自動綁骨 (meshy/rigging)                   gen3d.py --rig → tripo-rigged{,-walking,-running,-animation}.glb
  ▼
修腿部權重 (Blender)                       blender/fix_weights.py
  ▼
加表情 morph (Blender)                     blender/face_rig.py → tripo-face.glb
  ▼
three.js viewer                            web/index.html
```

一行指令跑完主力流程：`make tripo IMG=完成檔/<圖>.png`（付費，約 $0.72）。

## 指令

```bash
make help    # 列出所有指令
make serve   # http://localhost:8765
make gen     # [付費 ~$3.90] 同一張圖送 5 家 image-to-3D 比較
make tripo   # [付費 ~$0.72] 主力流程：Tripo → 綁骨 → 修權重 → 表情
make fix     # 只修腿部權重（綁骨後跑一次）
make face    # 只重做表情（免費）
```

## Viewer 參數

| 參數 | 例子 | 作用 |
|---|---|---|
| `m` | `?m=tripo-face` | 載入 `web/models/<m>.glb`；不給就用第一版的 `avatar.glb` |
| `yaw` | `&yaw=35` | 鏡頭繞目標旋轉的角度（看側臉用） |
| `set` | `&set=blink,mouthOpen` | 載入時直接套用表情 |

模型帶動畫時會自動播第一段。模型帶 morph 時，鏡頭會拉到臉部，右側列出每個表情的滑桿，並且每 2–5 秒自動眨眼一次。

## 五家 image-to-3D 比較（同一張概念圖，2026-12）

| 模型 | 臉 | 備註 | 價格 |
|---|---|---|---|
| **Tripo H3.1** | 最精緻 | 輸出面朝 +X，貼圖 4K（已自動修） | $0.40（HD 貼圖） |
| Meshy 7.1 | 好 | 可順便自動綁骨，附走路、跑步動畫 | $1.40（含綁骨） |
| Hunyuan 3.6 | 好，髮色比原圖淺 | 最貼近概念圖 | $1.40 |
| Rodin 2.5 | 最乾淨、柔和 | 頭髮細節少 | $0.40 |
| Trellis 2 | 糊、嘴唇變形 | 淘汰 | $0.30 |

## 花費

每次付費生成都要記帳。`gen3d.py` 會依 fal 價目表和實際送出的參數估價，印出單次和累計金額，並寫進 `costs.csv`。用 fal-image-gen 生圖不經過 `gen3d.py`，要手動補一列。fal 的用量 API 需要 admin key，所以目前只能估價；實際帳單看 fal 後台。到 2026-12-01 為止累計約 **$4.78**。

## 已知問題與下一步

- **臉側貼圖拉扯：** Tripo 只拿正面圖生成，臉側和背面的貼圖是推測出來的。下一步改用多視角：用 nano-banana 補畫側面和背面，再丟 `tripo3d/h3.1/multiview-to-3d`（約 $0.88）。
- **表情是直接拉皮膚做出來的：** 正面效果可以，斜角看有小瑕疵（眼角殘留眼白、看得到切口裡的牙齒）。`smile` 比較像抿嘴淺笑。要更好，得把眼睛和嘴巴改成可替換的貼圖，或做成獨立網格。
- **表情模型不會走路：** `tripo-face` 是靜態站姿。走路動畫在 `tripo-rigged-walking.glb`，兩者骨架名稱相同，可以在網頁端把 clip 套用過來。
- **還沒做：** lip-sync（嘴型對聲音）、idle 動畫、glb 壓縮（Draco 或 meshopt）、搬到 React Three Fiber。
