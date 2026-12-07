---
name: sound
description: 真录音效：去 Freesound 按下载量、评分人数和录音描述挑音效，默认只要 CC0，下好交给 adapters/sound.py 转 48k WAV 并登记出处。用户说"找个音效""换真音效""音效有 AI 味"时用。
---

# 真录音效（`sound`）

从 Freesound 挑真实录制的拟音与环境声，替换发闷、发假或"有 AI 味"的合成音效。默认只筛可商用、免署名的 **CC0**，下载时自动把来源和许可记进 `credits.json`，再交给 `adapters/sound.py` 转成 48 kHz 立体声 WAV 并登记到项目的 `04-assets/sources.json`。

## 什么时候用

- 画面里有明确的物理动作需要拟音（翻纸、划笔、落印、木桌轻敲、开关落锁、轻扫转场等），需要真实录制声音而不是合成音。
- 用户说"找个音效""换真音效""这个音效有 AI 味 / 太塑料了""去 Freesound 搜一个……"。
- 注意：只给画面中真正发生的物理动作配音，没有动作的硬切不要硬塞音效。

## 三步流程

### 第一步：把画面动作写成简短英文关键词

先对照 `05-edit/shots.md` 列出需要的动作，再把每个动作译成 2–4 个具体英文词（描述**材质 + 动作**，不要写抽象情绪）：

- 纸张滑动 / 翻页 → `"paper slide"`、`"page turn"`
- 签字笔书写 / 划勾 → `"pen writing paper"`、`"marker stroke"`
- 木头敲击 / 定调重音 → `"wooden click"`、`"wooden thud"`
- 轻量过渡气声 → `"soft whoosh"`
- 落锁 / 按钮清脆声 → `"metal latch click"`、`"mechanical switch"`

### 第二步：搜候选并按实录质量挑

用 `scripts/sfx.py freesound` 搜索（默认抓取前 3 页相关度结果，再按下载量从高到低排，默认只看 CC0）：

```bash
S=studioc/modules/05-edit/addons/sound/scripts/sfx.py

# 默认搜 CC0，输出试听链接与页面链接，顺便限制最长时长贴合镜头
python -X utf8 "$S" freesound "paper slide" -n 8 --max-dur 3 --urls

# CC0 实在没有合适候选时，再放宽到 CC BY（需保留署名）
python -X utf8 "$S" freesound "soft whoosh" --license by -n 6 --urls
```

### 第三步：下载原声并交接给 `adapters/sound.py`

挑定 `fs:<编号>` 后，下载到项目中间目录 `<项目>/05-edit/work/sfx_raw`，脚本会同时写入 `credits.json`（若为 CC BY 会在终端打出规范署名行）：

```bash
# 1. 下载高清试听 MP3 并写入 credits.json
python -X utf8 "$S" get <项目>/05-edit/work/sfx_raw fs:140463 fs:560352

# 2. 转成 48 kHz / 16-bit 立体声 WAV、去首静音防削波，并登记到 04-assets/sources.json
python -X utf8 studioc/adapters/sound.py ingest <项目> <项目>/05-edit/work/sfx_raw/fs_140463.mp3 \
  --id paper_slide --key fs:140463 --max-dur 0.6 --for l04,l09 --note "纸张轻滑桌面的真实拟音"
```

## 怎么挑

看列表行 `fs:<id>  ↓<下载量>  ★<评分>(<人数>)  <许可>  <时长>s  <名字> — <描述>` 时，按以下顺序筛：

1. **下载量和评分人数优先**：高下载量 + 较多评分人数且评分 ≥ 4.0，通常底噪干净、质感可靠。
2. **看描述里的录音设备和场景**：明确写出麦克风型号、近距录音、室内安静环境（如 Zoom H4n / Rode NTG / close mic / dry foley）的，比语焉不详的更稳；避开混有环境人声、混响过重或连续循环的一大段录音。
3. **时长贴合画面**：单次动作拟音优先选 0.3s–3s 的短片段（善用 `--max-dur`），少拿几分钟长录音硬裁。
4. **许可红线**：
   - **CC0**：免署名可商用，默认首选，直接用。
   - **CC BY**：可商用，但**必须保留署名**（下载时终端输出的 `"<名字>" by <作者> (freesound.org/s/<id>/), CC BY` 以及 `credits.json` 会随 `adapters/sound.py` 写入 `x_credit`，供发布阶段放进视频简介）。
   - **CC BY-NC（非商用）**：商用视频禁用。`sfx.py get` 默认直接拒绝下载 NC 音效（除非手动加 `--allow-nc` 仅用于非商用测试）。

## 常用命令速查

```bash
S=studioc/modules/05-edit/addons/sound/scripts/sfx.py

# 默认：CC0 + 前 3 页相关度按下载量降序取 8 条
python -X utf8 "$S" freesound "paper slide"

# 附带试听 MP3 和 Freesound 页面链接，并限制 2 秒以内
python -X utf8 "$S" freesound "wooden click" --max-dur 2 -n 5 --urls

# 按评分或最新排序；或翻到后续页（-p 4 从第 4 页起抓）
python -X utf8 "$S" freesound "whoosh" --license by --sort rating -n 5 --urls
python -X utf8 "$S" freesound "paper slide" -p 4 --pages 2 -n 8

# 批量下载选中编号（支持 fs:12345 或纯数字 12345）
python -X utf8 "$S" get <项目>/05-edit/work/sfx_raw fs:140463 fs:451411
```

思路参考 vibe-motion/sound
