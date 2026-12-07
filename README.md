<div align="center">


<h1>Studio C (<code>studioc</code>)</h1>

<p>做视频到待发布，拆成 8 个模块。Studio C 是总包：只有它和用户说话，各模块的 skill 只管干活，随时可换。</p>

<p>
  <a href="studioc/CHANGELOG.md"><img src="https://img.shields.io/badge/version-0.9.5-C2410C?style=flat-square" alt="Version 0.9.5"></a>
  <a href="SPEC.md"><img src="https://img.shields.io/badge/spec-studio%2F1-16181D?style=flat-square" alt="Spec studio/1"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B%20(stdlib)-26427A?style=flat-square" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/modules-8%20%C2%B7%2014%20Built--in%20Skills-15803D?style=flat-square" alt="8 Modules, 14 Skills">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-6B7280?style=flat-square" alt="MIT License"></a>
</p>

<p>
  <a href="#怎么工作的">怎么工作的</a> ·
  <a href="#8-个模块和内置-skill">8 个模块</a> ·
  <a href="#五个平台的待发布做法08-publish">平台支持</a> ·
  <a href="#安装和使用">安装和使用</a> ·
  <a href="#接入风格-skill">接入风格</a> ·
  <a href="#命令速查">命令速查</a> ·
  <a href="SPEC.md">文件格式</a> ·
  <a href="studioc/CHANGELOG.md">更新记录</a>
</p>

</div>

---

## 为什么做 Studio C

单独一个视频 skill 做得了画面，但真正做一条能发出去的片，前后还要写稿、精修口播、找素材配乐、审片、查违规、一个个平台填表。把这些全塞进一个大 skill 会越来越乱，拆成一堆散装工具又得自己来回倒腾文件。

Studio C 的做法很简单：把整条流程切成 **8 个模块**，配一个只用 Python 标准库写的调度工具（`engine/studioc.py`）和一份统一的文件格式（[`studio/1`](SPEC.md)）。

- **只有总包和用户说大白话。** 子 skill 不直接打断你；总包按 [`studioc/references/talk.md`](studioc/references/talk.md) 全程去黑话、分阶段极简播报进度，有需要拍板的事记进 `questions.json`，到最近停顿点连同可直接照抄的回复示例一起问完。
- **少让你做决定。** 开做前一次问清风格、画幅、发布平台；过程中只在选题（没给题目时）、稿子确认、成片、封面标题、合规要改原意，以及登录/花钱/发布处停下来。其余按推荐直接做，收尾列一张「替你定了这些」。
- **每条片一个项目文件夹，配实时可视化进度看板。** 你发来的口播、文稿、参考视频先收进 `00-input/`，原件不动；每个模块只写自己编号的目录，读写状态靠 `.lock` 文件锁排队，所以 `03 配音` 和 `04 素材` 可以同时跑。开做即提供离线可双击打开的实时进度看板 `progress.html`（暖白/暗房双主题、小白/专业双视图、内嵌成片/配音播放、封面灯箱、分平台文案一键复制与红黄绿发前体检，每几秒自动无闪烁刷新）。
- **主 skill 加外接，随时可换。** 最核心的是 `05-edit` 里的风格 skill。别人写好的风格不用按 Studio C 重改，总包读懂后在 `adapters/` 写一份转换就能接上。以后升级 Studio C，只换总包本身，不动你装的 skill、配方和做过的片子。
- **几条硬规矩。** 临时占位配音（`voicetemp`）不让进终审和发布；配音只用本人或拿到授权的声音，用了 AI 配音自动联动 07/08 勾平台声明；成片要过 `-14 LUFS`、安全区、无黑屏检查；`08` 只把发布页填好，不点发布，不抢前台。

---

## 怎么工作的

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/architecture-light.png">
  <img alt="Studio C 8 个模块与文件交接图" src="docs/assets/architecture-light.png" width="100%">
</picture>

