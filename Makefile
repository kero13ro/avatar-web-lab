.PHONY: help serve gen tripo fix face check build preview

IMG ?= 完成檔/nano-banana-2-20261201-0021-2.png
M := web/models
RIGGED := $(M)/tripo-rigged.glb $(M)/tripo-rigged-walking.glb $(M)/tripo-rigged-running.glb $(M)/tripo-rigged-animation.glb

help: ## 列出指令
	@grep -E '^[a-z]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-8s %s\n", $$1, $$2}'

serve: ## 開 http://localhost:8765 看網頁渲染（?m=<模型>）
	python3 -m http.server 8765 -d web

gen: ## [付費 ~$3.90] IMG → 5 家 image-to-3D 比較
	python3 gen3d.py $(IMG)

tripo: ## [付費 ~$0.72] IMG → Tripo → 綁骨 → 修權重 → 表情（主力流程）
	python3 gen3d.py $(IMG) tripo
	python3 gen3d.py --rig $(M)/tripo.glb
	$(MAKE) fix face

fix: ## 修 tripo-rigged*.glb 腿部權重（綁骨後跑一次；重跑會再平滑一次）
	for f in $(RIGGED); do blender -b -P blender/fix_weights.py -- $$f $$f; done

face: ## tripo-rigged.glb → tripo-face.glb（表情 morph）
	blender -b -P blender/face_rig.py -- $(M)/tripo-rigged.glb $(M)/tripo-face.glb

check: ## 驗證：走路動畫側面 6 格 → blender/walk-check.png（關陰影）
	blender -b -P blender/preview_walk.py -- $(M)/tripo-rigged-walking.glb blender/walk-check.png
	rm -f blender/walk-check.png.tmp.png

build: ## 第一版：Blender 用 primitive 建模 → web/avatar.glb
	blender -b -P blender/build_avatar.py

preview: ## build 並算一張 blender/preview.png
	blender -b -P blender/build_avatar.py -- --preview
