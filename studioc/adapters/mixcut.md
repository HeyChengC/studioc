# mixcut 的转换

- **归**：`05-edit` · 主（`kind: style`）
- **原仓库**：`https://github.com/HeyChengC/mixcut`（在 agent skills 目录原地登记路径为 `../mixcut`，相对 Studio C 根目录）
- **版本**：`0.1`（`SKILL.md` frontmatter `name: mixcut`，`CHANGELOG.md` 记为 `v0.1`）
- **适用**：电影 / 影视混剪（默认 `4:3` `1440×1080`，支持按 `project.json` 的 `format.aspect` 适配任意偶数画幅）。支持两种工作模式：
  - **电影原声台词链模式（`dialogue`）**：原生 `mixcut` 玩法，原片台词（`say` / `dialog` + `vocals` 干声）配一首曲子。
  - **Studio C 口播 / 旁白混剪模式（`voiceover`）**：将 `03-voice/voice.wav` 与 `03-voice/words.json` 接入 `mixcut` 的 `dialog` 轨和逐字大字时间轴，叠加电影画面与配乐。
- **不适用**：真人口播讲解、知识科普、财经解说等以口播信息图表为主的片型。

---

## 调用前（Studio C → mixcut）

对照 [`references/spec.md`](../references/spec.md) 与 `mixcut` 的 `references/engine.md`，先用配套脚本把 Studio C 标准文件转换为 `mixcut` 的工程目录结构（全部落在 `05-edit/work/`，不改写上游目录）：

```bash
python <STUDIO_C>/adapters/mixcut.py prepare <项目目录> [--aspect 4:3] [--fps 24] [--mode auto|voiceover|dialogue]
```

脚本完成的机械转换：

| Studio C 标准文件 | 转换后（`05-edit/work/` 内） | 转换规则 |
|---|---|---|
| `project.json` | `source/studio_manifest.json`、`source/edl_seed.json` | 读取 `title`、`format.aspect`（`4:3→1440×1080`、`16:9→1920×1080`、`9:16→1080×1920` 等偶数尺寸）、`format.duration` |
| `02-script/script.json` | `source/studio_script.json`、`studio_manifest.json` | 保留 `title`、`lines[].id/text/say` 及可选 `x_en` |
| `03-voice/voice.wav` + `words.json` | `assets/voice/voice.wav`、`voice.wav.lines.json`、`voice.wav.lines.txt` | 将 `lines[].chars`（`[字, 起, 止]`）转为 `mixcut` 的 `words: [{w, s, e, p}]`；`voiceover` 模式下在 `edl_seed.json` 预填 `dialog` 轨（`stem: "mix"`、`duck_db: -10`、`zh: text`） |
| `04-assets/sources.json` | `assets/src/`（`kind: video`）、`assets/music/`（`kind: audio`） | 跳过 `x_unused: true`，复制媒体文件及同目录已有的 `mixcut` 侧车文件（`.meta.json`、`.shots.json`、`.lines.json`、`.vocals.wav`、`.beats.json` 等），在 `studio_manifest.json` 记录相对 `source/` 的路径映射 |

---

## 怎么调用（执行 mixcut 管线）

下文 `<MIXCUT>` 指 `mixcut` 根目录（相对 Studio C 根目录为 `../mixcut`）。若模型与字体放在独立共享目录（而非 `<MIXCUT>/library/`），执行前设置环境变量 `STUDIO_ROOT=<共享根目录>`（其下放 `library/models/` 与 `library/fonts/`）。

所有命令在 `<项目目录>/05-edit/work` 目录下运行（按 `mixcut` `SKILL.md` 站 1–6 与 `references/production.md`）：

1. **补齐素材分析（已有对应侧车文件可跳过）**：
   ```bash
   python <MIXCUT>/scripts/music.py analyze assets/music/<曲子>
   python <MIXCUT>/scripts/shots.py log assets/src/*.mp4
   # 仅电影原声台词模式（或需从影视素材抽原声台词时）再跑：
   python <MIXCUT>/scripts/lines.py assets/src/*.mp4 --sep
   ```
   若上游 `04-assets/` 素材不足，需由 `mixcut` 自行搜片/下片时，按其 `SKILL.md` 站 2 放进 `05-edit/work/assets/{src,proxy,music}/`（YouTube 需要登录 cookies 时先征求用户同意）。
2. **定立意、排段落表并写分镜与剪辑表**：
   - 按 `mixcut` `SKILL.md`（立论句 → 音乐形状段落表 → 12 条硬约束）与 Studio C [`references/shots-template.md`](../references/shots-template.md) 写出 `<项目目录>/05-edit/shots.md`。
   - 参考 `source/studio_manifest.json` 与 `source/edl_seed.json`，编写 `source/build.py` 并运行生成 `source/edl.json`（注意：`end_fade` 建议 `≤ 0.4` 秒，避免片尾触发 Studio C `>0.5s` 黑屏提醒）。
   ```bash
   python source/build.py
   python <MIXCUT>/scripts/edl_check.py source/edl.json
   ```
   确认 `edl_check.py` 报告 `0 problem(s)`。