顺序：`01 → 02 → 07（稿子先查）→ 03 ∥ 04 → 05 → 06 → 07（发布前再查）→ 08`。

05 审片或 07 检查发现问题，按 `back_to` 退回负责的模块：字幕错字退回 `02`，时间不对退回 `03`，画面里的字退回 `05`，标题超长退回 `06`，只改受影响的部分。

---

## 8 个模块和内置 Skill

`v0.9.5` 已内置 **15 个原生与外接 skill**（覆盖 `01–08` 全链路，含 `topic` HKRR 选题、`wallstreet` 风格、`sound` 真录音效外接与 `cover`/`coverai` 两套 `06` 封面主 skill，并附 5 套公开风格转换层）：

| 模块 | 干什么 | 产出（见 [`SPEC.md`](SPEC.md)） | 内置 Skill | 角色 | 做什么 |
| :--- | :--- | :--- | :--- | :---: | :--- |
| **`01-topic`** | 选题 | `topic.md` | [`topic`](studioc/modules/01-topic/topic/SKILL.md) | 主 | **HKRR 选题**：发散 15 个筛到 7–8 个、核实数字、推荐 1–2 个，选定写 `topic.md`；账号选题记录放仓库外；给了稿子或口播自动跳过 |
| **`02-script`** | 写稿 / 转稿 | `script.json`、`facts.md` | [`script`](studioc/modules/02-script/script/SKILL.md) | 主 | 按账号风格档案写口播稿、整理原稿、`transcribe.py` 口播转稿、`lint.py` 查读法和长句、按意见只改受影响的句子 |
| **`03-voice`** | 配音 / 口播精修 | `voice.wav`、**`words.json` ★**、`[host.mp4]` | [`voicehost`](studioc/modules/03-voice/voicehost/SKILL.md)<br>[`voiceapi`](studioc/modules/03-voice/voiceapi/SKILL.md)<br>[`voicetemp`](studioc/modules/03-voice/voicetemp/SKILL.md) | 主<br>主<br>主 | **真人口播精修**：缩停顿、复用 ASR，口头语只给建议<br>**正式配音**：豆包 TTS（先报字数问过再调，带逐字时间）<br>**临时配音**：`edge-tts` 排时间线用（终审和发布硬拦） |
| **`04-assets`** | 找素材 | 素材文件、**`sources.json` ★** | [`media`](studioc/modules/04-assets/media/SKILL.md)<br>[`mediaclip`](studioc/modules/04-assets/addons/mediaclip/SKILL.md)<br>[`medianews`](studioc/modules/04-assets/addons/medianews/SKILL.md)<br>[`mediabgm`](studioc/modules/04-assets/addons/mediabgm/SKILL.md) | 主<br>外接<br>外接<br>外接 | **国内找素材**：人民网、B站、巨潮公告直连搜索和授权判断<br>**实拍视频**：只下要用的几秒、联系表、切点、原帧率抽帧<br>**新闻截图**：去悬浮条、等字体、量关键句的框<br>**配乐**：Mixkit / incompetech 选曲，记授权和 CC BY 署名，截长度 |
| **`05-edit`** | **剪辑出片** | `shots.md`、`film.mp4`、`review.json` | [`wallstreet`](studioc/modules/05-edit/wallstreet/SKILL.md)<br>[`sound`](studioc/modules/05-edit/addons/sound/SKILL.md) | 主 · 风格<br>外接 | **财经/科技解读**：16:9 横屏 + 9:16 竖屏，真人口播与无人动效双模式<br>**真录音效**：Freesound 实录拟音，默认只选 CC0，转 48k WAV 并登记出处（固定三步：写分镜表 → 风格 skill 出片 → 统一审片，`-14 LUFS` / 安全区 / 无黑屏，不过退回改，最多三轮） |
| **`06-cover`** | 封面·标题·标签 | `cover_*.png`、`meta.json`、`copy.md` | [`cover`](studioc/modules/06-cover/cover/SKILL.md)<br>[`coverai`](studioc/modules/06-cover/coverai/SKILL.md) | 主<br>主 | **代码抽帧版（0 元）**：视频抽帧再处理 + Playwright 4 套母版/6 画幅叠字 + 五平台标题标签强校验<br>**AI 生图动作版**：锁脸 + 动作道具互动生图（三层本机隔离 API，零密钥入库）+ 160px 缩略图联系表 + 五平台标题标签打包 |
| **`07-compliance`** | 合规审核 | `issues.json`、`report.md` | [`check`](studioc/modules/07-compliance/check/SKILL.md) | 主 | 稿子写完和发布前各查一次；37 条法规/平台规则（核实至 `2026-12-01`）；抽帧拼联系表 + OCR；拦截临时音色和禁商配乐 |
| **`08-publish`** | 待发布 | `<平台>.json` | [`publish`](studioc/modules/08-publish/publish/SKILL.md) | 主 | 抖音 / B站 / 视频号自动填并回读核对；小红书手动交接；X 文字当先交接；自动把 `x_credit` 署名加到简介末尾；**不点发布** |

