<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/banner-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/banner-light.png">
  <img alt="Studio C (studioc) — 把短视频生产拆成 8 道可插拔工序" src="docs/assets/banner-light.png" width="100%">
</picture>

<br>

<h1>Studio C (<code>studioc</code>)</h1>

<p><strong>把短视频生产拆成 8 道可插拔工序的 AI Agent 总包 Skill</strong><br>
从选题、写稿、配音、找素材、风格剪辑、封面标题、双阶段合规自查到五平台待发布，一句话总包调度，零散落项目制管理。</p>

<p>
  <a href="studioc/CHANGELOG.md"><img src="https://img.shields.io/badge/version-0.7.0-C2410C?style=flat-square" alt="Version 0.7.0"></a>
  <a href="SPEC.md"><img src="https://img.shields.io/badge/spec-studio%2F1-16181D?style=flat-square" alt="Spec studio/1"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B%20(stdlib%20engine)-26427A?style=flat-square" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/pipeline-8%20Modules%20%C2%B7%2010%20Built--in%20Skills-15803D?style=flat-square" alt="8 Modules, 10 Built-in Skills">
  <img src="https://img.shields.io/badge/platforms-%E6%8A%96%E9%9F%B3%20%7C%20B%E7%AB%99%20%7C%20%E8%A7%86%E9%A2%91%E5%8F%B7%20%7C%20%E5%B0%8F%E7%BA%A2%E4%B9%A6%20%7C%20X-4B505C?style=flat-square" alt="5 Platforms">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-6B7280?style=flat-square" alt="MIT License"></a>
</p>

<p>
  <a href="#快速开始">快速开始</a> ·
  <a href="#为什么做-studio-c">核心设计</a> ·
  <a href="#8-模块流水线与内置技能">流水线与内置技能</a> ·
  <a href="#多平台待发布支持08-publish-fill">平台支持</a> ·
  <a href="#引擎命令行参考">命令行参考</a> ·
  <a href="#接入风格-skill-与扩展">接入自定义风格</a> ·
  <a href="SPEC.md">数据契约</a> ·
  <a href="studioc/CHANGELOG.md">更新日志</a>
</p>

</div>

---

## 为什么做 Studio C

市面上的 AI 视频工具要么是黑盒「一键生成」（画面千篇一律、没法局部返工），要么是一堆互不连通的零散脚本（每做一条片都要反复贴稿子、对齐字幕、找素材、查违禁、逐个平台填表）。

**Studio C 采用「唯一总包 + 可插拔工序」的工程架构**：把做视频到待发布拆成 **8 个标准模块**，用一份无外部依赖的 Python 调度引擎（`engine/studioc.py`）和统一数据契约（[`studio/1`](SPEC.md)）把整条产线串起来。

- **唯一总包对话口**：只有 Studio C 与创作者对话；所有子 Skill 专注执行、只读写当前项目目录。需要用户拍板的事项统一写入 `questions.json`，汇总到最近的关键停顿点一次问清。
- **最少打扰原则**：开做前一次对齐风格、画幅与发布平台；过程中只在选题（无题目时）、稿子确认、成片验收、封面标题挑选、合规硬拦截与登录/付费/发布处停顿，其余按最佳实践自动决策，收尾统一列出「替你定了这些」。
- **每条片一个独立项目目录**：用户提供的口播、文稿、参考片原件只读存入 `00-input/`；每个模块只写自己编号的目录；通过原子写入 + 文件锁（`.lock`）安全支持 `03 配音 ∥ 04 素材` 并行执行，并自动刷新实时进度页 `progress.html`。
- **主技能 + 外接增强热插拔**：每个模块「选 1 个主 Skill + 任意外接 Addon」；核心是 `05-edit` 的**风格 Skill**——不限制别人怎么写，总包自动读懂并生成 `adapters/` 格式转换。总包升级只替换引擎与规范，不碰用户的配置、已装 Skill、配方与历史项目。
- **硬底线与合规护栏**：
  - 临时占位配音（`temp-voice`）全链路硬拦截，严禁带着临时音色通过终审或进入发布；
  - 声音版权铁律：只用创作者本人或获明确授权的声音，AI 配音自动联动 07/08 勾选平台 AI 声明；
  - 05 统一审片底线（`-14 LUFS` 响度、安全区、无黑屏）+ 07 稿子/发布前**双阶段合规自查**；
  - 08 **只填不发、不抢前台**：专用浏览器由用户本人扫码登录，最后一步永远由创作者亲自点击发布。

