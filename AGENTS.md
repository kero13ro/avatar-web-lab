# avatar-web-lab

讓 3D avatar 能在網站上渲染的實驗 repo。安裝、流程、指令、結果都在 [README.md](README.md)；這份只記 agent 需要知道的結構、規則，以及踩過的坑。

## 結構
- `gen3d.py`：呼叫 fal 的 image-to-3D 和綁骨服務（`--rig`）。輸出 `web/models/<名稱>.glb` 和原始回應 `<名稱>.json`（`--name` 可改輸出名，避免覆蓋主力），並估價寫進 `costs.csv`。端點沒有 `COST` 規則時，會在送出前就拒絕；任何一家失敗就 exit 1。`fix_tripo()` 會依端點（`tripo3d/`）自動修正方向和貼圖大小。
- `python3 gen3d.py --tame <glb...>`（`make tame`）：把法線 0.3、粗糙度 0.7、金屬 0 寫進 glb，並 prune 掉用不到的 ORM 貼圖。要在 `make face` 之後跑（face_rig 會重新匯出）；可以重複跑。
- `blender/fix_weights.py in out`：修 AI 自動綁骨的腿部權重。胯下以下只保留同側腿骨的權重，再做平滑；離大腿骨超過 `THIGH_RADIUS` 的頂點（寬鬆衣服的下擺）不動。
- `blender/face_rig.py in out [preview前綴]`：加 7 個表情 morph。眨眼是把眼睛區域壓扁；嘴巴是沿唇線切開網格，補上口腔和上牙。開頭的 `CALIB` 依檔名前綴選座標（`tripo`、`v2`），換模型要加一組新的（做一張正交正面渲染加格線來量）。
- `blender/preview_walk.py in.glb out.png [n]`：驗證用。從側面渲染走路動畫 n 格並拼成一條；固定關掉陰影，鏡頭跟著 Hips 走（`make check`）。
- `blender/build_avatar.py`：第一版，用 primitive 拼的佔位角色，只當作流程範例。
- `web/index.html`：three.js（importmap 走 CDN，不需要 build）。打光是 RoomEnvironment 加上暖色 key light 和冷色 rim light，tone mapping 用 AgX。
- `完成檔/`：概念圖和 `prompts.md`（含每張風格參考圖取了哪些特徵）。
- `參考圖/`：使用者提供的 3 張動畫截圖，**只作風格方向**，已 gitignore、不 commit。

## 規則
- **每次付費生成都要回報花費**，包含單次和累計。透過 `gen3d.py` 跑的會自動記帳；用 fal-image-gen 生圖要手動在 `costs.csv` 補一列（nano-banana-2 每張 $0.08）。新增付費端點時，要先在 `gen3d.py` 的 `COST` 裡加上它的價格規則。
- 跑大批付費任務之前，先報預估金額。
- **`參考圖/` 不能當作生成輸入。** fal-image-gen skill 的慣例是，提到「參考圖」就把這個資料夾的圖全部傳給 `--ref`，這裡要違反這個慣例。那三張只作風格方向，拿去當輸入會做出原作角色的翻版。風格要寫進 prompt 文字，可以沿用 `完成檔/prompts.md` 的寫法。
- `fix_weights` 每份綁骨檔只跑一次：權重剝離可以重複執行，但平滑每跑一次就會再疊加一次。
- 驗證要看圖，不能只看 log：Blender 預覽（`face_rig.py` 的第 3 個參數）或 headless Chrome 截圖，正面和斜角（`?yaw=35`）都要看。