> **★ 两条定死的交接**：整个系统只锁死 `03-voice/words.json`（逐字时间轴）和 `04-assets/sources.json`（出处、授权和 `x_credit` 署名）。别的格式对不上，由总包负责转换。

### 手里有什么，就从哪开始

| 你发给 Studio C 的 | 怎么走 |
| :--- | :--- |
| 只有一个题目 | `01 选题` → `02 写稿` → `07 稿子先查` → `03 配音 ∥ 04 素材` → `05` → `06` → `07 发布前` → `08` |
| 写好的稿子 | 跳过 `01`，从 `02` 整理开工 |
| 真人口播视频 / 录音 | 跳过 `01`，`02` 先转稿校错字 → `03` 走 `voicehost` 去停顿对齐 → `04` 找素材 → `05～08` |
| 已经剪好的 `.mp4` | 直接收成 `05-edit/film.mp4`，从 `06 封面标题` 往后走 |
| 只要其中一样 | 比如「只精修口播」「只查能不能发」「只填发布页」，只跑对应模块（要发出去的加上 `07`） |

---

## 五个平台的待发布做法（08 `publish`）

所有平台都守四条线：**不点发布、不存草稿、不定时、不抢前台**。需要登录的平台在专用浏览器里由你自己扫码，脚本不碰密码和验证码。

| 平台 | 代号 | 标题上限 | 做法 | 说明 |
| :--- | :---: | :---: | :---: | :--- |
| **抖音** | `douyin` | 30 字 | 自动填（真账号实测） | 传视频、填标题简介话题、传竖横封面、按需勾 AI 声明，每项填完读回来核对再截图 |
| **B 站** | `bilibili` | 80 字 | 自动填（真账号实测） | 支持分区（`per_platform.bilibili.zone`）和转载来源，自动追加配乐署名 |
| **微信视频号** | `channels` | 16 字（短标题） | 自动填 | 超 16 字退回 `06` 改短，不硬截断 |
| **小红书** | `xiaohongshu` | 20 字 | 手动交接 | 小红书风控最严，不做页面自动操作；把文案写进 `work/xiaohongshu_文案.md` 并打开素材目录 |
| **X (Twitter)** | `x` | 280 字符 | 文字当先交接 | 中文按 2 字符、网址按 23 字符算，查 140 秒视频上限；在你自己已登录的浏览器里打开发帖框，正文已带上 |

---

## 安装和使用

### 1. 安装

整个 `studioc/` 文件夹就是一个完整的 skill。拷进 Claude Code、Codex、OpenClaw、Cursor、WorkBuddy、ZCode 等任何支持 `SKILL.md` 的 Agent 的 skills 目录就能用，子 skill 都在它里面，不会把 Agent 顶层的 skill 列表撑长。

最省事：把仓库链接发给 Agent，让它把 `studioc/` 装进 skills 目录并跑一遍 `doctor`。

