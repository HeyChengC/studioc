# sound 的转换（`github:vibe-motion/sound`）

- **归**：`05-edit · 外接（addon）`（项目配方写成 `"05-edit": {"main": "<风格>", "addons": ["sound"]}`）
- **原 skill 路径**：`modules/05-edit/addons/sound/`（保留上游文件不动；纯 Python 标准库，另需 `ffmpeg`/`ffprobe` 做格式转码与包络测量）

## 调用前

1. 读本项目的 `05-edit/shots.md`，只为**画面中真实发生的物理动作**列音效需求（书写、划叉、滑纸、切割、落锁、撞闸、沉重定调等），无动作硬切不加音。
2. 把每个动作转成简洁英文关键词（如 `"pen writing paper"`、`"paper slide"`、`"wooden click"`、`"wooden thud"`、`"soft whoosh"`）。
3. 默认只检索 `--license cc0`（免署名可商用）；确无合适 CC0 才放宽到 `--license by`（必须保留署名，交由 `08-publish` 写进简介）；**商用视频严禁 BY-NC**。

## 怎么调用

```bash
S=studioc/modules/05-edit/addons/sound/scripts/sfx.py

# 1. 搜索候选（--urls 输出试听链接；按下载量、评分数和录音设备描述筛选）
python -X utf8 "$S" freesound "pen writing paper" --license cc0 -n 8 --urls

# 2. 并行下载选中的 fs:<ID> 到项目中间目录
python -X utf8 "$S" get <项目>/05-edit/work/sfx_raw fs:565206 fs:444431
```

网络超时排查见原 skill `references/local-setup.md`（使用当前终端的 HTTP/HTTPS 代理）。

## 调用后（转回 `studio/1` 标准格式）

上游 `sound` 下载的是 Freesound 原始 mp3（且写入 `~/.cache/sfx-sources/index.json` 元数据），未转 48 kHz WAV，也未登记到 `04-assets/sources.json`。用配套脚本 `adapters/sound.py` 一步完成转码、去首尾静音、防削波（≤ -1.2 dBTP）与登记：

```bash
python -X utf8 studioc/adapters/sound.py ingest <项目> <项目>/05-edit/work/sfx_raw/fs_565206.mp3 \
  --id pen_write --key fs:565206 --max-dur 0.48 --for l06,l08 --note "纸笔特写拟音"
```

它会：
1. 用 `ffmpeg` 将原始音频转为 48 kHz / 16-bit 立体声 PCM WAV，裁掉开头静音、按 `--max-dur` 修整尾音并加短淡入淡出、真峰值控制在 `-1.2 dBTP` 以内，输出到 `<项目>/04-assets/audio/sfx/<id>.wav`；
2. 从 `~/.cache/sfx-sources/index.json` 自动读出 Freesound 标题、作者、原始链接 `https://freesound.org/s/<id>/` 与许可证，写入 `<项目>/04-assets/sources.json`（`kind: "audio"`；若为 CC BY 自动补全 `x_credit` 供 `08-publish` 署名）；
3. 风格 skill（如 `lawbrief`、`wallstreet`）在 `05-edit/work/timeline.json` 的 `audio.sfx` 或组件 `props` 中直接引用 `04-assets/audio/sfx/<id>.wav`（或由风格内置 `_sfx/` 调用）。

## 中间文件与检查

- 中间下载的原始 mp3 放 `<项目>/05-edit/work/sfx_raw/`；
- 最终入库 WAV 放 `<项目>/04-assets/audio/sfx/` 并记入 `04-assets/sources.json`；
- 检查：`python studioc/engine/studioc.py check <项目> 04` 与 `python studioc/engine/studioc.py check <项目> 05 --deep`。