3. **预览渲染与自查迭代（不可跳过）**：
   ```bash
   python <MIXCUT>/scripts/render.py source/edl.json --preview
   python <MIXCUT>/scripts/qc.py renders/edl_preview.mp4
   ```
   按 `mixcut` `references/production.md` 样片前自查表逐镜核查（看图前用 `small.py` 缩到 `≤1000` 宽），改完重跑直到无 P0/P1 问题。
4. **全尺寸成片渲染**：
   ```bash
   # 若使用了 360p 代理素材，定稿前先拉高清片段：
   # python <MIXCUT>/scripts/fetch.py conform source/edl.json
   python <MIXCUT>/scripts/render.py source/edl.json
   python <MIXCUT>/scripts/qc.py renders/edl.mp4
   ```

---

## 调用后（mixcut → Studio C）

1. **回写主成片与响度复核**：
   ```bash
   python <STUDIO_C>/adapters/mixcut.py collect <项目目录>
   ```
   - 默认读取 `05-edit/work/final/` 或 `05-edit/work/renders/edl.mp4`（也可用 `--src` 指定路径、用 `--out 05-edit/film_9x16.mp4` 输出多画幅版本）。
   - 自动检测综合响度、真峰值与 `>0.5s` 黑屏；虽然 `mixcut` 的 `render.py` 已内置两遍 `loudnorm`（`-14 LUFS / -1.5 dBTP`），若短片淡出等原因导致实测偏离 `-14 ± 0.9 LUFS` 或峰值 `> -1.0 dBFS`，脚本会自动无损复制视频流并对音频补做两遍 `loudnorm`，再写入 `05-edit/film.mp4`。
   - 若存在 `qc.py` 生成的 `.cuts.jpg`，同步复制到 `05-edit/work/frame_latest.jpg` 供进度页预览。
   - 终端打印实测 `base` JSON（`lufs`、`true_peak`、`black_frames`、`duration`、`width`、`height`、`fps`）。
2. **写审片记录**：结合 `collect` 输出的实测 `base` 与 `mixcut` 审美自查结果，写出 `<项目目录>/05-edit/review.json`（含 `"spec": "studio/1"`、`"film": "05-edit/film.mp4"`、`"pass"`、`"base"`、`"issues"`）。

---

## 中间文件

全部存放在 `<项目目录>/05-edit/work/`：
- `source/`：`studio_manifest.json`、`studio_script.json`、`edl_seed.json`、`build.py`、`edl.json`、`.focus_cache.json`
- `assets/`：`src/`、`proxy/`、`music/`、`voice/`（含侧车 `.meta.json`、`.shots.json`、`.lines.json`、`.beats.json`）
- `renders/`：预览与全尺寸渲染产物、`.timeline.json`、`.cuts.jpg`、`.strip.jpg`
- `final/`：`mixcut` 归档成片与总览图、`brief.md`

---

## 检查

```bash
python <STUDIO_C>/engine/studioc.py check <项目目录> 05 --deep
```

---

## 依赖 `needs` 说明

建议在 `registry.json` 的 `needs` 中登记以下依赖（均已验证与 `studioc.py doctor` 兼容）：

- 命令行工具：`ffmpeg`、`ffprobe`、`yt-dlp`（仅使用 `fetch.py` 下载线上素材时调用）
- Python 包：
  - `py:numpy`
  - `py:scipy`
  - `py:cv2=opencv-python`
  - `py:PIL=Pillow`
  - `py:soundfile`
  - `py:librosa`
  - `py:faster_whisper=faster-whisper`
  - `py:rapidocr_onnxruntime=rapidocr-onnxruntime`
  - `py:scenedetect`
  - `py:torch`
  - `py:demucs`
- 可选本地模型与字体（放 `<MIXCUT>/library/` 或 `$STUDIO_ROOT/library/`，缺失时均有降级或按需下载）：
  - `library/models/faster-whisper-small/`（仅跑 `lines.py` 转写原片台词时需要，可用 `python <MIXCUT>/scripts/pget.py --hf Systran/faster-whisper-small library/models/faster-whisper-small` 下载）
  - `library/models/face_detection_yunet_2023mar.onnx`（自动人脸居中裁切，缺失时降级为居中裁切）
  - `library/fonts/`：`NotoSerifSC-VF.ttf`、`PlayfairDisplay-Regular.ttf`、`PlayfairDisplay-Italic.ttf`、`PlayfairDisplay-MediumItalic.ttf`（缺失时降级为系统宋体与 Georgia）