---

## 整体架构

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/architecture-light.png">
  <img alt="Studio C 总包编排与 8 模块流水线架构图" src="docs/assets/architecture-light.png" width="100%">
</picture>

> **核心闭环**：`01 → 02 → 07（稿子预审）→ 03 ∥ 04 → 05（风格出片 + 审片）→ 06 → 07（发布前终审）→ 08（待发布）`。
> 任意环节在 `05` 审片或 `07` 合规被拦截时，通过 `back_to` 精准退回对应模块，只重做受影响的句子、镜头或标题，无需全片返工。

---

## 8 模块流水线与内置技能

当前 `v0.7.0` 已开箱内置 **10 个高完成度生产 Skill**（覆盖写稿、配音、素材、合规审核、多平台待发布），同时为选题、风格剪辑与封面保留标准化可插拔槽位：

| 模块 | 工序 | 标准产出（[`spec studio/1`](SPEC.md)） | 内置 Skill | 类型 | 核心能力 |
| :--- | :--- | :--- | :--- | :---: | :--- |
| **`01-topic`** | 选题策划 | `topic.md` | *可插拔槽位* | 主 | 热点追踪、对标拆解、选题库；有稿/口播时自动跳过 |
| **`02-script`** | 写稿 / 转稿 | `script.json`、`facts.md` | [`spoken-script`](studioc/modules/02-script/spoken-script/SKILL.md) | 主 | 按账号风格档案写口播稿、整理原稿、ASR 口播转稿（`transcribe.py`）、`lint.py` 查读法/长句/时长、局部改稿 |
| **`03-voice`** | 配音 / 口播精修 | `voice.wav`、**`words.json` ★**、`[host.mp4]` | [`host-polish`](studioc/modules/03-voice/host-polish/SKILL.md)<br>[`api-voice`](studioc/modules/03-voice/api-voice/SKILL.md)<br>[`temp-voice`](studioc/modules/03-voice/temp-voice/SKILL.md) | 主<br>主<br>主 | **真人精修**：缩停顿、复用 ASR、口头语仅给建议<br>**正式配音**：火山豆包 TTS（先报字数再调、直连、字幕级时间轴）<br>**临时占位**：edge-tts 排时间线（交片与发布阶段硬拦截） |
| **`04-assets`** | 国内直连素材 | 媒体文件、**`sources.json` ★** | [`cn-sourcing`](studioc/modules/04-assets/cn-sourcing/SKILL.md)<br>[`footage`](studioc/modules/04-assets/addons/footage/SKILL.md)<br>[`news-snap`](studioc/modules/04-assets/addons/news-snap/SKILL.md)<br>[`bgm`](studioc/modules/04-assets/addons/bgm/SKILL.md) | 主<br>外接<br>外接<br>外接 | **主检索**：国内直连人民网/B站/巨潮公告、授权判定<br>**实拍**：只下片段、联系表、切点检测、原帧率抽帧、波峰查剪口<br>**原文截图**：去悬浮条、等字体、精确量取关键句高亮框<br>**配乐**：Mixkit/incompetech 选曲、登记授权与 CC BY 署名、裁切淡入淡出 |
| **`05-edit`** | **风格剪辑出片** | `shots.md`、`film.mp4`、`review.json` | *核心风格插槽*<br>（推荐接入 [`wallstreet-explainer`](https://github.com/HeyChengC/wallstreet-explainer)） | 主 + 外接 | 固定三步：导演分镜表 → 风格渲染 → 统一审片（`-14 LUFS` / 安全区 / 无黑屏 / 审美标准，最多 3 轮自动退回） |
| **`06-cover`** | 封面·标题·标签 | `cover_*.png`、`meta.json` | *可插拔槽位* | 主 | 多版封面/标题供挑；按目标平台校验标题字数上限与 X 帖子正文 |
| **`07-compliance`** | 双阶段合规审核 | `issues.json`、`report.md` | [`publish-check`](studioc/modules/07-compliance/publish-check/SKILL.md) | 主 | 稿子阶段 + 发布前终审；37 条法规/平台规则（核实至 `2026-12-01`）；抽帧联系表 + OCR；拦截临时音色与违规配乐；自动生成 AI 声明标志 |
| **`08-publish`** | 多平台待发布 | `<platform>.json` | [`publish-fill`](studioc/modules/08-publish/publish-fill/SKILL.md) | 主 | 抖音 / B站 / 视频号自动填并回读核对；小红书风控安全手动交接；X 文字当先交接；自动追加 `x_credit` 署名；**绝不代点发布** |

> **★ 两条死契约**：整个架构只锁死 `03-voice/words.json`（逐字时间轴）与 `04-assets/sources.json`（出处、授权与 `x_credit` 署名）两份交接；其余模块差异均由总包自动适配。

### 不管手里有什么，都能直接开工

Studio C 会根据 `00-input/` 里的原件与 `--goal` 自动规划最短路径，已具备产出的前置模块自动跳过：

| 你丢给 Studio C 的东西 | 自动路由路径 |
| :--- | :--- |
| **只有一个题目 / 想法** | `01 选题` → `02 写稿` → `07 稿子预审` → `03 配音 ∥ 04 素材` → `05 剪辑` → `06 封面` → `07 终审` → `08 待发布` |
| **已经写好的文稿** | 跳过 `01`，从 `02` 整理校对与 `07` 预审直接开工 |
| **真人口播视频 / 纯录音** | 跳过 `01`，`02` ASR 转稿校对 → `03` 走 `host-polish` 去停顿与逐字对齐 → `04` 同步找素材 → `05～08` |
| **已经剪好的成片 `.mp4`** | 自动登记为 `05-edit/film.mp4`，直接从 `06 封面标题` → `07 终审` → `08 待发布` |
| **只要某一个环节** | 如「只精修这条口播」「只查一下这条能不能发」「只填发布页」，仅执行对应模块（拟发布产物自动加跑 `07`） |

---

## 多平台待发布支持（08 `publish-fill`）

所有平台严格遵守 **不点发布、不存草稿、不定时、不抢前台** 原则；需要登录的平台均由用户在独立浏览器窗口内亲自扫码，脚本绝不接触密码与验证码。

| 平台 | 代号 | 标题上限 | 交付模式 | 说明与护栏 |
| :--- | :---: | :---: | :---: | :--- |
| **抖音** | `douyin` | 30 字 | 自动填（真账号实测） | 传视频、填标题/简介/话题、传竖横封面、自动勾 AI 声明；每项填完回读核对并截图 |
| **B 站** | `bilibili` | 80 字 | 自动填（真账号实测） | 支持分区（`per_platform.bilibili.zone`）与转载来源；自动追加 CC BY 署名 |
| **微信视频号** | `channels` | 16 字（短标题） | 自动填（Shadow DOM 核对） | 自动校验 16 字短标题上限，超长退回 `06` 改短，不粗暴截断 |
| **小红书** | `xiaohongshu` | 20 字 | 风控安全手动交接 | 针对高风控不做页面自动化；生成格式化文案 `work/xiaohongshu_文案.md` 并打开素材目录 |
| **X (Twitter)** | `x` | 280 加权字符 | 文字当先交接 | 中文按 2 字符/网址按 23 字符精确计字，校验 140s 普通账号视频上限；在用户自有已登录浏览器打开发帖框并复制正文、定位成片 |

---

## 快速开始

### 1. 安装 Skill

整个 `studioc/` 文件夹即是一个完整的标准 Agent Skill，可放入 **Claude Code、Codex、OpenClaw、Cursor、WorkBuddy、ZCode** 等支持 `SKILL.md` 的 Agent 目录，里面的子模块、引擎与规范会随文件夹一并迁移，**不会污染 Agent 顶层 Skill 列表**。

**方式 A：让你的 AI Agent 自动安装（推荐）**

把仓库链接发给你的 Agent，直接说：

> 帮我把 `https://github.com/HeyChengC/studioc` 里的 `studioc/` 文件夹装进你的 skills 目录，装完跑一遍环境体检。

**方式 B：手动安装（以 Claude Code 为例）**

```bash
git clone https://github.com/HeyChengC/studioc.git /tmp/studioc-repo
cp -r /tmp/studioc-repo/studioc ~/.claude/skills/studioc
```

Windows PowerShell：

```powershell
git clone https://github.com/HeyChengC/studioc.git "$env:TEMP\studioc-repo"
Copy-Item -Recurse -Force "$env:TEMP\studioc-repo\studioc" "$HOME\.claude\skills\studioc"
```

### 2. 环境自检与国内镜像一键修复

基础引擎 `studioc.py` 仅使用 Python 标准库（零外部依赖）。各内置/外接 Skill 的依赖由 `doctor` 统一检查：

```bash
# 检查基础工具（Python / ffmpeg）及 registry.json 中各 skill 的依赖
python ~/.claude/skills/studioc/engine/studioc.py doctor

# 自动安装可修复项（Windows 走 winget、macOS 走 brew、Python 走华为云 PyPI、npm/Chromium 走 npmmirror）
python ~/.claude/skills/studioc/engine/studioc.py doctor --fix

# 只检查指定 skill
python ~/.claude/skills/studioc/engine/studioc.py doctor --only publish-fill host-polish
```

> 字体与大模型文件（如 `faster-whisper` 的 `large-v3`）不会静默下载，`doctor` 会给出清晰的人工安装指引。

### 3. 一句话开始做片

重启或刷新 Agent 后，直接用自然语言对话：

```text
# 1. 全流程出片
用 Studio C 做一条 60 秒竖屏短视频，讲「为什么金价大涨但金矿股跑输」，准备发抖音和视频号

# 2. 丢一段真人口播视频直接精修出片
把这段口播 D:\raw\talk.mp4 交给 Studio C 做成片，16:9 横屏发 B 站

# 3. 只调用单个模块
用 Studio C 帮我查一下 D:\final\demo.mp4 发抖音和小红书有没有合规风险

# 4. 接入新的风格 Skill
用 Studio C 装 https://github.com/HeyChengC/wallstreet-explainer

# 5. 沉淀与复用团队配方
把这条片的模块组合存成配方「财经竖屏口播」
用「财经竖屏口播」配方做一条新片，题目是……
```

---

## 接入风格 Skill 与扩展

Studio C 的核心竞争力在于 **`05-edit` 风格插槽**。任何符合 `SKILL.md` 结构的视频风格 Skill（例如开源的财经/科技解读风格 [`wallstreet-explainer`](https://github.com/HeyChengC/wallstreet-explainer)）都无需按 Studio C 重写代码：

1. 对 Agent 说：「用 Studio C 装 `<仓库链接或本地文件夹>`」；
2. Studio C 按 [`studioc/references/intake.md`](studioc/references/intake.md) 自动判断归属模块与角色（主 Skill 放 `modules/<模块>/<名>/`，外接放 `addons/`）；
3. 若输入输出格式与 `studio/1` 不同，总包自动生成转换说明（及可选小脚本）到 `studioc/adapters/<名>.md`；
4. 写入 `registry.json` 并自动跑一遍 `doctor` 检查新依赖。

> 想为 Studio C 编写新的模块 Skill、外接 Addon 或风格 Adapter？详见开发指南 [**CONTRIBUTING.md**](CONTRIBUTING.md)。

---

## 项目目录与 `studio/1` 数据契约

每条视频都会在 `projects_root`（默认 `./studioc-projects/`，可在 `studioc/config.json` 配置）下生成独立自包含的项目目录，所有原件、中间态、审片记录与发布产物全收口于此：

```text
<projects_root>/
├── _profiles/<账号>/spoken.md        # 账号口播风格档案（独立于 skill，升级不丢失）
└── 2026-12-02_黄金为什么反而跌/
    ├── project.json                  # 项目元信息、画幅/时长、目标平台、配方与各模块状态
    ├── questions.json                # 子 skill 汇总给总包的待确认问题
    ├── log.jsonl                     # 每次运行的审计与风格验证日志
    ├── progress.html / progress.js   # 本地实时进度看板（每 3 秒自动刷新）
    ├── 00-input/                     # 用户原件（只读不改）：ref/ script/ audio/ host/ other/
    ├── 01-topic/                     # topic.md
    ├── 02-script/                    # script.json  [facts.md]
    ├── 03-voice/                     # voice.wav  words.json ★  [host.mp4]
    ├── 04-assets/                    # <素材文件>  sources.json ★
    ├── 05-edit/                      # shots.md  film.mp4  review.json  work/
    ├── 06-cover/                     # cover_*.png  meta.json
    ├── 07-compliance/                # issues.json  report.md  work/
    └── 08-publish/                   # douyin.json  bilibili.json  channels.json ...
```

完整字段定义、校验规则、旧项目兼容性与进度页协议见 [**SPEC.md**](SPEC.md) 与规范源文件 [**studioc/references/spec.md**](studioc/references/spec.md)。

---

## 引擎命令行参考

`studioc/engine/studioc.py` 是纯 Python 标准库实现的状态机与质检工具，Agent 在幕后自动调用，也支持人工直接运行排查：

| 命令 | 用途 |
| :--- | :--- |
| `studioc.py new <父目录> "<题目>" [--goal ...] [--aspect 9:16] [--duration 60] [--platforms douyin,bilibili]` | 创建项目文件夹、`project.json` 与 `progress.html` |
| `studioc.py add <项目> <文件> --kind host\|ref\|script\|audio\|other [--note "..."]` | 收件进 `00-input/`（保留原件不改，重名自动编号） |
| `studioc.py format <项目> [--aspect 9:16] [--duration 60\|0] [--platforms ...]` | 更新画幅、目标时长（`0` 表示清除）或发布平台列表 |
| `studioc.py estimate <项目>` | 依配音 → 口播/音频 → 稿子字数（4.5 字/秒）自动估算片长 |
| `studioc.py set <项目> <模块> todo\|doing\|done\|skip\|back [--skill ...] [--addons ...] [--progress 0.4]` | 推进状态机并刷新实时进度页 |
| `studioc.py log <项目> <模块> <skill> [--in ...] [--out ...] [--note "..."]` | 追加审计日志到 `log.jsonl` |
| `studioc.py check <项目> [模块 ...] [--deep]` | 校验 `studio/1` 契约完整性；`--deep` 调用 ffprobe/ffmpeg 查响度（`-14 LUFS`）、画幅与黑屏 |
| `studioc.py ask / answer <项目> ...` | 子 Skill 提交待问事项 / 总包写回用户回答 |
| `studioc.py prefer [<模块> <skill> [--addons ...] \| --clear <模块>]` | 查看或持久化各模块默认 Skill（禁止将 `temp-voice` 设为默认） |
| `studioc.py recipe <项目> "<配方名>"` | 将当前项目的模块组合沉淀为可复用配方（`recipes/<名>.json`） |
| `studioc.py doctor [--fix] [--only <skill> ...]` | 体检系统依赖与各 Skill 环境，支持国内镜像一键修复 |
| `studioc.py progress <项目>` / `version` | 手动刷新进度页数据 / 输出当前引擎版本号 |

<details>
<summary><strong>环境变量配置参考（点击展开）</strong></summary>

所有本机敏感凭据与路径均通过环境变量传入，严禁写入对话或仓库文件。`v0.7.0` 环境变量统一使用 `STUDIOC_*` 前缀，并自动向后兼容旧 `STUDIO_*` 变量与旧默认目录：

| 环境变量 | 所属模块 | 说明 |
| :--- | :---: | :--- |
| `DOUBAO_API_KEY` | `03 api-voice` | 火山引擎新版控制台语音合成 API Key（旧版使用 `DOUBAO_APP_ID` + `DOUBAO_ACCESS_KEY`） |
| `DOUBAO_VOICE` | `03 api-voice` | 音色 ID（本人复刻音色通常以 `S_` 开头） |
| `DOUBAO_RESOURCE` | `03 api-voice` | 可选，默认 `S_` 开头自动选 `seed-icl-2.0`，其余 `seed-tts-2.0` |
| `WHISPER_MODEL` | `02 / 03` | `faster-whisper` 语音识别模型名，默认 `large-v3` |
| `STUDIOC_CACHE_DIR` | `04 bgm` | 曲库目录与配乐缓存路径（兼容 `STUDIO_CACHE_DIR`） |
| `STUDIOC_BROWSER_DIR` | `08 publish-fill` | 专用发布浏览器配置与登录态目录（兼容 `STUDIO_BROWSER_DIR`） |
| `STUDIOC_BROWSER` | `08 publish-fill` | 指定本机 Chrome / Edge 可执行路径（兼容 `STUDIO_BROWSER`） |
| `STUDIOC_BROWSER_PROXY` | `08 publish-fill` | 默认直连（`--no-proxy-server`），设为 `system` 跟随系统代理（兼容 `STUDIO_BROWSER_PROXY`） |

</details>

---

## 仓库结构

```text
studioc/                        ← 整个文件夹即总包 Skill 本体，拷进 Agent skills 目录即可使用
├── SKILL.md                    总包主入口：调度规则、铁规矩与用户交互边界
├── README.md                   Skill 包内快速导航
├── CHANGELOG.md                版本变更记录（当前 v0.7.0）
├── TODO.md                     进行中与计划事项
├── config.json                 用户项目根目录与已确认的默认选择
├── registry.json               已接入 Skill 注册表与依赖声明
├── engine/studioc.py           零依赖调度与校验引擎
├── assets/progress.html        项目实时进度页模板
├── adapters/                   第三方/老 Skill 自动格式转换层
├── recipes/                    可复用生产配方
├── references/                 spec.md · modules.md · intake.md · shots-template.md · review.md
└── modules/                    01-topic … 08-publish（含 10 个内置 Skill）
docs/assets/                    README 视觉资源（Light / Dark 自适应）
SPEC.md                         studio/1 契约总览与索引
CONTRIBUTING.md                 模块 / 风格 Skill / Adapter 开发与接入指南
DESIGN.md                       早期架构设计留档
LICENSE                         MIT 开源许可
```

---

## 升级策略与版本路线

### 安全升级

获取新版 Studio C 后，只需对 Agent 说「更新 Studio C」：

- **替换**：`SKILL.md`、`CHANGELOG.md`、`engine/`、`references/`、`assets/`
- **完整保留**：`config.json`、`registry.json`、`env.json`、`modules/`、`adapters/`、`recipes/`，以及所有项目文件夹和账号风格档案（`_profiles/`）

### 当前状态与路线图（`v0.7.0`）

- [x] `02-script` 口播写稿 / ASR 转稿 / 账号风格档案（`spoken-script`）
- [x] `03-voice` 真人口播精修（`host-polish`）、火山豆包正式配音（`api-voice`）、临时占位音（`temp-voice`）及临时音色全链路硬拦截
- [x] `04-assets` 国内直连素材检索（`cn-sourcing`）、实拍截段（`footage`）、原文截图量框（`news-snap`）、公开曲库配乐与署名（`bgm`）
- [x] `07-compliance` 双阶段合规自查（`publish-check`，37 条规则核实至 `2026-12-01`）
- [x] `08-publish` 抖音 / B站 / 视频号自动填 + 小红书手动交接 + X 文字当先交接（`publish-fill`）
- [x] `v0.7.0` 正式更名 Studio C（`studioc`），保持 `studio/1` 契约与环境变量向后兼容
- [ ] 将 `wallstreet-explainer` 完整接入 `05-edit` 并跑通 `00 → 08` 真人口播端到端样片
- [ ] 全新视觉版 `assets/progress.html` 进度看板
- [ ] 接入 `01-topic`（对标拆解/选题）、`06-cover`（封面与标题包装）默认主 Skill
- [ ] 审片记录自动回写至各风格的验证档案

完整历史见 [**studioc/CHANGELOG.md**](studioc/CHANGELOG.md) 与 [**studioc/TODO.md**](studioc/TODO.md)。

---

## 许可、合规声明与联系

- **开源协议**：本项目核心代码与文档采用 [MIT License](LICENSE)。
- **第三方致谢**：
  - `publish-check` 的证据链审计思路参考自 `xilo-guoshen`（MIT），详见 [`studioc/modules/07-compliance/publish-check/NOTICE.md`](studioc/modules/07-compliance/publish-check/NOTICE.md)；
  - `publish-fill` 抖音页面表单结构参考自 `social-auto-upload`（MIT）并按「只填不发、回读核对」原则重写，详见 [`studioc/modules/08-publish/publish-fill/NOTICE.md`](studioc/modules/08-publish/publish-fill/NOTICE.md)。
- **使用责任声明**：声音克隆/配音仅限本人或取得书面授权的声音；引用素材授权与最终发布内容的合法合规责任由创作者本人承担，Studio C 的合规检查仅作辅助自查、不构成法律意见或过审保证。
- **联系作者**：微信 `Yangdavee`（添加请备注来意） · GitHub [@HeyChengC](https://github.com/HeyChengC)
