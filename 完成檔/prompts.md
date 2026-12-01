# 概念圖 prompt

## 風格方向參考（`參考圖/`，已 gitignore，只放本機）
三張是使用者提供的動畫截圖，**只作為風格方向，不可當作生成輸入**（不能傳 `--ref`，不能走 edit 端點），否則角色會變成原作的翻版。出處和授權未確認，所以不 commit。

| 檔案 | 參考的部分 |
|---|---|
| `style-01-alien-girl-hoodie.png` | 角色比例（大頭、大眼）、深色粗上睫毛、短鮑伯頭、尖耳朵、寬鬆過大的毛衣、柔和的 SSS 皮膚、冷色背景配暖色的臉 |
| `style-02-officer-closeup.png` | 表情細節：下垂的眼瞼、眉形、微張的嘴；頭髮的高光和分束；室內暗色調打光 |
| `style-03-interrogation-two-shot.png` | 場景氣氛：低調的冷綠和藍灰色環境光、rim light 勾出輪廓、桌面反光；包頭髮型的側面輪廓 |

我們的角色是**原創**，只取上面這些風格特徵；刻意不帶觸角、毛衣上的字樣和徽章等原作角色的辨識元素。

## nano-banana-2-20261201-0021-{1,2}.png
fal-image-gen skill，`--model nano-banana-2 --aspect 1:1 --num 2`（$0.16）。採用 `-2`（尖耳明顯、頭身比較 Q）。

```
Original character concept for a 3D model turnaround: a cute stylized young woman, full body, standing in a relaxed A-pose, arms slightly away from body, facing the camera directly, front view, centered, entire figure visible head to feet. Stylized 3D animated film look like a modern Blender short film: soft subsurface skin, large expressive brown eyes with thick dark upper lashes, small nose, small mouth, short messy dark-brown bob haircut with uneven bangs, slightly pointed elf-like ears. Wearing an oversized light-gray crewneck sweater with long sleeves covering the hands, dark shorts, simple sneakers. Clean plain light-gray studio background, soft even lighting, no shadows on background, no props, no text, no logo.
```

image-to-3D 用的概念圖：1:1、正面、A-pose、全身入鏡、乾淨背景。比例別用 skill 預設的 16:9。

## 下一輪草稿（已於 v2 生成，見下節）
重點：**兩腿分開站**（大腿內側不能黏在一起），並補上側面和背面。

正面（text-to-image，1:1）：沿用上面的 prompt，把 `standing in a relaxed A-pose, arms slightly away from body` 換成：
```
standing in a neutral A-pose with feet shoulder-width apart and a clear gap between the thighs, arms angled about 30 degrees away from the body, palms facing inward
```

側面和背面（edit 端點，輸入 = 正面圖，各 1 張）：
```
Same character, same outfit, same proportions and colors, same plain light-gray studio background. Exact 90-degree side view (left profile), full body head to feet, same neutral A-pose with feet shoulder-width apart. Orthographic-like camera at chest height, no perspective distortion.
```
```
Same character, same outfit, same proportions and colors, same plain light-gray studio background. Exact back view, full body head to feet, same neutral A-pose with feet shoulder-width apart. Orthographic-like camera at chest height.
```
注意：要是真正 90° 的側面。3/4 角度送進多視角模型，會生成扭曲的網格。

## v2：nano-banana-2-20261201-1340.png ＋ edit-1340／1341
照上面「下一輪草稿」原文生成，沒有另外修改（$0.24）。
- 正面 `nano-banana-2-20261201-1340.png`：text-to-image，`--aspect 1:1 --num 1`，用的是原 prompt 把 A-pose 那句換掉的版本。兩條大腿之間有明顯空隙。袖子沒有蓋住手，對綁骨反而比較好。
- 側面 `nano-banana-2-edit-20261201-1340.png`：edit 端點，輸入是正面圖，用側面 prompt。角色面向畫面左邊，看到的是**角色的左側**，對應 multiview 的 `left`。
- 背面 `nano-banana-2-edit-20261201-1341.png`：edit 端點，輸入是正面圖，用背面 prompt。

轉 3D：`python3 gen3d.py 正面,側面,背面 tripo-mv --name v2`，順序是 [front, left, back]。
