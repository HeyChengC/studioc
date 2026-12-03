# vibe-knowledge-film 的转换

- **归**：`05-edit` · 主（风格 skill，`kind: "style"`）
- **原仓库**：`https://github.com/HeyChengC/vibe-knowledge-film`
- **适用画幅**：仅原生支持 **16:9 横屏（1920×1080，30fps）**。调用前核对 `project.json` 的 `format.aspect`，不是 `16:9` 时先与用户确认并调整。
- **声音定位差异**：原 skill 面向无旁白字幕知识短片（默认 `engine/audio.py` 无 BGM 时归一到 `-18 LUFS`）；接入 Studio C 时，既支持无旁白模式（跳过 `03-voice` 或传 `--no-voice`），也支持在已有 `03-voice/voice.wav` 与 `words.json` 时按配音时间轴对齐字幕并将人声与引擎音效混音，统一在调用后按两遍 EBU R128 归一到 Studio C 底线（`-14 ± 1 LUFS`，真峰值 `≤ -1 dBFS`）。

## 调用前

运行同目录转换脚本 `adapters/vibe-knowledge-film.py`，把 Studio C 标准输入转为 `05-edit/work/` 下的引擎工程（不修改原 skill 目录）：

```bash
python adapters/vibe-knowledge-film.py prepare <项目目录> --skill <skill目录> --world C
# 心理/行为寓言类题材把 --world C 改为 --world B
```

转换映射如下：
- `02-script/script.json` + `03-voice/words.json`（可选）→ `05-edit/work/studio_subs.js`（导出 `window.STUDIO_SUBS`、`window.STUDIO_DUR`、`window.STUDIO_META`）与 `studio_manifest.json`：
  - 每句 `text`（若含 `x_vk_zh` 则优先取它以保留 `{词}` 金色 / `{!词}` 红色高亮语法）→ `zh`；`x_en` → `en`（C 夜曲双语字幕）；`x_big` / `x_tone` 透传；
  - 有 `03-voice/words.json` 时直接沿用各句 `start` / `end` 和 `duration`；无旁白时按 `C`/`B` 风格默认阅读速度自动排定起止时间。
- `04-assets/sources.json`（可选）→ 写入 `studio_manifest.json` 的 `assets` 索引，并自动识别主 BGM 音频供后续混音使用。
- 生成 `05-edit/work/index.html`（加载 `engine/vk.js`、`engine/vk-kit.js`、`studio_subs.js`、`film.js`；优先使用原 skill 的 `engine/fonts/`，若尚未下载字体则自动探测系统字体并缓存到 `05-edit/work/fonts/` 或降级本地字体，确保不污染原 skill 目录且不卡字体加载）。
- 若 `05-edit/work/film.js` 尚不存在，自动生成可运行骨架；若已存在则保留手写镜头代码，仅刷新字幕与清单。

## 怎么调用

照 `vibe-knowledge-film` 的 `SKILL.md` 流程在 `05-edit/work/` 内创作与渲染：

1. **分镜与形象设计**：按 `SKILL.md` 第 1–4 步立题、找形象、定外观（`C` 夜曲 / `B` 寓言），同步按 Studio C `references/shots-template.md` 写出规范的 `05-edit/shots.md`。
2. **编写镜头代码**：在 `05-edit/work/film.js` 中照分镜表现写逐帧 `draw(fr, t)`，直接引用 `window.STUDIO_SUBS`、`window.STUDIO_DUR` 与 `fr.sfx(...)` 音效事件。
3. **截图看图改图与确定性自检**：
   ```bash
   python <skill目录>/engine/render.py <项目目录>/05-edit/work --sheet 16
   python <skill目录>/engine/render.py <项目目录>/05-edit/work --stills <时刻...>
   python <skill目录>/engine/render.py <项目目录>/05-edit/work --motion <起> <止>
   python <skill目录>/engine/render.py <项目目录>/05-edit/work --det
   ```
4. **渲染视频与合成事件音轨**：
   ```bash
   python <skill目录>/engine/render.py <项目目录>/05-edit/work           # 长片可加 --jobs 4
   python <skill目录>/engine/render.py <项目目录>/05-edit/work --events
   python <skill目录>/engine/audio.py  <项目目录>/05-edit/work           # 如有现成 BGM 可加 --bgm <音频> -8
   ```
   产出：`05-edit/work/renders/raw.mp4`、`05-edit/work/audio/events.json`、`05-edit/work/audio/score.wav`、`05-edit/work/renders/final.mp4`。

## 调用后

运行转换脚本回写标准主成片 `05-edit/film.mp4`，自动完成人声/音效/BGM 混音与两遍 EBU R128 响度归一（`-14.0 LUFS`，真峰值 `≤ -1.5 dBFS`，视频流 `-c:v copy` 无损封装）：

```bash
# 带 03-voice/voice.wav 配音时（默认自动混入人声 + 压低铺底的 score.wav）
python adapters/vibe-knowledge-film.py finish <项目目录>

# 纯无旁白字幕模式（忽略 03-voice/voice.wav，仅将引擎音轨/BGM 归一到 -14 LUFS）
python adapters/vibe-knowledge-film.py finish <项目目录> --no-voice
```

脚本会打印实测 `width`、`height`、`duration`、`lufs`、`true_peak`、`black_frames`，按审片结果与实测指标写入 `05-edit/review.json`（`spec: "studio/1"`）。

## 中间文件

全部放在 `05-edit/work/` 下（`index.html`、`film.js`、`studio_subs.js`、`studio_manifest.json`、`fonts/`、`review/`、`audio/`、`renders/`），不写回原 skill 目录。

## 检查

```bash
python engine/studioc.py check <项目目录> 05 --deep
```

## 依赖（`needs`）

- `ffmpeg`、`ffprobe`
- `py:playwright`（`engine/render.py` 默认通过 `channel="chrome"` 调用本机 Google Chrome；需确保已安装 Google Chrome）
- `py:numpy`、`py:scipy`、`py:PIL=Pillow`
- 开源字体文件：`file:modules/05-edit/vibe-knowledge-film/engine/fonts/NotoSerifSC-VF.ttf` 与 `NotoSansSC-VF.ttf`（安装后运行一次 `python modules/05-edit/vibe-knowledge-film/engine/get_fonts.py` 下载全套 SIL OFL 开源字体）
