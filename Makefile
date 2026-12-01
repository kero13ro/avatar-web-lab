.PHONY: help serve gen mv fix face tame check build preview

IMG ?= 完成檔/nano-banana-2-20261201-0021-2.png
# v2 front, left, back (multiview order); NAME=v2 is the current main model
IMGS ?= 完成檔/nano-banana-2-20261201-1340.png,完成檔/nano-banana-2-edit-20261201-1340.png,完成檔/nano-banana-2-edit-20261201-1341.png
NAME ?= v2
M := web/models
R := $(M)/$(NAME)-rigged
RIGGED := $(R).glb $(R)-walking.glb $(R)-running.glb $(R)-animation.glb

help: ## 列出指令
	@grep -E '^[a-z]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-8s %s\n", $$1, $$2}'

serve: ## 開 http://localhost:8765 看網頁渲染（?m=<模型>）
	python3 -m http.server 8765 -d web

gen: ## [付費 ~$3.90] IMG → 5 家 image-to-3D 比較
	python3 gen3d.py $(IMG)

mv: ## [付費 ~$0.72] IMGS → Tripo 多視角 → 綁骨 → 表情 → 材質（輸出 NAME*.glb，預設 v2 = 主力）
	python3 gen3d.py $(IMGS) tripo-mv --name $(NAME)
	python3 gen3d.py --rig $(M)/$(NAME).glb
	$(MAKE) face tame

fix: ## 修 NAME-rigged*.glb 腿部權重（綁骨後跑一次；重跑會再平滑一次）
	for f in $(RIGGED); do blender -b -P blender/fix_weights.py -- $$f $$f; done

face: ## NAME-rigged.glb → NAME-face.glb（表情 morph）
	blender -b -P blender/face_rig.py -- $(M)/$(NAME)-rigged.glb $(M)/$(NAME)-face.glb

tame: ## 材質寫進 glb：法線 0.3、粗糙度 0.7、金屬 0（免費；可重複跑）
	python3 gen3d.py --tame $(filter-out %_armature.glb,$(wildcard $(R)*.glb)) $(M)/$(NAME)-face.glb

check: ## 驗證：走路動畫側面 6 格 → blender/walk-check.png（關陰影）
	blender -b -P blender/preview_walk.py -- $(M)/$(NAME)-rigged-walking.glb blender/walk-check.png
	rm -f blender/walk-check.png.tmp.png

build: ## 第一版：Blender 用 primitive 建模 → web/avatar.glb
	blender -b -P blender/build_avatar.py

preview: ## build 並算一張 blender/preview.png
	blender -b -P blender/build_avatar.py -- --preview
