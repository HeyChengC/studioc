# comic-scroll-explainer 的转换

- **归**：`05-edit` · 主（`kind: "style"`）
- **画幅**：固定 `9:16`（`1080×1920`，30 fps），适合竖屏长漫画人文解说短片；纯配音驱动（无人出镜）。
- **机械转换脚本**：`adapters/comic-scroll-explainer.py`（仅用 Python 标准库 + `ffmpeg`/`ffprobe`）

## 调用前（Studio C 标准文件 → `05-edit/work/`）

执行机械预处理，将 `02-script/script.json`、`03-voice/words.json`、`04-assets/sources.json` 转为 `comic-scroll-explainer` 工程结构：

```bash
python <studioc>/adapters/comic-scroll-explainer.py prep <项目> \
  --theme sea \
  [--film-tokens <单片色板.json>] \
  [--accent #d8b44a --accent-dark #a88428 --accent-light #ead9a0]
```

这一步自动完成：
1. **工程模板**：复制 `<skill>/engine/index.html` 到 `05-edit/work/film/index.html`；合并 `<skill>/tokens.json` 与单片 `film` 色板（第二强调色）写入 `05-edit/work/film/tokens.json`。
2. **字幕与时间轴**：直接读取 `03-voice/words.json` 的逐字时间 `chars`（跳过原仓库需要 GPU 的 `scripts/align_subs.py`），按每行 `≤ 14` 字、意群断句、提前 `0.2s`、首尾无缝相接规则生成：
   - `05-edit/work/voice/chars.json`（逐字起止，给导演排动作事件用）
   - `05-edit/work/voice/subs.json`（带 `first_char_t`、`a`、`b`、`s`、`line_id`）
   - `05-edit/work/film/subs.js`（以及写入 `film.js` 的 `SUBS` 内联数组；注意 `engine/qy.js` 不等待自定义 `fetch`，字幕应内联在 `film.js` 中）。
3. **素材清点与搬运**：读取 `04-assets/sources.json`（跳过 `x_unused: true`），将 `kind: "image"` 的透明 PNG 复制到 `05-edit/work/film/assets/`，自动量取像素宽高写入 `05-edit/work/film/assets_manifest.json`（即 `Q.film({ assets: ... })` 所需格式）；音频素材登记到 `05-edit/work/audio/audio_manifest.json`。
4. **工程脚手架**：若 `05-edit/work/film/film.js` 尚不存在，生成含精确 `dur`、`A`、`SUBS` 的初始 `film.js`；若已存在，可通过 `--inject-film` 仅更新 `STUDIO_SUBS` / `STUDIO_ASSETS` 标记段，不覆盖手写镜头逻辑。

## 怎么调用

按 `<skill>/SKILL.md`、`style-card.md`、`engine/ENGINE.md` 与 `references/production.md` 执行创作与渲染：

1. **导演分镜表**：对照 `05-edit/work/voice/subs.json` 的真实开口时刻 `first_char_t` 与 `<studioc>/references/shots-template.md`，写出标准 `05-edit/shots.md`（七栏填全、起止首尾衔接、标明对应参考与哇点）。
2. **编写长漫画页**：在 `05-edit/work/film/film.js` 中用 `Q` / `QK` / `QC` 编写每一页格子、镜头关键帧 `CAM`（停、甩、停）、甩镜速度线 `K.whipLines`、动作与标注。
3. **可选预演与自查**（`<skill>` 默认为 `<studioc>/modules/05-edit/comic-scroll-explainer`）：
   ```bash
   python <skill>/engine/render.py <项目>/05-edit/work/film --safe --sheet 12
   python <skill>/engine/render.py <项目>/05-edit/work/film --det
   python <skill>/engine/render.py <项目>/05-edit/work/film --size 720
   ```
4. **正式渲染 1080p 画面**：
   ```bash
   python <skill>/engine/render.py <项目>/05-edit/work/film
   ```
   产出无声 1080×1920 30 fps 成片 `05-edit/work/film/renders/raw.mp4`。如需导出构件音效触发时刻，可追加 `--events`（输出到 `05-edit/work/film/audio/events.json`）。

> 注意：`engine/render.py` 固定以 `channel="chrome"` 启动本机 Google Chrome 进行逐帧截图，且默认单路软件渲染以保证跨帧确定性。渲染完毕后会自动关闭浏览器进程；内存紧张时不要使用 `--jobs`。

## 调用后（渲染产出 → `05-edit/film.mp4`）

原仓库默认音轨响度参考为 `-17 dBFS RMS`，不符合 Studio C `-14 ± 1 LUFS`、真峰值 `≤ -1 dBFS` 底线。使用转换脚本 `post` 子命令合入人声（及可选配乐）、执行两遍 EBU R128 响度归一并回写标准成片：

```bash
python <studioc>/adapters/comic-scroll-explainer.py post <项目> \
  [--bgm <项目>/04-assets/<配乐文件> --bgm-db -19] \
  [--target-lufs -14.0 --target-tp -1.5]
```

这一步自动完成：
1. 读取 `05-edit/work/film/renders/raw.mp4` 与 `03-voice/words.json` 指向的 `03-voice/voice.wav`（如指定 `--bgm`，按默认 `-19 dB` 压在人声下方并在片尾渐弱）；
2. 对混音执行两遍 `ffmpeg loudnorm` 归一到 `-14.0 LUFS`、真峰值 `≤ -1.5 dBFS`；
3. 无损复用视频流（`-c:v copy`）+ 48 kHz AAC 192 kbps 封装到 `05-edit/film.mp4`（`-movflags +faststart`），输出实测时长、分辨率、LUFS、真峰值与黑帧数到 `05-edit/work/post_metrics.json`。

随后按 Studio C 规范结合视觉自查与 `post_metrics.json` 填写 `05-edit/review.json`。

## 中间文件

- 一律放在 `05-edit/work/` 下（`work/film/`、`work/voice/`、`work/audio/`、`work/meta.json`、`work/post_metrics.json`），不污染原 skill 目录与项目其他模块目录。

## 检查

```bash
python <studioc>/engine/studioc.py check <项目> 05 --deep
```

## 依赖（`needs`）

- 必需：`ffmpeg`、`ffprobe`、`{"need": "py:playwright", "hint": "engine/render.py 使用 channel=\"chrome\" 启动本机 Google Chrome，需确认系统已装 Chrome"}`、`py:PIL=Pillow`、`py:numpy`、`py:scipy`
- 字体：全部 4 套 OFL 开源字体（Noto Sans SC、站酷快乐体、霞鹜文楷、Lora）已随仓库打包在 `engine/fonts/`，无需额外系统字体依赖。
- 可选（仅脱离 Studio C 独立运行原仓库脚本时需要）：`scripts/align_subs.py` 需 `faster-whisper` + `librosa`（Studio C 已由 `03-voice` 提供 `words.json`，走本转换层不需要）；`scripts/gen_assets.py` / `gen_me.py` 需外部环境变量 `QY_IMG` 指向生图脚本。
