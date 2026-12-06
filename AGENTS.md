# avatar-web-lab

讓 3D avatar 能在網站上渲染的實驗 repo。安裝、流程、指令、結果都在 [README.md](README.md)；這份只記 agent 需要知道的結構、規則，以及踩過的坑。

## 結構
- `gen3d.py`：呼叫 fal 的 image-to-3D 和綁骨服務（`--rig`）。輸出 `web/models/<名稱>.glb` 和原始回應 `<名稱>.json`（`--name` 可改輸出名，避免覆蓋主力），並估價寫進 `costs.csv`。端點沒有 `COST` 規則時，會在送出前就拒絕；任何一家失敗就 exit 1。`fix_tripo()` 會依端點（`tripo3d/`）自動修正方向和貼圖大小。
- `python3 gen3d.py --tame <glb...>`（`make tame`）：把法線 0.3、粗糙度 0.7、金屬 0 寫進 glb，並 prune 掉用不到的 ORM 貼圖。要在 `make face` 之後跑（face_rig 會重新匯出）；可以重複跑。
- `blender/fix_weights.py in out`：修 AI 自動綁骨的腿部權重。胯下以下只保留同側腿骨的權重，再做平滑；離大腿骨超過 `THIGH_RADIUS` 的頂點（寬鬆衣服的下擺）不動。
- `blender/face_rig.py in out [preview前綴]`：加 7 個表情 morph。眨眼是把眼睛區域壓扁；嘴巴是沿唇線切開網格，補上口腔和上牙。開頭的 `CALIB` 依檔名前綴選座標（`tripo`、`v2`），換模型要加一組新的（做一張正交正面渲染加格線來量）。
- `blender/preview_walk.py in.glb out.png [n]`：驗證用。從側面渲染走路動畫 n 格並拼成一條；固定關掉陰影，鏡頭跟著 Hips 走（`make check`）。
- `blender/build_avatar.py`：第一版，用 primitive 拼的佔位角色，只當作流程範例。
- `web/index.html`：three.js（importmap 走 CDN，不需要 build）。打光是 RoomEnvironment 加上暖色 key light 和冷色 rim light，tone mapping 用 AgX。有載入進度條（Pages 會 gzip，百分比封頂 99%）；已掛 MeshoptDecoder。
- `.github/workflows/pages.yml`：push main 時把 `web/` 部署到 GitHub Pages（https://kero13ro.github.io/avatar-web-lab/ ，repo 已公開）。checkout 要 `lfs: true`，否則部署出去的是 LFS 指標檔。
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
- **headless Chrome 截圖：** 要用 `--timeout=40000`（真實時間）。`--virtual-time-budget` 等不到大貼圖解碼完；macOS 也沒有 `timeout` 指令。大檔案偶爾還是會在載入完成前就截圖，空白時重截一次即可。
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

## 主力與下一步
- 主力是 v2（多視角、兩腿分開，`make mv`）。新模型要確實比 v2 好，並排比對過，才能換掉主力；`tripo*` 保留當對照，不覆蓋。
- 現階段只做分析和免費調整，不重產。下一步是頭髮分件，見 README 的「下一步」。

- **`web/index.html` 的 rim light：** 第 41 行註解把 `rim.position.set(3, 2, -4)` 吃掉了，rim 一直在預設位置（正上方）。現在的打光是在這個狀態下調的，修正前要重新看截圖。

## 刻意簡化（ponytail）
- 表情是直接拉皮膚做出來的，沒有獨立的眼皮和嘴唇網格。品質上限見 README 的「已知問題」。
- viewer 沒有 build 工具，也沒有框架。要嵌進正式網站時再搬去 React Three Fiber。
- glb 沒有壓縮（v2-face 約 6MB，Pages 上要載 ~8 秒）。實測「`gltf-transform webp --quality 85` 再 `meshopt`」：v2-face 6.37→0.74 MB、v2-rigged-walking 4.15→0.71 MB，斜角截圖看不出差異，morph 與動畫正常（順序反過來 webp 會解掉 meshopt，反而變大；`resize` 也會）。要做就放在 Pages workflow 裡壓，repo 的 glb 不動，因為 Blender 匯入器不支援 meshopt。viewer 已有解碼器。
- 只做估價，沒有對帳。要對帳需要 fal admin key。
