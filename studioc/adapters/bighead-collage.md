# bighead-collage 的转换

- **归**：`05-edit · 主`（`kind: style`，9:16 竖屏大头剪贴人物短片，适合 15–60 秒讲一个大人物的反常事或一生；**横屏、真人口播出镜、纯数据图表片不用这个风格**）
- **仓库**：<https://github.com/HeyChengC/bighead-collage>
- **中间文件**：全部放 `<项目>/05-edit/work/`，不改动原 Skill 目录
- **转换脚本**：`adapters/bighead-collage.py`（仅用 Python 标准库 + `ffmpeg`/`ffprobe`）
- **检查**：`python <studioc>/engine/studioc.py check <项目> 05 --deep`

---

## 调用前（Studio C `studio/1` → `05-edit/work/`）

执行一键转换脚本：

```bash
python <studioc>/adapters/bighead-collage.py prepare <项目> [--skill <bighead-collage目录>]
```

（当 Skill 装在 `<studioc>/modules/05-edit/bighead-collage` 或 `<studioc>/../bighead-collage` 时可省略 `--skill`。）

脚本会自动完成以下纯机械映射：

1. **脚手架**：从原 Skill 的 `scripts/` 复制 `stage.js`、`acts.js`、`look.css` 及自带三款开源字体（`Anton-Regular.ttf`、`NotoSansSC-VF.ttf`、`SmileySans-Oblique.ttf`）到 `05-edit/work/a/`，生成 `05-edit/work/index.html`；若 `05-edit/work/scene.js` 尚不存在则写入起手模板（已有 `scene.js` 时默认保留，不覆盖）。
2. **稿子**：`02-script/script.json` → `05-edit/work/script.json`（补 `aspect`、`pre: 0.0`，`x_gap` 映射为 `gap`，保留 `say`）。
3. **配音与时间轴**：`03-voice/words.json` + `03-voice/voice.wav` → `05-edit/work/timeline.json` + `05-edit/work/voice/main.wav` + 逐句切片 `voice/<id>.wav`：
   - `lines` 改名为 `beats`；
   - `chars` 从 `[字, 起, 止]` 转为 `[字, 起]`，并对齐确保与 `text` 逐字等长（供 `STAGE.at(id, 词)` 与 `STAGE.captions()` 精确索引）；
   - 写入 `"voice_track": "voice/main.wav"`（使 `mix.py` 直接整条使用 Studio C 正式/临时配音，不重拼不变速）和 `"aspect"`（取自 `project.json` 的 `format.aspect`，默认 `"9:16"`）。
4. **素材**：`04-assets/sources.json`（跳过 `x_unused: true` 的条目）：
   - `kind: "image"` 复制到 `05-edit/work/img/<id>.<ext>`；若源文件旁存在同名锚点文件 `<stem>.json`，同步复制到 `05-edit/work/img/<id>.json` 供 `ACTS.person()` 使用；
   - `kind: "audio"` 复制到 `05-edit/work/sfx/<id>.<ext>`；
   - 自动汇总写出 `05-edit/work/SOURCES.txt` 与 `05-edit/work/assets_manifest.json`。

---

## 怎么调用（按原 Skill 流程渲染，工作目录为 `05-edit/work/`）

设 `<skill>` 为 `bighead-collage` 根目录（默认 `<studioc>/modules/05-edit/bighead-collage`），`<work>` 为 `<项目>/05-edit/work`：

1. **分镜表（Studio C 强校验）**：对照原 Skill 的 `SKILL.md`、`style-card.md`、`references/mapping.md`、`references/taste.md` 与 Studio C 的 `references/shots-template.md`，写出 `<项目>/05-edit/shots.md`（定舞台分区、角色表、动作语法、每镜承接与哇点，七栏填全、起止首尾衔接）。
2. **补充大头与道具素材（如 `04-assets/` 尚缺）**：按 `references/production.md` 第 2 节在 `<work>/gen/` 生图，用 `cutout.py`（人物加 `--anchor` 生成脚底锚点 `.json`）或 `split_sheet.py` 抠入 `<work>/img/`，并将新增素材同步登记到 `04-assets/sources.json` 与 `<work>/SOURCES.txt`。
3. **编写画面代码**：编辑 `<work>/scene.js`，遵循 `references/engine.md`：
   - 一场一个 `scene()`，底图加 `back: true`，相机用 `spline`（关键帧间写 `'h'` 停住，转场长在最快处）；
   - 时间一律用 `at(句id, '词')` / `beat(句id)`，不手填秒数；
   - 中文竖屏片调用 `STAGE.captions({...})` 固定字幕轨（默认 `y=1400`，遵守 9:16 平台安全区：顶部 `y>=160`、右侧 `x<940`、底部 `y<1560`）。
