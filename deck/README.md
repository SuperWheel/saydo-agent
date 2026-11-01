# 答辩 PPT 源文件

由 [docs/08-PPT大纲.md](../docs/08-PPT大纲.md) 用 ppt-master 制作：15 页正文 + 2 页备用问答，16:9，讲稿在演讲者备注。交付物是 `言行SayDo-答辩PPT.pptx` / `.pdf`，放在 `dist/submission/`（不入库）。

| 路径 | 内容 |
|---|---|
| `scripts/capture_shots.cjs` | 按[演示视频脚本](../docs/09-演示视频脚本.md)顺序，在隔离环境里截真实产品画面（430×900，3 倍密度） |
| `scripts/prepare_images.py` | 把截图裁成 PPT 用图，写进 `saydo_defense_ppt169_20261101/images/` |
| `scripts/gen_pages.py` | 生成 P14 竞品矩阵、P16/P17 备用问答的 SVG |
| `scripts/postprocess_pptx.py` | 导出后处理：主题东亚字体改回苹方；加宽不换行文本框，避免 LibreOffice 折行 |
| `saydo_defense_ppt169_20261101/` | ppt-master 项目：`design_spec.md`、`spec_lock.md`、`svg_output/`（每页 SVG）、`notes/total.md`（讲稿）、`icons/` |

## 重新生成

1. 截图。用隔离后端和临时库，**不要**读本地 `.env`、不要碰 `data/dev.db` 和 8000/5173 端口：

   ```bash
   cd apps/api && SAYDO_ENV_FILE=/nonexistent DATABASE_URL=sqlite:////tmp/saydo-ppt.db DEMO_DATE=2026-10-30 LLM_ENABLED=false WECOM_BOT_ID= WECOM_BOT_SECRET= DEMO_MODE=true uv run uvicorn app.main:app --host 127.0.0.1 --port 8791
   ```

   ```bash
   cd apps/web && API_BASE=http://127.0.0.1:8791 npx vite --port 5191 --strictPort
   ```

   ```bash
   node deck/scripts/capture_shots.cjs
   ```

   截完停掉两个服务，删掉 `/tmp/saydo-ppt.db*`。

2. 裁图：`python3 deck/scripts/prepare_images.py`

3. 导出（`SKILL` 为 ppt-master 技能目录）：

   ```bash
   P=deck/saydo_defense_ppt169_20261101
   python3 $SKILL/scripts/svg_quality_checker.py $P --canonical-authoring --stage final --json
   python3 $SKILL/scripts/total_md_split.py $P
   python3 $SKILL/scripts/finalize_svg.py $P
   python3 $SKILL/scripts/svg_to_pptx.py $P
   python3 deck/scripts/postprocess_pptx.py $P/exports/saydo_defense_<时间戳>.pptx 言行SayDo-答辩PPT.pptx
   ```

4. PDF：Homebrew 版 LibreOffice 走 fontconfig，默认看不到系统字体（中文会丢）。用一个只列系统字体目录的临时 `fonts.conf`：

   ```bash
   FONTCONFIG_FILE=/path/to/fonts.conf soffice --headless --convert-to pdf 言行SayDo-答辩PPT.pptx
   ```

   `fonts.conf` 里 `<dir>` 写 `/System/Library/Fonts`、`/System/Library/Fonts/Supplemental`、`/Library/Fonts` 和苹方所在目录（`find /System/Library/AssetsV2 -name PingFang.ttc`）。导出后用 `pymupdf` 查字体，应只有 PingFangSC 与 Arial。