## 踩過的坑
- **Tripo 方向：** 輸出面朝 +X，參數 `orientation=align_image` 沒有效果，要改根節點轉 −90°。
- **Tripo 貼圖：** 三張都是 4K，headless Chrome 解碼不完，所以縮到 2K。這兩件事都由 `fix_tripo()` 處理。
- **假金屬反光：** AI 模型的金屬度貼圖有雜訊，皮膚會出現白色金屬反光。viewer 載入時一律把 `metalness` 設成 0。
- **同名骨頭：** 綁骨模型常有一根骨頭叫 `Head`。viewer 取景只認名為 `Head` 的 **mesh**。
- **表情預設值：** Blender 匯出 shape key 時，會把當前值寫成 glTF 的 `mesh.weights`。匯出前要全部歸零，否則 three.js 一載入就是所有表情全開。
- **眨眼衰減：** 衰減要平緩。試過「眼寬內完全閉合、外側快速衰減」，剪切太大會撕出三角面。也不要用法線硬性排除頂點，同樣會撕裂。
- **口腔位置：** 要放在嘴唇範圍內皮膚最靠後的位置之後，否則斜角看會穿出臉頰。量 `y` 時要排除後腦勺（只取 `y < FRONT_Y`）。
- **headless Chrome 截圖：** 要用 `--timeout=40000`（真實時間）。`--virtual-time-budget` 等不到大貼圖解碼完；macOS 也沒有 `timeout` 指令。大檔案常在載入完成前就截圖，空白時要重截（v2-seg 系列要 3～8 次；加 `--virtual-time-budget=30000` 一起用比較穩），可以用 PIL 檢查亮度範圍自動重試。
- **Claude in Chrome：** 這個 session 連到的 Chrome 不在本機，打不開 localhost，驗證要用本機的 headless Chrome。
- **Blender 預覽的陰影：** 太陽光陰影在大腿內側這類被遮擋的區域，會產生顆粒狀的取樣雜訊，看起來像模型壞掉。驗證渲染一律關陰影（網頁也沒開）。判斷瑕疵來源要逐一排除：只看貼圖顏色（workbench）→ 素模 → 拔法線貼圖 → 固定粗糙度 → 關陰影。
- **根位移：** 走路動畫帶根位移，固定鏡頭會拍到別條腿或拍出畫面，鏡頭要跟著 `Hips` 骨頭走。
- **概念圖兩腿太近：** 生成時大腿內側會黏在一起，造成綁骨「蹼」、膝蓋摺痕、胯下尖角。下次概念圖要兩腿分開站。
- **Subsurface：** glTF 不會帶 Principled 的 Subsurface，皮膚的通透感由 web 端的打光補足。
- **Blender 的 PATH：** 不要用 symlink 把 `Blender.app/Contents/MacOS/Blender` 連到 PATH。Blender 會照 symlink 的位置去找內建 Python，然後報 `No module named 'encodings'`。要改用 `exec` 真實路徑的 wrapper script。
- **兩腿分開的模型不要跑 `fix_weights`：** v2 的原始綁骨本來就乾淨，跑了反而會在大腿上剝出直條接縫。跑之前要先 `make check` 看原始綁骨。
- **multiview 的 `left`：** 指的是角色的左側，也就是角色在畫面裡面向左邊。`image_urls` 的順序固定是 front, left, back, right。
- **`face_rig.py` 換模型：** 在 `CALIB` 加一組值，key 是檔名前綴（`v2-rigged.glb` 對到 `v2`）。tripo 那組不要改。
- **頭髮和臉是同一層外殼：** Tripo 輸出的模型是單一 mesh、單一材質。頭髮邊界的亮邊來自法線貼圖的雜訊，加上低粗糙度的反光，調 viewer 只能減輕。要讓頭髮真正分開，得在生成時分件，或手做頭髮。不要從現有模型依貼圖顏色硬切。
- **單色髮片蓋不過原殼：** 原殼貼圖烘了陰影，疊上單色 plane 髮片看起來像灰色碎片，髮根也照樣黏臉（PoC 已移除，見 commit f64f5b6）。手工髮片要有 alpha 髮絲貼圖並縮殼，不是加幾片就好。
- **Hi3D split 的頂點色：** `hitem3d/hi3d/split` 輸出帶分件除錯色 `COLOR_0`，three.js 會乘進貼圖，要先拿掉（`blender/seg_export_hair.py`）。它是原網格依面切開，不補頭皮；`tripo3d/tripo/segment` 不會把頭髮分出來（整顆頭一件）。
- **加獨立 mesh 的順序：** face → 加 mesh → tame。Blender 重新匯出會把材質預設值洗掉。新 mesh 不能命名為 `Head`。

- **glTF 匯入的 mesh 座標不是世界座標：** 節點帶 Y-up→Z-up 旋轉，`me.vertices` 的局部座標和 `matrix_world` 後不同；量測前先 `me.transform(matrix_world)`（`hair_split.py` 的 `load()`）。
- **UV 縫會撕髮緣：** 匯入的 mesh 在 UV／法線縫有重複頂點，位移要先依座標焊接後算，同位置的頂點才會動得一樣。
- **匯入的材質帶 Hi3D 的 Mix(COLOR_0)：** 只刪頂點色，材質會變黑；要重建 Skin／Hair 材質。
- **切線歸屬要依貼圖重分：** Hi3D 切出來的邊有膚色面留在 Hair、深色髮束面留在 Head，推髮緣前先在切線兩側 3 圈內依貼圖亮度重分（`refine_cut`），否則推出來會露出鋸齒淺邊；只推髮色頂點。
- **髮緣推太多會皺：** `push` ≥ 0.008（歸一化尺度）側邊髮束開始撕碎面，目前 0.005。
- **headless Chrome 的空白判定：** 頁面有 nav 按鈕，整張亮度範圍不能拿來判空白，要裁中間區域；viewer 有 `?zoom=0.8` 拉近倍率（`v2-hair-split` 的 Head 比 v2-face 的取景框大）。

## 主力與下一步
- 主力是 v2（多視角、兩腿分開，`make mv`）。新模型要確實比 v2 好，並排比對過，才能換掉主力；`tripo*` 保留當對照，不覆蓋。
- 現階段只做分析和免費調整，不重產。頭髮分件已結案：事後分件（Hi3D split＋補皮膚＋推髮緣）外觀不如 v2-face，不採用；要分件得在生成階段做（重產，付費，要先問）。見 README 的「頭髮分件」。

## 刻意簡化（ponytail）
- 表情是直接拉皮膚做出來的，沒有獨立的眼皮和嘴唇網格。品質上限見 README 的「已知問題」。
- viewer 沒有 build 工具，也沒有框架。要嵌進正式網站時再搬去 React Three Fiber。
- glb 沒有壓縮（v2-face 約 6MB）。上線前再跑 `gltf-transform optimize`，viewer 也要對應加上 meshopt 或 Draco 的解碼器。
- 只做估價，沒有對帳。要對帳需要 fal admin key。
