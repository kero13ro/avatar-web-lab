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

一行指令跑完主力流程：`make tripo IMG=完成檔/<圖>.png`（付費，約 $0.72）。輸出檔名預設是 `tripo*`，會覆蓋現有主力；要保留對照組就加 `NAME=v2`，之後 `make fix face check NAME=v2` 也都要帶同一個 `NAME`。任何一家生成失敗，流程會直接停下來，不會拿舊檔去付費綁骨。

## 指令

```bash
make help    # 列出所有指令
make serve   # http://localhost:8765
make gen     # [付費 ~$3.90] 同一張圖送 5 家 image-to-3D 比較
make tripo   # [付費 ~$0.72] 主力流程：Tripo → 綁骨 → 修權重 → 表情
# 多視角（front, left, back[, right]，2～4 張圖用逗號串接）[付費 $0.40]：
python3 gen3d.py 正面.png,左側.png,背面.png tripo-mv --name v2
make fix     # 只修腿部權重（綁骨後跑一次）
make face    # 只重做表情（免費）
make tame    # 把網頁用的材質設定寫進 glb（法線 0.3、粗糙度 0.7、金屬 0，免費）
make check   # 走路動畫側面 6 格 → blender/walk-check.png（關陰影，驗證腿部）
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

## 已知問題

- **臉側貼圖拉扯：** Tripo 只拿正面圖生成，臉側和背面的貼圖是推測出來的。
- **腿部小瑕疵：** 膝蓋彎曲時前方有細摺痕，胯下和短褲交界有小尖角。根源是概念圖兩腿站得太近，生成時大腿內側黏在一起；之前的大腿「蹼」也是同一個原因，目前靠 `fix_weights.py` 補救。
  - 注意：Blender 預覽若開了陰影，大腿內側會出現顆粒雜訊。那是陰影取樣雜訊，不是模型問題，網頁也沒開陰影。`make check` 已經關掉陰影。
- **表情是直接拉皮膚做出來的：** 正面效果可以，斜角看有小瑕疵（眼角殘留眼白、看得到切口裡的牙齒）。`smile` 比較像抿嘴淺笑。要更好，得把眼睛和嘴巴改成可替換的貼圖，或做成獨立網格。
- **表情模型不會走路：** `tripo-face` 是靜態站姿。走路動畫在 `tripo-rigged-walking.glb`，兩者骨架名稱相同，可以在網頁端把 clip 套用過來。
- **還沒做：** lip-sync（嘴型對聲音）、idle 動畫、glb 壓縮（meshopt 加 KTX2）、搬到 React Three Fiber。

## v2：多視角重出結果（2026-12-01，實際花費 $0.96，分支 `feat/v2-multiview`）

照下面「下一輪」的步驟跑完，主要產物是 `v2-face.glb` 和 `v2-rigged-walking.glb`。
- **沒有跑 `fix_weights`。** 兩腿分開之後，原始綁骨就沒有蹼了。拿副本試跑過，結果反而在大腿上剝出直條接縫，所以不跑。
- **表情：** `face_rig.py` 的 `CALIB["v2"]` 是重新量測的值，依檔名前綴自動選用，所以直接 `make face NAME=v2` 就好。
- **頭髮邊緣：** 頭髮和頭是同一層外殼（合併 UV 接縫頂點後只有 1 塊），髮束邊緣跟臉頰、耳朵縫在一起。法線貼圖在交界處有雜訊，所以 `make tame` 把法線強度 0.3、粗糙度固定 0.7、金屬度 0 直接寫進 glb，換到別的 renderer 也會生效；viewer 另外把 rim light 從 3.0 降到 1.2，並對舊的 tripo 檔案套用同樣的材質設定。v2 的 glb 都已經處理過。代價是眼睛的 3D 反光變弱、細節稍微變平。這只能減輕亮邊，頭髮黏住的形狀改不了。
- **頭髮分件的評估：** 依貼圖顏色切頭髮行不通，高光會漏選，眉毛和眼睛會被誤選，切完底下也沒有頭皮。可以低成本實測的是 fal 的 `tripo3d/tripo/segment`（輸入 `mesh_url`，價格待確認），但 Tripo 的分件類別裡沒有「頭髮」。品質最可控的是在 Blender 手工做髮片，或改走 VRoid／VRM。
- **比較圖：** `完成檔/v2-compare-*.png`，包含新舊臉部、走路、頭髮邊緣排除法、方案 A 前後對照、依顏色選頭髮的結果。
- **已知問題：** 臉的左半邊（畫面右側）從眼下到下巴有一條直向的膚色接縫，應該是多視角貼圖拼接造成的。閉眼時，睫毛線下面會留一條眼白。

## 下一輪：用完整流程重出（預估約 $1.00）

一次解決臉側貼圖和腿部問題。完整的優化建議和來源，看[流程說明頁](https://claude.ai/artifact/1UGo2mkCY6ijrHULFEFTHD)（私人連結）。

1. **概念圖（正面）：** 沿用 `完成檔/prompts.md` 的 prompt，改成**兩腿分開站**（雙腳約與肩同寬，大腿之間看得到空隙），手臂維持 A-pose。（$0.08）
2. **側面、背面：** 用 nano-banana edit 端點，以第 1 步的正面圖當輸入，畫出**真正 90° 的側面**和背面。同一個角色、同樣服裝、同樣的白背景。（$0.16）
3. **多視角轉 3D：** `tripo3d/h3.1/multiview-to-3d`。要先在 `gen3d.py` 加上這個端點，參數名和價格要先用 fal 的 OpenAPI 和價目頁確認。（約 $0.40）
4. **綁骨 → 修權重 → 表情：** `python3 gen3d.py --rig web/models/<新名稱>.glb`，接著 `make fix face NAME=<新名稱>`。表情座標要對新模型重新校準。（$0.32）
5. **驗證：** 用 `make check` 看走路；用 viewer 的 `?yaw=±35` 和 `?set=blink,mouthOpen` 看臉。並排比對舊版截圖，確認確實改善了才換成主力。
