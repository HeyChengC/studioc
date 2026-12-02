# Studio C 数据契约总览（`spec: studio/1`）

> **权威规范源文件位于 Skill 包内**：[**`studioc/references/spec.md`**](studioc/references/spec.md)（随 `studioc/` 一起安装到 Agent 的 skills 目录）。
> 本文件提供仓库根目录的快速索引与核心约束摘要；任何字段细节冲突均以 `studioc/references/spec.md` 为准。

## 核心原则

1. **向前兼容**：每个标准 JSON 文件均携带 `"spec": "studio/1"`；同一主版本内只增字段、不删改语义。
2. **可扩展字段**：允许 Skill 写入自有元数据，字段名统一加 `x_` 前缀（如 `x_tts`、`x_credit`、`x_unused`、`x_ai_declare`），未知字段原样保留。
3. **单一真相与并发安全**：`project.json`、`questions.json`、`log.jsonl` 只能通过 `studioc/engine/studioc.py` 原子写入并受 `.lock` 文件锁保护，支持 `03-voice ∥ 04-assets` 并行执行。
4. **两条硬交接契约**：
   - **`03-voice/words.json`** — 逐字时间轴（`[字, 起, 止]`），所有剪辑节奏与字幕卡点依赖它；
   - **`04-assets/sources.json`** — 素材出处、授权与署名（`src_url`、`license`、`x_credit`），驱动 `07` 权利审计与 `08` 简介自动署名。
5. **时间与路径约定**：时间一律用相对成片 `0.0` 秒的小数；路径一律相对项目根目录并使用 `/` 分隔。

## 项目文件速查表

| 路径 | 写入方 | 必含 / 关键文件 | 说明 |
| :--- | :--- | :--- | :--- |
| `project.json` | `studioc.py` | `spec`, `studio`, `goal`, `format`, `platforms`, `input`, `recipe`, `status`, `live` | 项目状态机与配置总账 |
| `questions.json` | `studioc.py` | `id`, `from`, `ask`, `options`, `default`, `answer` | 子 Skill 提交给总包的待确认问题队列 |
| `log.jsonl` | `studioc.py` | `t`, `module`, `skill`, `in`, `out`, `ok`, `note` | 逐步审计日志（与 `review.json` 共同沉淀风格验证记录） |
| `00-input/` | `studioc.py add` | `ref/` `script/` `audio/` `host/` `other/` | 用户提交的原始素材，**只读不改** |
| `01-topic/` | 01 主 Skill | `topic.md` | 选题定位、目标受众、参考来源 |
| `02-script/` | 02 主 Skill | `script.json`、`[facts.md]` | 分句口播稿（`id` 从 `l01` 起，`text` 字幕 / `say` 念法）与事实核验表 |
| `03-voice/` | 03 主 Skill | `voice.wav`、`words.json` ★、`[host.mp4]` | 48k 纯人声与逐字时间轴；临时占位音标记 `x_tts.temp: true`（07/08 硬拦截） |
| `04-assets/` | 04 主/外接 | 素材文件、`sources.json` ★ | 媒体素材与出处/授权台账；需署名素材写 `x_credit` |
| `05-edit/` | 05 风格 Skill | `shots.md`、`film.mp4`、`review.json`、`work/` | 导演分镜表、主成片、统一审片结果（`-14 LUFS` / 安全区 / 无黑屏） |
| `06-cover/` | 06 主 Skill | `cover_*.png`、`meta.json` | 多版封面、候选标题/标签、用户选定项 `chosen` 与分平台覆写 `per_platform` |
| `07-compliance/` | 07 主 Skill | `issues.json`、`report.md`、`work/` | `script` / `final` 双阶段合规清单，每条 `block`/`warn` 必须含 `fix` 与 `back_to` |
| `08-publish/` | 08 主 Skill | `<platform>.json` | 平台待发布状态（`filled` / `ready` / `published`），支持读取 `07` 的 `x_ai_declare` |

## 校验方式

```bash
# 校验已产出或已完成的模块契约
python studioc/engine/studioc.py check <项目目录>

# 对 05 剪辑出片执行深度媒体质检（ffprobe/ffmpeg 查画幅、时长、响度与黑屏）
python studioc/engine/studioc.py check <项目目录> 05 --deep
```

完整 JSON Schema 示例、进度页 `window.STUDIO_PROGRESS` 协议及注册表格式请查阅 [**`studioc/references/spec.md`**](studioc/references/spec.md)。
