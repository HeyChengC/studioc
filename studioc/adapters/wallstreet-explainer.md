# wallstreet-explainer 的转换

- **归**：`05-edit · 主`（`kind: style`，华尔街式财经 / 科技解读短片风格；支持 `16:9` 横屏与 `9:16` 竖屏、真人口播与无人出镜双模式）
- **源仓库**：<https://github.com/HeyChengC/wallstreet-explainer>（以公开版核对，对应 `CHANGELOG.md` `v2.7.1` / `package.json` `1.0.0`）
- **转换脚本**：`adapters/wallstreet-explainer.py`（仅用 Python 标准库，包含 `prepare` / `pack` 两个子命令）
- **中间文件**：全部放 `05-edit/work/`
- **检查**：`python <studioc>/engine/studioc.py check <项目> 05 --deep`

---

## 一、调用前（Studio C `studio/1` → `05-edit/work/`）

`wallstreet-explainer` 的渲染器 `scripts/render.mjs` 直接以片子工程目录（`--dir`）作为本地 HTTP 根目录（禁止 `../` 越界读取），并没有 `film/` 子目录或 `assets/manifest.json`。转换映射如下：

| Studio C 标准文件 | `wallstreet-explainer` 工作区文件（`05-edit/work/`） | 转换要点 |
|---|---|---|
| `project.json`（`format.aspect`） | `index.html`、`film.css`、`lib/`、`assets/kit/` | 自动调用 `scripts/new_film.mjs <work>`（`9:16` 时自动加 `--vertical`；已有 `index.html` 时改跑 `--sync` 保留已写镜头表） |
| `02-script/script.json` | `script.json` | 保留 `lines`（`id`/`text`/`say`/`gap`/`bite`）与 `pre`；Studio C 顶层字符串 `title` 改存为 `x_title`（避免与原 skill 片名对象 `{"after","len"}` 冲突） |
| `03-voice/words.json` + `03-voice/voice.wav`（+ 可选 `03-voice/host.mp4`） | `timeline.json` + `voice/voice.wav`（+ 可选 `voice/host.mp4`） | `lines` 改名 `beats`，`chars` 由 `[字, 起, 止]` 转为 `[字, 起]` 并核对与 `text` 逐字等长；写入 `host: {"src": "voice/voice.wav", "offset": 0}` 供 `mix.py` 直接读取整条连续人声；有 `host.mp4` 时自动读取原片帧率写入 `fps`（加 `--extract-host` 可按原片帧率抽帧并登记 `assets/clips/counts.json`） |
| `04-assets/sources.json` + 素材文件 | `assets/img/`、`sfx/`、`assets/footage/`、`assets/assets_index.json` | 忽略 `x_unused: true`；`image` 拷入 `assets/img/`、`audio` 拷入 `sfx/`、`video` 拷入 `assets/footage/`（加 `--extract-clips` 可按 30fps 抽帧并更新 `assets/clips/counts.json`）；另生成 `assets/assets_index.json` 记录 `id → work_path` 映射供写镜头表与出处核对 |
| 字体目录（可选） | `fonts/` | 若原 skill 未配置 `fonts/` 或 `scripts/local.json`，通过 `--fonts-dir` 或环境变量 `WALLSTREET_FONTS_DIR` 自动拷入所需字体 |

### 执行准备命令

```bash
python <studioc>/adapters/wallstreet-explainer.py prepare <项目> \
  --skill <wallstreet-explainer目录> \
  [--aspect auto|16:9|9:16] \
  [--fonts-dir <字体目录>] \
  [--extract-host] [--extract-clips]
```

> 说明：再次修改稿子、配音或素材后可重复执行 `prepare`，脚本会自动对已有工程走 `--sync` 同步底层库并更新 `script.json`、`timeline.json`、`voice/` 与 `assets/`，不会覆盖你已经写好的 `film.js` 与 `sfx.json`（如需彻底重建加 `--reset`）。

---

## 二、怎么调用（按 `wallstreet-explainer` 原流程出片）

1. **先写分镜表**：按 Studio C 的 `references/shots-template.md` 写出 `<项目>/05-edit/shots.md`（七栏填全、起止首尾衔接、标明对应参考与哇点）。
2. **编写镜头表 `05-edit/work/film.js`**：
   - 横屏 `16:9` 参照 `<skill>/kit/README.md`（33 个标准场景 + `host.js` / `scenes_plus.js`）；
   - 竖屏 `9:16` 参照 `<skill>/kit/VERTICAL.md`（新片优先 `vp-` 精装组件 + `props` 道具）；
   - 所有时刻一律用 `'@句id'` / `'@句id:词'`，不写死秒数；
   - 素材路径指向 `assets/img/...` 或 `assets/clips/...`（见 `assets/assets_index.json`），正式成片中不得残留 `assets/kit/ph/` 占位图。
3. **镜头表自检与联系表审看**：
   ```bash
   node <skill>/scripts/render.mjs --dir <项目>/05-edit/work --check
   node <skill>/scripts/render.mjs --dir <项目>/05-edit/work --sheet
   ```
   改到 `--check` 零报错、所有提醒均合理，并打开 `05-edit/work/out/sheet.png` 逐镜核对画面与排版。
