# Studio C 文件格式速查（`spec: studio/1`）

> **正式规范在 Skill 文件夹里面**：[**`studioc/references/spec.md`**](studioc/references/spec.md)（拷进 Agent 也跟着走）。
> 这里放一份根目录速查表，有出入以 `studioc/references/spec.md` 为准。

## 几条总规矩

1. 每个 json 都带 `"spec": "studio/1"`。同一个大版本里只加字段，不删不改。
2. 认不得的字段原样留着；skill 自己要记的字段加 `x_` 前缀（比如 `x_tts`、`x_credit`、`x_unused`、`x_ai_declare`）。
3. `project.json`、`questions.json`、`log.jsonl` 只通过 `studioc/engine/studioc.py` 改，带 `.lock` 文件锁，`03` 和 `04` 同时跑也不会写花。
4. **只有两条交接是死的**：
   - **`03-voice/words.json`** — 逐字时间轴（`[字, 起, 止]`），剪辑和字幕都靠它对上；
   - **`04-assets/sources.json`** — 素材出处、授权和 `x_credit` 署名，`07` 查授权和 `08` 简介加署名都读它。
5. 时间一律用秒（小数），从成片第 0 秒算起；路径一律相对项目根目录，用 `/`。

## 项目目录速查

| 路径 | 谁写 | 关键文件 | 放什么 |
| :--- | :--- | :--- | :--- |
| `project.json` | `studioc.py` | `spec`, `studio`, `goal`, `format`, `platforms`, `input`, `recipe`, `status`, `live` | 项目信息、配方和每个模块的状态 |
| `questions.json` | `studioc.py` | `id`, `from`, `ask`, `options`, `default`, `answer` | 子 skill 交回给总包的待问问题 |
| `log.jsonl` | `studioc.py` | `t`, `module`, `skill`, `in`, `out`, `ok`, `note` | 每步追加的运行日志 |
| `00-input/` | `studioc.py add` | `ref/` `script/` `audio/` `host/` `other/` | 用户给的原件，不改 |
| `01-topic/` | 01 主 skill | `topic.md` | 题目、一句话重点、给谁看、参考 |
| `02-script/` | 02 主 skill | `script.json`、`[facts.md]` | 一行一句（`l01` 起，`text` 字幕 / `say` 念法）和事实出处 |
| `03-voice/` | 03 主 skill | `voice.wav`、`words.json` ★、`[host.mp4]` | 48k 纯人声和逐字时间轴；临时音色写 `x_tts.temp: true`（07/08 会拦） |
| `04-assets/` | 04 主/外接 | 素材文件、`sources.json` ★ | 图片、视频、音频和出处授权；要署名的写 `x_credit` |
| `05-edit/` | 05 风格 skill | `shots.md`、`film.mp4`、`review.json`、`work/` | 分镜表、成片和审片结果（`-14 LUFS` / 安全区 / 无黑屏） |
| `06-cover/` | 06 主 skill | `cover_*.png`、`meta.json` | 几版封面、候选标题标签、用户挑的 `chosen` 和分平台文案 `per_platform` |
| `07-compliance/` | 07 主 skill | `issues.json`、`report.md`、`work/` | `script` / `final` 两次检查清单，`block`/`warn` 必写 `fix` 和 `back_to` |
| `08-publish/` | 08 主 skill | `<平台>.json` | 各平台状态（`filled` / `ready` / `published`），读取 `07` 的 `x_ai_declare` |

## 怎么查格式

```bash
python studioc/engine/studioc.py check <项目目录>
python studioc/engine/studioc.py check <项目目录> 05 --deep   # 用 ffprobe/ffmpeg 查画幅、时长、响度和黑屏
```

完整 JSON 样例和进度页 `window.STUDIO_PROGRESS` 格式见 [**`studioc/references/spec.md`**](studioc/references/spec.md)。
