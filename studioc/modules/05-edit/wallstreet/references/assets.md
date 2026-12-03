# 05-edit 素材消费、抽帧与抠像指南

> 边界说明：找图、找视频（B站/YouTube）、下载片段、新闻网页截图与找 BGM 全部由 Studio C `04-assets`（`media` + `mediaclip` + `medianews` + `mediabgm`）完成并登记在 `04-assets/sources.json`。
> **05-edit 不重新下载素材、不另抓新闻网页。** 缺真素材或发现占位图无法替换时，记录在 `05-edit/review.json` 退回 `04-assets`（`back_to: "04-assets"`）。

## 1. 直接消费 `04-assets/`

- `render.mjs` 渲染 Studio C 项目时，会自动把 `<项目>/04-assets/` 只读挂载到 `/04-assets/`，因此 `05-edit/work/film.js` 里**不需要把图片拷贝进 `work/`**，直接写项目相对路径即可：
  - `img: '04-assets/photos/buffett.png'`
  - `img: '04-assets/news/cnbc_rate.png'`
  - 或通过 `F.asset('<sources.json 里的 id>')` 读取（由 `05-edit/work/sources_map.json` 自动映射）。
- **新闻原文荧光笔坐标**：`04-assets/addons/medianews` 生成的截图保存在 `04-assets/news/<名>.png`（视口 1600×1000，2 倍像素即 3200 宽），坐标保存在 `04-assets/news/news.json`。`new_film.mjs` 会把它带进 `sources_map.json`，在 `film.js` 里可用 `F.newsInfo('<名>')` 读取，直接填进 `article` / `desk` 的 `hl` 参数。
- **授权与占位底线**：
  - 正式片严禁保留 `assets/kit/ph/` 占位图（R8）。
  - 所有上屏素材须在 `04-assets/sources.json` 有出处记录，且在 `05-edit/shots.md` 的「素材来源」栏写清。

## 2. 本地抽帧（`scripts/extract_clips.py`）

Playwright 逐帧渲染不使用 `<video>`（避免解码抖动与寻帧漂移），而是用确定性的 JPEG 帧序列（`05-edit/work/assets/clips/<名>/%04d.jpg` + `counts.json`）：

- **真人口播抽帧（必须按原片帧率抽）**：
  ```bash
  python scripts/extract_clips.py host <项目>
  ```
  会自动读取 `03-voice/host.mp4` 的原生帧率（如 24/25/30fps）和宽高，抽到 `05-edit/work/assets/clips/host/`，并把 `host` 帧数写进 `counts.json`、把 `fps/w/h` 同步进 `timeline.json`。绝不要把 24fps 口播硬抽成 30fps（否则每 5 帧重复一帧，人一动就顿）。
- **实拍片段抽帧（来自 `04-assets/video/`）**：
  ```bash
  python scripts/extract_clips.py clip <项目> <clip名> <sources_id或视频路径> --from 12.5 --dur 3.0 [--zoom 1.15 --ax 0.5 --ay 0.4]
  ```
  - `--zoom` / `--ax` / `--ay` 用来裁掉原片角落的台标或底部烧录字幕。
  - 入点与出点应落在同一个镜头内（切点在 04 阶段由 `mediaclip` 的 `footage.py scenes` 查过）；出点不要压在切点上，否则停帧时会露出下一镜头。

## 3. 单图抠像（`scripts/cut_img.py`）

用于竖屏 `vp-person` 当事人立绘、竖屏 `props` 透明道具、横屏静态人物 `person`：

```bash
python scripts/cut_img.py <项目>/04-assets/photos/person.jpg <项目>/05-edit/work/assets/img/person_cut.png [最长边，默认 1400]
```

使用本机 `isnet-general-use.onnx` 模型（不联网），输出透明背景 PNG 到 `05-edit/work/assets/img/`。

## 4. 实拍逐帧抠人（`scripts/matte.py` → `matte_clean.py` → `matte_despill.py`）

用于横屏 `host`（挂墙、身后换世界）、竖屏 `v-host-num`（数字在身后）及横屏 `person` 活人抠像：

1. **逐帧抠像**：
   ```bash
   python scripts/matte.py <项目>/05-edit/work/assets/clips/host <项目>/05-edit/work/assets/cut/host [--m isnet-general-use] [--from 1 --to 999]
   ```
   - `matte.py` 会先提示「可疑切点」（相邻帧均值差 > 12），如有切点用 `--from` 跳过。
   - GPU（`onnxruntime-gpu`）约 0.25 秒/帧；无独显走 CPU 会较慢，短片段适用。
2. **清理与头肩中心跟踪**（必跑）：
   ```bash
   python scripts/matte_clean.py <项目>/05-edit/work/assets/cut/host [--cut-left 0.16] [--cut-right 0.2]
   ```
   - 去除零碎细线、椅背、麦架，并写出每帧平滑后的头肩中心 `cx` 与头顶 `top` 到 `box.json`。
3. **去色边溢色**（蓝幕/绿幕/彩色背景反光渗入软边时用）：
   ```bash
   python scripts/matte_despill.py <项目>/05-edit/work/assets/cut/src <项目>/05-edit/work/assets/cut/src_dsp --check 100
   python scripts/matte_despill.py <项目>/05-edit/work/assets/cut/src <项目>/05-edit/work/assets/cut/src_dsp --choke 2 --feather 1.5 --spill 6 --spill-ch b
   ```

## 5. 竖屏强调色提取（`scripts/pick_accent.py`）

竖屏 `vpro` 组件需要一个取自画面（而不是盲目用金色）的主强调色：

```bash
python scripts/pick_accent.py <项目>/05-edit/work/assets/clips/host/0060.jpg
```

无口播时传入主图。避开脚本标记为肤色/木头色的候选，将选中的色号填进 `KIT_VPRO.theme({accent: '#...'})`。