手动装（以 Claude Code 为例）：

```bash
git clone https://github.com/HeyChengC/studioc.git /tmp/studioc-repo
cp -r /tmp/studioc-repo/studioc ~/.claude/skills/studioc
```

Windows PowerShell：

```powershell
git clone https://github.com/HeyChengC/studioc.git "$env:TEMP\studioc-repo"
Copy-Item -Recurse -Force "$env:TEMP\studioc-repo\studioc" "$HOME\.claude\skills\studioc"
```

### 2. 检查环境

引擎本身只用 Python 标准库。各个内置和外接 skill 需要的工具和包，一条 `doctor` 一起查：

```bash
python ~/.claude/skills/studioc/engine/studioc.py doctor
python ~/.claude/skills/studioc/engine/studioc.py doctor --fix      # 国内镜像自动装能装的（winget/brew、华为云 PyPI、npmmirror）
python ~/.claude/skills/studioc/engine/studioc.py doctor --only publish voicehost
```

字体和模型文件（比如 `faster-whisper` 的 `large-v3`）不会偷偷替你下，只给提示。

### 3. 直接说话就能用

```text
# 做一条新片
用 Studio C 做一条 60 秒竖屏短视频，讲「为什么金价大涨但金矿股跑输」，准备发抖音和视频号

# 丢真人口播直接出片
把这段口播 D:\raw\talk.mp4 交给 Studio C 做成片，16:9 横屏发 B 站

# 只做其中一步
用 Studio C 帮我查一下 D:\final\demo.mp4 发抖音和小红书有没有合规风险

# 装一个风格 skill
用 Studio C 装 https://github.com/HeyChengC/wallstreet-explainer

# 存成配方，下次直接套
把这条片的模块组合存成配方「财经竖屏口播」
用「财经竖屏口播」配方做一条新片，题目是……
```

---

## 接入风格 Skill