4. **逐帧渲染无声画面**：
   ```bash
   # 720p 预览（--h 始终指短边：横屏 1280x720，竖屏 720x1280）
   node <skill>/scripts/render.mjs --dir <项目>/05-edit/work --video --h 720 --workers 2
   # 1080p 成片（定稿后只渲一次：横屏 1920x1080，竖屏 1080x1920）
   node <skill>/scripts/render.mjs --dir <项目>/05-edit/work --video --h 1080 --workers 2
   ```
   > 提示：若 Playwright 装在其他目录而非 `<skill>/node_modules`，可在执行前设置环境变量 `PLAYWRIGHT_FROM=<含playwright的package.json路径>`；若未安装 Playwright Chromium，`render.mjs` 会自动回退本机 Edge。
5. **（可选）音效与混音**：
   ```bash
   # 合成 4 个免版权基础音效（whoosh_soft / whoosh_up / impact_low / tick_soft）
   python <skill>/scripts/sfx_synth.py <项目>/05-edit/work/sfx
   # 按 references/audio.md 与 examples/gold-rates/sfx.json 编写 05-edit/work/sfx.json，随后混音：
   python <skill>/scripts/mix.py <项目>/05-edit/work --check
   ```
   产出为 `05-edit/work/mix_master.wav`。若暂不加配乐与音效，可跳过本步，`pack` 会直接读取 `05-edit/work/voice/voice.wav`。

---

## 三、调用后（回写 Studio C 标准产物）

`wallstreet-explainer` 的 `render.mjs`（无声视频）与 `mix.py`（纯音频）默认不自动封装成片，且短片单遍 `loudnorm` 偶尔会偏离 `-14 ± 1 LUFS`。执行 `pack` 自动完成两遍精确响度归一与音画封装：

```bash
python <studioc>/adapters/wallstreet-explainer.py pack <项目> \
  [--visual out/visual_1080.mp4] \
  [--audio mix_master.wav] \
  [--out 05-edit/film.mp4]
```

- 自动寻找 `05-edit/work/out/visual_1080.mp4`（或 `visual_720.mp4`）与 `05-edit/work/mix_master.wav`（回退 `voice/voice.wav`）；
- 若响度偏离 `-14.0 ± 0.6 LUFS` 或真峰值 `> -1.4 dBFS`，自动执行两遍 `loudnorm`（目标 `-14.0 LUFS`、真峰值上限 `-1.8 dBTP`）再以 AAC 192k 封装输出 `05-edit/film.mp4`（多画幅时传 `--out 05-edit/film_9x16.mp4`）；
- 打印实测 `duration`、`width`、`height`、`lufs`、`true_peak_dbfs`、`black_frames`，按该结果与审美审片写出 `<项目>/05-edit/review.json`（含 `"spec": "studio/1"`、`"pass": true/false`、`"base"` 与 `"issues"`）。

---

## 四、验收检查

```bash
python <studioc>/engine/studioc.py check <项目> 05 --deep
```

确认退出码为 `0`（结果：通过），涵盖：分镜表七栏与时间衔接、成片存在且画幅匹配、响度在 `-14 ± 1 LUFS` 内、真峰值 `≤ -1 dBFS`、无意外 `> 0.5s` 黑屏、`review.json` 已通过。

---

## 五、依赖（`needs`）

接入 `registry.json` 时按安装位置填写路径（放进 `modules/05-edit/wallstreet-explainer` 时前缀写 `modules/05-edit/wallstreet-explainer`；在 agent skills 目录原地登记时前缀写 `../wallstreet-explainer`）：

- **核心必选（渲染 + 混音 + 音效合成）**：
  - `node>=18`
  - `ffmpeg`
  - `ffprobe`
  - `npm:<skill路径>`（安装 `playwright`）
  - `chromium:<skill路径>`（Playwright Chromium；缺省时 `render.mjs` 可回退本机 Edge）
  - `py:numpy`（`sfx_synth.py`、`motion_check.py`、`pick_accent.py`）
  - `py:PIL=Pillow`（`pick_accent.py`、`sheet.py`、`cut_img.py`）
- **可选扩展（按需启用）**：
  - `py:cv2=opencv-python`（运行 `motion_check.py`、`strip.py`、`matte_clean.py` 时需要）
  - `py:edge_tts=edge-tts`（若不走 Studio C `03-voice`，直接用原 skill `temp_voice.py` 时需要）
  - `py:faster_whisper=faster-whisper`（若直接用原 skill `host_timeline.py` 或 `temp_voice.py --asr` 时需要）
  - `py:yt_dlp=yt-dlp`（若直接用原 skill `footage.py` 找片下片时需要）
  - `onnxruntime` / `onnxruntime-gpu` + `isnet-general-use.onnx`（使用 `matte.py` / `cut_img.py` 抠像时需要）
- **字体（按 `kit/kit.css` `@font-face` 声明，需自行下载并注意授权）**：
  - `font:BebasNeue`（`BebasNeue-Regular.ttf`）
  - `font:AlimamaShuHeiTi`（`AlimamaShuHeiTi-Bold.ttf`）
  - `font:MiSans`（`MiSans-Regular/Medium/Semibold/Bold.ttf`）
  - `font:Montserrat`（`Montserrat-VF.ttf`、`Montserrat-Italic-VF.ttf`）
