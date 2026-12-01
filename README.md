# avatar-web-lab

測試和開發可以在網站上渲染的 3D avatar。風格方向是 Blender 動畫短片那種風格化 3D：大眼睛、柔和的皮膚、冷色調場景配暖色的臉，再加上 rim light。

風格方向參考是 `參考圖/` 裡的 3 張動畫截圖：只放本機、不 commit，也不當作生成輸入。每張參考了哪些特徵，記在 [完成檔/prompts.md](完成檔/prompts.md)。

目前的主力是 `web/models/v2-face.glb`（走路是 `v2-rigged-walking.glb`）。它用正面、側面、背面三張概念圖，透過 Tripo 多視角生成，經過 Meshy 自動綁骨，再加上 7 個表情 morph，材質也調成適合網頁的設定。在 three.js 裡可以走路、眨眼、張嘴。舊的主力 `tripo-face.glb` 保留下來當對照。

## 需求

| 工具 | 版本（已驗證） | 用途 |
|---|---|---|
| Blender | 5.2.2 LTS、5.3.0（`brew install --cask blender`；`blender` 要在 PATH，用 wrapper script，不要用 symlink） | 修權重、加表情、第一版建模 |
| Python | 3.9+，加上 `pip install fal-client` | `gen3d.py` |
| pnpm | 10.x | 透過 `pnpm dlx @gltf-transform/cli` 縮小貼圖、prune |
| fal.ai API key | 寫在 `.env` 的 `FAL_KEY=`（已 gitignore） | 生成圖片與 3D 模型、綁骨（付費） |
| Chrome | 任一版本 | 看結果；headless 截圖驗證 |

## 流程

```
概念圖 正面 (nano-banana-2)                完成檔/*.png、prompt 存在 完成檔/prompts.md
  │  fal-image-gen skill，1:1、A-pose、兩腿分開
  ▼
側面、背面 (nano-banana-2/edit)            輸入 = 正面圖；側面要真正 90°（角色左側）
  ▼
多視角轉 3D (Tripo H3.1 multiview)         gen3d.py 正面,左側,背面 tripo-mv → web/models/v2.glb
  │  自動修正：根節點轉 -90°、貼圖 4K→2K
  ▼
自動綁骨 (meshy/rigging)                   gen3d.py --rig → v2-rigged{,-walking,-running,-animation}.glb
  │  先 make check 看走路；兩腿分開時不用 fix_weights
  ▼
加表情 morph (Blender)                     blender/face_rig.py → v2-face.glb（座標看 CALIB）
  ▼
材質寫進 glb                               gen3d.py --tame（法線 0.3、粗糙度 0.7、金屬 0）
  ▼
three.js viewer                            web/index.html
```

一行指令跑完主力流程：`make mv IMGS=正面.png,左側.png,背面.png NAME=<新名稱>`（付費，約 $0.72；概念圖另計 $0.24）。輸出檔名預設是 `v2*`，**不帶 `NAME` 會覆蓋現有主力**；之後 `make face tame check` 也都要帶同一個 `NAME`，換模型時還要在 `face_rig.py` 的 `CALIB` 加一組座標。任何一家生成失敗，流程會直接停下來，不會拿舊檔去付費綁骨。

## 指令

```bash
make help    # 列出所有指令
make serve   # http://localhost:8765
make gen     # [付費 ~$3.90] 同一張圖送 5 家 image-to-3D 比較
make mv      # [付費 ~$0.72] 主力流程：多視角 → 綁骨 → 表情 → 材質（預設 NAME=v2）
# 單獨跑多視角（front, left, back[, right]，2～4 張圖用逗號串接）[付費 $0.40]：
python3 gen3d.py 正面.png,左側.png,背面.png tripo-mv --name <名稱>
make fix     # 只修腿部權重（兩腿太近、綁骨有蹼時才用；只跑一次）
make face    # 只重做表情（免費）
make tame    # 把網頁用的材質設定寫進 glb（法線 0.3、粗糙度 0.7、金屬 0，免費）
make check   # 走路動畫側面 6 格 → blender/walk-check.png（關陰影，驗證腿部）
```

## Viewer 參數

| 參數 | 例子 | 作用 |
|---|---|---|
| `m` | `?m=tripo-face` | 載入 `web/models/<m>.glb`；不給就用主力 `v2-face`，`?m=` 空值是第一版的 `avatar.glb` |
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

每次付費生成都要記帳。`gen3d.py` 會依 fal 價目表和實際送出的參數估價，印出單次和累計金額，並寫進 `costs.csv`。用 fal-image-gen 生圖不經過 `gen3d.py`，要手動補一列。fal 的用量 API 需要 admin key，所以目前只能估價；實際帳單看 fal 後台。到 2026-12-01 為止累計約 **$5.74**（其中 v2 重出 $0.96）。

## 已知問題

以下以主力 v2 為準；舊 tripo 的臉側貼圖拉扯、大腿「蹼」，已經由多視角和兩腿分開站解決。
- **頭髮黏在臉上：** 頭髮和頭是同一層外殼，髮束邊緣跟臉頰、耳朵縫在一起。材質調整只能減輕交界的亮邊，形狀改不了。見下方「下一步」。
- **臉上的貼圖接縫：** 臉的左半邊（畫面右側）從眼下到下巴有一條直向的膚色接縫，應該是多視角貼圖拼接造成的。
- **材質取捨：** 為了壓掉頭髮交界的亮邊，法線強度降到 0.3、粗糙度固定 0.7，眼睛的 3D 反光因此變弱，細節也稍微變平。
  - 注意：Blender 預覽若開了陰影，大腿內側會出現顆粒雜訊。那是陰影取樣雜訊，不是模型問題，網頁也沒開陰影。`make check` 已經關掉陰影。