风格 skill 放在 `05-edit` 里（比如开源的 [`wallstreet-explainer`](https://github.com/HeyChengC/wallstreet-explainer)），不需要按 Studio C 重写：

1. 跟 Agent 说「用 Studio C 装 `<链接或文件夹>`」；
2. 总包按 [`studioc/references/intake.md`](studioc/references/intake.md) 判断它归哪个模块、是主还是外接，放进对应目录；
3. 输入输出和 `studio/1` 不一样的，总包自动在 `studioc/adapters/` 写一份转换说明；
4. 记进 `registry.json`，跑一遍 `doctor` 查新依赖。

想自己写新模块、外接 skill 或格式转换，看 [**CONTRIBUTING.md**](CONTRIBUTING.md)。

---

## 项目文件夹长什么样

每做一条新片，Studio C 在 `projects_root`（默认当前目录的 `studioc-projects/`，可在 `studioc/config.json` 改）下建一个独立文件夹：

```text
<projects_root>/
├── _profiles/<账号>/spoken.md        账号口播风格档案（独立于 skill，升级不动）
└── 2026-12-02_黄金为什么反而跌/
    ├── project.json                  画幅、时长、平台、配方和各模块状态
    ├── questions.json                子 skill 交回给总包的待问问题
    ├── log.jsonl                     每步运行日志（也是风格的验证记录）
    ├── progress.html / progress.js   离线实时可视化进度看板（自动无闪烁刷新，可看片/听音/复制文案）
    ├── 00-input/                     你给的原件，不改：ref/ script/ audio/ host/ other/
    ├── 01-topic/                     topic.md
    ├── 02-script/                    script.json  [facts.md]
    ├── 03-voice/                     voice.wav  words.json ★  [host.mp4]
    ├── 04-assets/                    <素材文件>  sources.json ★
    ├── 05-edit/                      shots.md  film.mp4  review.json  work/
    ├── 06-cover/                     cover_*.png  meta.json
    ├── 07-compliance/                issues.json  report.md  work/
    └── 08-publish/                   douyin.json  bilibili.json  channels.json ...
```

完整文件格式看 [**SPEC.md**](SPEC.md) 和 [**studioc/references/spec.md**](studioc/references/spec.md)。

---

## 命令速查

`studioc/engine/studioc.py` 只用 Python 标准库。平时 Agent 在后台调，排查时也可以自己跑：

| 命令 | 做什么 |
| :--- | :--- |
| `studioc.py new <父目录> "<题目>" [--goal ...] [--aspect 9:16] [--duration 60] [--platforms douyin,bilibili]` | 建项目文件夹、`project.json` 和 `progress.html` |
| `studioc.py add <项目> <文件> --kind host\|ref\|script\|audio\|other [--note "..."]` | 把原件收进 `00-input/`（不改原文件，重名自动编号） |
| `studioc.py format <项目> [--aspect 9:16] [--duration 60\|0] [--platforms ...]` | 改画幅、时长（`0` 清空）或发布平台 |
| `studioc.py estimate <项目>` | 按配音、口播、音频或稿子字数（4.5 字/秒）估片长 |
| `studioc.py set <项目> <模块> todo\|doing\|done\|skip\|back [--skill ...] [--addons ...] [--progress 0.4]` | 改模块状态并刷新进度页 |
| `studioc.py log <项目> <模块> <skill> [--in ...] [--out ...] [--note "..."]` | 往 `log.jsonl` 追记一步 |
| `studioc.py check <项目> [模块 ...] [--deep]` | 检查文件格式；`--deep` 用 ffprobe/ffmpeg 查画幅、时长、响度和黑屏 |
| `studioc.py ask / answer <项目> ...` | 子 skill 记待问问题 / 总包写回用户回答 |
| `studioc.py prefer [<模块> <skill> [--addons ...] \| --clear <模块>]` | 查看或记下每个模块的默认 skill（`voicetemp` 不让记成默认） |
| `studioc.py recipe <项目> "<配方名>"` | 把这次的模块组合存进 `recipes/<名>.json` |
| `studioc.py doctor [--fix] [--only <skill> ...]` | 查环境，加 `--fix` 走国内镜像自动装 |
| `studioc.py progress <项目>` · `open <项目>` · `version` | 刷新进度页（自动升级旧页）/ 浏览器主动打开实时进度页 / 看当前版本 |

<details>
<summary><strong>环境变量参考（点击展开）</strong></summary>

密钥和本机路径走环境变量，不写进代码也不贴进对话。`v0.7.0` 统一用 `STUDIOC_*`，同时自动认旧的 `STUDIO_*` 变量和旧默认目录：

| 环境变量 | 谁用 | 干什么 |
| :--- | :---: | :--- |
| `STUDIOC_TTS_KEY` | `03 voiceapi` | 火山引擎新版控制台 API Key（兼容 `DOUBAO_API_KEY`、`VOLC_TTS_KEY`；旧版控制台用 `DOUBAO_APP_ID` + `DOUBAO_ACCESS_KEY`）。也可以不用环境变量：`api_voice.py --init` 在仓库外生成本机 `voice_api.json` 再填 |
| `STUDIOC_TTS_VOICE` | `03 voiceapi` | 音色 ID（兼容 `DOUBAO_VOICE`；本人复刻音色一般以 `S_` 开头） |
| `STUDIOC_OWN_VOICES` | `03 voiceapi` | 确认过是本人或已授权的音色 ID，逗号分隔；不在里面的音色不合成 |
| `STUDIOC_TTS_RESOURCE` | `03 voiceapi` | 可不设（兼容 `DOUBAO_RESOURCE`）；`S_` 开头默认用 `seed-icl-2.0`，其余用 `seed-tts-2.0` |
| `STUDIOC_TTS_RATE` | `03 voiceapi` | 可不设；语速 -50 到 100，0 是原速 |
| `WHISPER_MODEL` | `02 / 03` | `faster-whisper` 模型名，默认 `large-v3` |
| `STUDIOC_CACHE_DIR` | `04 mediabgm` | 曲库目录和配乐缓存（兼容 `STUDIO_CACHE_DIR`） |
| `STUDIOC_BROWSER_DIR` | `08 publish` | 专用发布浏览器的登录态目录（兼容 `STUDIO_BROWSER_DIR`） |
| `STUDIOC_BROWSER` | `08 publish` | 指定本机 Chrome / Edge 路径（兼容 `STUDIO_BROWSER`） |
| `STUDIOC_BROWSER_PROXY` | `08 publish` | 默认不走代理，设 `system` 跟系统代理（兼容 `STUDIO_BROWSER_PROXY`） |

</details>

---

## 更新 Studio C 和当前状态

### 更新时动什么、不动什么

拿到新版后对 Agent 说「更新 Studio C」：

- **换掉**：`SKILL.md`、`CHANGELOG.md`、`engine/`、`references/`、`assets/`
- **不动**：`config.json`、`registry.json`、`env.json`、`modules/`、`adapters/`、`recipes/`，以及你的所有项目和 `_profiles/`

### 当前状态（v0.9.0）

- [x] 总包交互规范：`references/talk.md` 小白大白话、去黑话、多段极简进度同步与带回复示例的停顿确认
- [x] 重新设计 `assets/progress.html` 进度页：离线 `file://` 实时可视化制片预览看板（暖白/暗房双主题、小白/专业双视图、成片/配音内嵌播放、封面对比与灯箱、分平台文案一键复制、红黄绿发前体检）
- [x] `02-script`：`script`（风格档案、写稿、整理原稿、口播转稿、lint）
- [x] `03-voice`：`voicehost`、`voiceapi`（豆包实测通过）、`voicetemp`（终审与发布硬拦）
- [x] `04-assets`：`media`、`mediaclip`、`medianews`、`mediabgm`（国内直连、出处授权、CC BY 自动署名）
- [x] `05-edit`：`wallstreet` 双画幅双模式、`sound` 真录音效（已完成 9:16 财经无人口播全链路 `01→07` 串测）
- [x] `06-cover`：`cover`（0 元本地代码版）+ `coverai`（AI 动作感生图版），含五平台标题与短标题校验
- [x] `07-compliance`：`check`（37 条规则核实至 `2026-12-01`）
- [x] `08-publish`：`publish`（五平台待发布交接：抖音/B站/视频号自动填、小红书手动交接、X 文字当先）
- [ ] 用真人口播从 `00` 跑到 `08` 完整串测含发布页填表
- [x] 补齐 `01-topic` 默认选题主 skill（`topic`，2026-12-10）

完整记录见 [**studioc/CHANGELOG.md**](studioc/CHANGELOG.md) 和 [**studioc/TODO.md**](studioc/TODO.md)。

---

## 许可、致谢与联系

- **许可**：[MIT License](LICENSE)。
- **第三方致谢**：
  - `check` 的检查思路参考了 `xilo-guoshen`（MIT），见 [`studioc/modules/07-compliance/check/NOTICE.md`](studioc/modules/07-compliance/check/NOTICE.md)；
  - `publish` 抖音发布页的页面结构参考了 `social-auto-upload`（MIT）并按「只填不发、回读核对」重写，见 [`studioc/modules/08-publish/publish/NOTICE.md`](studioc/modules/08-publish/publish/NOTICE.md)；
  - `sound`（真录音效）的思路参考了 [vibe-motion/sound](https://github.com/vibe-motion/sound)。Studio C 里的代码和说明是自己重写的，不包含原仓库的文件。
- **说明**：配音只用本人或拿到授权的声音；素材授权和最终发布内容的合规责任由使用者自己承担，合规检查只作发布前自查，不保证过审。
- **联系**：微信 `Yangdavee`（加的时候备注来意） · GitHub [@HeyChengC](https://github.com/HeyChengC)