4. **音效与混音**：
   ```bash
   python <skill>/scripts/sfx.py kit <work>/sfx
   python <skill>/scripts/sfx.py bed <work>/sfx/bed.wav <总长秒数> --bpm 76
   node <skill>/scripts/sfxlist.mjs --dir <work> --bed bed.wav --bed-gain -17
   python <skill>/scripts/mix.py <work> --check
   ```
   （若 `04-assets/` 已提供自定义配乐，可跳过 `sfx.py bed` 并在 `sfxlist.mjs` 中通过 `--bed <文件名>` 指定。）
5. **静帧抽查与逐帧渲染**：
   ```bash
   node <skill>/scripts/frames.mjs --dir <work> --stills 0.5,3.0,8.0 --h 960
   node <skill>/scripts/frames.mjs --dir <work> --video --h 1920
   ```
   - 内存吃紧时可加 `--workers 2` 或 `--workers 3` 降低并发浏览器数；
   - 若 Playwright 依赖安装在其他路径，可设环境变量 `PLAYWRIGHT_FROM` 指向含 `playwright` 的 `package.json`。

---

## 调用后（`05-edit/work/` → Studio C 标准产物）

1. **合成、响度归一并回写 `05-edit/film.mp4`**：
   ```bash
   python <studioc>/adapters/bighead-collage.py finalize <项目>
   ```
   - 自动将 `<work>/out/visual_1920.mp4` + `<work>/mix_master.wav`（或已有 `<work>/final.mp4`）合成为 `<work>/final.mp4` 与 `<项目>/05-edit/film.mp4`；
   - 采用两遍 EBU R128 `loudnorm` 将综合响度精确归到 `-14.0 LUFS`（满足 `-14 ± 1 LUFS`）、真峰值 `≤ -1.5 dBFS`（满足 `≤ -1 dBFS`）；
   - 自动抽取中间帧到 `<work>/frame_latest.jpg` 供进度页预览，并打印实测 JSON 指标（分辨率、时长、LUFS、真峰值、黑帧数）。
2. **平台遮挡与工艺自查**：
   ```bash
   python <skill>/scripts/ui_check.py <项目>/05-edit/film.mp4 <work>/ui_check.jpg --every 2
   python <skill>/scripts/verify.py <项目>/05-edit/film.mp4 --expect 1080x1920 --dur <总长秒数> --lufs -15,-13
   ```
   （需要复核音画对齐时可加跑 `python <skill>/scripts/verify.py --sync <work> --from <项目>/05-edit/film.mp4`。）
3. **写审片单与终检**：对照 `references/production.md` 第 6 节十项自查与 `finalize` 实测指标，写出 `<项目>/05-edit/review.json`（含 `"spec": "studio/1"`、`"film": "05-edit/film.mp4"`、`"pass"`、实测 `"base"` 与 `"issues"`），然后执行：
   ```bash
   python <studioc>/engine/studioc.py check <项目> 05 --deep
   ```

---

## 依赖（`needs`）

按 `references/intake.md` 第 6 步登记到 `registry.json` 的 `needs`：

- `node>=18`
- `ffmpeg`
- `ffprobe`
- `npm:modules/05-edit/bighead-collage`
- `chromium:modules/05-edit/bighead-collage`
- `py:numpy`
- `py:scipy`
- `py:PIL=Pillow`
- `py:cv2=opencv-python`
- `py:librosa`
- `py:soundfile`
- `py:faster_whisper=faster-whisper`
- `py:rembg=rembg[cpu]`
- `py:onnxruntime`
- `py:edge_tts=edge-tts`

> 说明：三款字体（`Anton`、`NotoSansSC-VF`、`SmileySans-Oblique`，SIL OFL 1.1）与人脸检测模型 `face_yunet.onnx` 已随仓库自带，无需另装字体；仅当在原 Skill 中启用 `image.provider=openai` 时才需要额外安装 `py:openai`。