- **表情是直接拉皮膚做出來的：** 正面效果可以，斜角看有小瑕疵（閉眼時睫毛線下留一條眼白、張嘴的口腔是單色塊）。`smile` 比較像抿嘴淺笑。要更好，得把眼睛和嘴巴改成可替換的貼圖，或做成獨立網格。
- **表情模型不會走路：** `v2-face` 是靜態站姿。走路動畫在 `v2-rigged-walking.glb`，兩者骨架名稱相同，可以在網頁端把 clip 套用過來。
- **還沒做：** lip-sync（嘴型對聲音）、idle 動畫、glb 壓縮（meshopt 加 KTX2）、搬到 React Three Fiber。

## v2：多視角重出的經過（2026-12-01，實際花費 $0.96）

為了解決舊 tripo 的臉側貼圖和腿部問題，改用多視角、兩腿分開站重出，比對後換成主力。
- **沒有跑 `fix_weights`。** 兩腿分開之後，原始綁骨就沒有蹼了。拿副本試跑過，結果反而在大腿上剝出直條接縫，所以不跑。
- **表情：** `face_rig.py` 的 `CALIB["v2"]` 是重新量測的值，依檔名前綴自動選用，所以直接 `make face` 就好。
- **頭髮邊緣：** 頭髮和頭是同一層外殼（合併 UV 接縫頂點後只有 1 塊），髮束邊緣跟臉頰、耳朵縫在一起。法線貼圖在交界處有雜訊，所以 `make tame` 把法線強度 0.3、粗糙度固定 0.7、金屬度 0 直接寫進 glb，換到別的 renderer 也會生效；viewer 另外把 rim light 從 3.0 降到 1.2，並對舊的 tripo 檔案套用同樣的材質設定。v2 的 glb 都已經處理過。代價是眼睛的 3D 反光變弱、細節稍微變平。這只能減輕亮邊，頭髮黏住的形狀改不了。
- **頭髮分件的評估：** 依貼圖顏色切頭髮行不通，高光會漏選，眉毛和眼睛會被誤選，切完底下也沒有頭皮。可以低成本實測的是 fal 的 `tripo3d/tripo/segment`（輸入 `mesh_url`，價格待確認），但 Tripo 的分件類別裡沒有「頭髮」。品質最可控的是在 Blender 手工做髮片，或改走 VRoid／VRM。
- **比較圖：** `完成檔/v2-compare-*.png`，包含新舊臉部、走路、頭髮邊緣排除法、方案 A 前後對照、依顏色選頭髮的結果。

## 頭髮分件（2026-12-01 結案：事後分件不採用，主力維持 v2-face）

目標是讓頭髮成為獨立的 mesh，邊緣才不會黏在臉上，也能做擺動物理、和眼睛分開設材質。
1. **先低成本實測 `tripo3d/tripo/segment`：** 把 `v2.glb` 送進去，看頭髮會不會被切成獨立一件。價格要先確認，Tripo 的分件類別裡也沒有「頭髮」。
2. **切得出來：** 在 Blender 補頭皮和被遮住的臉頰，接進 `gen3d.py`，流程變成「轉 3D → 分件 → 綁骨」。
3. **切不出來：** 在 Blender 手工做髮片，貼在縮小頭髮的頭型上；或改走 VRoid／VRM。

依貼圖顏色從現有模型硬切已經試過，行不通，見上方「頭髮分件的評估」。

**2026-12-01 評估結果（$0）：** 規劃與付費實測提案見 [docs/hair-split-plan.md](docs/hair-split-plan.md)，量測見 [docs/hair-split-measure.md](docs/hair-split-measure.md)。結論：頭髮外殼比頭型厚約 6 cm，要縮殼就得補頭皮；單色髮片疊在原殼上反而更糟（PoC 已移除，程式在 commit f64f5b6）。之後各花 $0.40 實測（共 $0.80）：`hitem3d/hi3d/split` 能把頭髮切成獨立一件（涵蓋 98.7%，夾帶耳朵和脖子、沒有頭皮），`tripo3d/tripo/segment` 不行。結果見 plan 檔的「付費實測結果」。之後 `blender/hair_split.py`（$0）把耳朵、脖子分回臉、補頭皮、把髮緣往外推，輸出 `web/models/v2-hair-split.glb`（`?m=v2-hair-split`），做法與瑕疵見 plan 檔「補皮膚與髮緣」。

**結論：** 並排比對後，`v2-hair-split` 的整體外觀不如 `v2-face`，不換主力。Tripo 輸出的頭髮和臉是同一層殼，交界處的貼圖也是混著畫的，事後切開再推離髮緣，必然露出顏色不屬於任何一邊的面，只能減輕、無法勝過原殼。要讓頭髮真正不黏，必須在**生成階段**就讓頭髮是獨立的一件（有自己的形狀與貼圖），那需要重新生成（付費），留待之後決定。`v2-seg-*`、`v2-hair-split` 與相關腳本只留作紀錄。
