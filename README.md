<div align="center">

<h1>Studio C</h1>

<p>把做一条视频拆成 8 道工序的 Agent Skill。<br>选题、写稿、配音、找素材、剪辑、封面、合规检查，最后把各平台的发布页填好，发布键留给你自己点。</p>

<p>
  <a href="studioc/CHANGELOG.md"><img src="https://img.shields.io/badge/version-0.9.10-C2410C?style=flat-square" alt="Version 0.9.10"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-26427A?style=flat-square" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/skills-15-15803D?style=flat-square" alt="15 skills">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-6B7280?style=flat-square" alt="MIT License"></a>
</p>

<img src="docs/assets/hero.gif" alt="8 道工序依次插上" width="720">

<p><sub>上面这段截自 Studio C 的介绍片，那条片也是用 Studio C 做的。</sub></p>

<p>
  <a href="#实时进度页">进度页</a> ·
  <a href="#8-道工序">8 道工序</a> ·
  <a href="#剪辑风格">剪辑风格</a> ·
  <a href="#发布平台">发布平台</a> ·
  <a href="#安装">安装</a> ·
  <a href="#命令">命令</a> ·
  <a href="SPEC.md">文件格式</a>
</p>

</div>

---

## 为什么做

单个视频 skill 能把画面做出来，但一条片要真的发出去，前后还有一堆事：写稿、修口播、找素材和配乐、审片、查违规，再一个平台一个平台地填标题简介。全塞进一个大 skill 会越写越乱，拆成散装工具又得自己在中间倒文件。

Studio C 的做法是把流程切成 8 个模块，每个模块只读写自己编号的文件夹，模块之间用一份固定的文件格式（[`studio/1`](SPEC.md)）交接。调度只靠一个 Python 标准库写的脚本（`engine/studioc.py`），不用装额外的包。每个模块里的 skill 都能换，别人写好的风格 skill 也不用按 Studio C 改代码，写一份转换就能接进来。

用起来有几条固定的规矩：

- 只在要你拍板的地方停下来：稿子定不定、成片行不行、封面和标题选哪个，以及登录、花钱、发布这几件事。其余按推荐直接做，最后列出替你定了哪些。
- 配音只用你本人或拿到授权的声音。临时占位配音进不了终审和发布。用了 AI 配音，07 和 08 会提醒你勾平台的 AI 声明。
- 成片要过响度 `-14 LUFS`、字幕安全区和黑屏检查。没过就退回负责的那一步重做，只改有问题的部分。
- 08 只把发布页填好，不点发布、不存草稿、不定时。

---

## 实时进度页

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/progress-dark.jpg">
  <img src="docs/assets/progress-light.jpg" alt="Studio C 进度页：成片就绪，各平台的发布清单" width="100%">
</picture>

每个项目都会生成一个 `progress.html`，双击就能在浏览器里打开，不用起服务。做的过程中它几秒刷新一次，能看到现在到哪一步、每步花了多久、剪辑渲染到第几镜。做完以后可以直接在页面里看成片、听配音、对比几版封面，各平台的标题和简介点一下就能复制。浅色和深色都有，手机上也能看。

<img src="docs/assets/progress-stages.jpg" alt="配音、剪辑、封面、待发布四个阶段的页面" width="100%">

<p><sub>配音、剪辑、封面、待发布四个阶段的回看页面，截自一个真实项目。</sub></p>

---

## 8 道工序

| 模块 | 做什么 | 内置 skill | 交出来的文件 |
| :--- | :--- | :--- | :--- |
| 01 选题 | 按 HKRR 发散选题，核实关键数字，推荐 1 到 2 个。给了稿子或口播就跳过 | [`topic`](studioc/modules/01-topic/topic/SKILL.md) | `topic.md` |
| 02 写稿 | 按账号的口播风格写稿，或者整理你的原稿、把口播转成文字；查读音和长句 | [`script`](studioc/modules/02-script/script/SKILL.md) | `script.json`、`facts.md` |
| 03 配音 | 真人口播去停顿（`voicehost`）、豆包正式配音（`voiceapi`）、临时配音排时间线（`voicetemp`），都输出逐字时间轴 | [`voicehost`](studioc/modules/03-voice/voicehost/SKILL.md) [`voiceapi`](studioc/modules/03-voice/voiceapi/SKILL.md) [`voicetemp`](studioc/modules/03-voice/voicetemp/SKILL.md) | `voice.wav`、`words.json` |
| 04 素材 | 人民网、B 站、巨潮公告等国内来源直连搜索；实拍片段只下要用的几秒；新闻截图；配乐。每样都记出处和授权 | [`media`](studioc/modules/04-assets/media/SKILL.md) [`mediaclip`](studioc/modules/04-assets/addons/mediaclip/SKILL.md) [`medianews`](studioc/modules/04-assets/addons/medianews/SKILL.md) [`mediabgm`](studioc/modules/04-assets/addons/mediabgm/SKILL.md) | 素材文件、`sources.json` |
| 05 剪辑 | 先写分镜表，再交给风格 skill 出片，最后统一审片；音效可以从 Freesound 挑 CC0 实录 | [`wallstreet`](studioc/modules/05-edit/wallstreet/SKILL.md) [`sound`](studioc/modules/05-edit/addons/sound/SKILL.md) | `shots.md`、`film.mp4`、`review.json` |
| 06 封面 | 从成片抽帧做封面（本地跑，不花钱），或者用生图接口做动作感封面；按平台校验标题和标签长度 | [`cover`](studioc/modules/06-cover/cover/SKILL.md) [`coverai`](studioc/modules/06-cover/coverai/SKILL.md) | `cover_*.png`、`meta.json` |
| 07 合规 | 稿子写完查一次，发布前再查一次：37 条法规和平台规则，抽帧做 OCR，拦临时配音和不能商用的配乐 | [`check`](studioc/modules/07-compliance/check/SKILL.md) | `issues.json`、`report.md` |
| 08 待发布 | 抖音、B 站、视频号、X 在专用浏览器预填，公众号手动交接，小红书备好文案 | [`publish`](studioc/modules/08-publish/publish/SKILL.md) | `<平台>.json` |

默认顺序是 `01 → 02 → 07（先查稿子）→ 03 和 04 同时做 → 05 → 06 → 07（发布前）→ 08`。

模块之间只有两份文件是定死的：`03-voice/words.json`（逐字时间轴，剪辑和字幕都靠它对齐）和 `04-assets/sources.json`（每样素材的出处、授权和署名）。其他格式对不上的，由总包负责转换。

审片或合规检查发现问题，会退回负责的模块：字幕错字回 02，时间对不上回 03，画面里的字回 05，标题超长回 06。

### 手里有什么，就从哪开始

| 你交给 Studio C 的 | 从哪开始 |
| :--- | :--- |
| 一个题目 | 从 01 选题开始，走完全程 |
| 写好的稿子 | 跳过 01，从 02 整理稿子开始 |
| 真人口播的视频或录音 | 02 先转成文字校错字，03 用 `voicehost` 去停顿，再往下 |
| 已经剪好的 `.mp4` | 直接当成片，从 06 封面开始 |
| 只想做其中一步 | 比如「只查能不能发」「只填发布页」，只跑那一个模块 |

---

## 剪辑风格

05 剪辑用什么风格是可以换的。仓库里自带 [`wallstreet`](studioc/modules/05-edit/wallstreet/SKILL.md)：财经和科技解读，横屏竖屏都能出，有真人出镜和纯动画两种做法。下面是它的画面组件，一共 31 种：

<img src="studioc/modules/05-edit/wallstreet/kit/gallery/00_sheet.jpg" alt="wallstreet 的 31 种画面组件" width="100%">

<p>
  <img src="studioc/modules/05-edit/wallstreet/kit/gallery/gif/bars.gif" alt="柱子对比" width="32%">
  <img src="studioc/modules/05-edit/wallstreet/kit/gallery/gif/map.gif" alt="地图" width="32%">
  <img src="studioc/modules/05-edit/wallstreet/kit/gallery/gif/headlines.gif" alt="标题墙" width="32%">
</p>

其他开源风格都是单独的仓库，装好以后接进 Studio C 就能用：

| 风格 | 适合做什么 | 在 Studio C 里 |
| :--- | :--- | :--- |
| [`wallstreet-explainer`](https://github.com/HeyChengC/wallstreet-explainer) | 财经、科技解读 | 已内置 |
| [`comic-scroll-explainer`](https://github.com/HeyChengC/comic-scroll-explainer) | 竖屏长漫画解说，一份口播稿进去 | 已写好转换 |
| [`bighead-collage`](https://github.com/HeyChengC/bighead-collage) | 竖屏大头拼贴，讲一个人物的故事 | 已写好转换 |
| [`vibe-knowledge-film`](https://github.com/HeyChengC/vibe-knowledge-film) | 知识短片 | 已写好转换 |
| [`mixcut`](https://github.com/HeyChengC/mixcut) | 电影混剪：一句原台词立题，再用画面讲完 | 已写好转换 |
| [`petal-poem`](https://github.com/HeyChengC/petal-poem) | 古诗短片，诗里的动作由小花演出来 | 装的时候自动写转换 |
| [`healing-scene`](https://github.com/HeyChengC/healing-scene) | 30 秒治愈小场景 | 装的时候自动写转换 |

<img src="docs/assets/film-frames.jpg" alt="Studio C 介绍片里的几个镜头" width="100%">

<p><sub>Studio C 介绍片里的几个镜头：审片只退回有问题的镜头、接入你自己写的 skill、长漫画和古诗花开两种风格。</sub></p>

### 接入一个风格

风格 skill 不需要按 Studio C 重写：

1. 跟 Agent 说「用 Studio C 装 `<仓库链接或文件夹>`」。
2. 总包按 [`references/intake.md`](studioc/references/intake.md) 判断它归哪个模块，放进对应目录。
3. 它的输入输出和 `studio/1` 对不上的地方，总包在 `studioc/adapters/` 里写一份转换。
4. 登记进 `registry.json`，再跑一遍 `doctor` 查新依赖。

想自己写模块、外接 skill 或转换，看 [CONTRIBUTING.md](CONTRIBUTING.md)。

---

## 发布平台

| 平台 | 标题上限 | 做法 |
| :--- | :---: | :--- |
| 抖音 | 30 字 | 自动填：传视频、标题简介话题、横竖两张封面、AI 声明，每项填完读回来核对并截图 |
| B 站 | 80 字 | 自动填：支持分区和转载来源，配乐署名自动加到简介末尾 |
| 视频号 | 16 字 | 自动填：这里限的是短标题，超长会退回 06 改，不硬截 |
| 小红书 | 20 字 | 准备标题、正文和标签，建议手动发布 |
| X | 280 字符 | 在专用浏览器预填正文和视频，按账号能力预检时长 |
| 微信公众号 | 按稿件类型 | 备好标题和正文，在专用窗口手动填写 |

每条片预填前确认平台。专用浏览器保留登录状态，登录或验证由本人操作。

---

## 安装

整个 `studioc/` 文件夹就是一个 skill，子 skill 都在里面。拷进 Claude Code、Codex、Cursor、OpenClaw 等支持 `SKILL.md` 的 Agent 的 skills 目录就能用。

最省事的办法是把这个仓库的链接发给 Agent，让它把 `studioc/` 装进 skills 目录，再跑一遍 `doctor`。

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

### 检查环境

引擎只用 Python 标准库。各个 skill 要用的工具和包，用 `doctor` 一起查：

```bash
python ~/.claude/skills/studioc/engine/studioc.py doctor
python ~/.claude/skills/studioc/engine/studioc.py doctor --fix      # 走国内镜像把能装的装上
python ~/.claude/skills/studioc/engine/studioc.py doctor --only publish voicehost
```

字体和模型文件（比如 `faster-whisper` 的 `large-v3`）不会自动下载，只会告诉你缺什么、放哪。

### 用法

直接跟 Agent 说就行：

```text
用 Studio C 做一条 60 秒竖屏短视频，讲「为什么金价大涨但金矿股跑输」，发抖音和视频号

把这段口播 D:\raw\talk.mp4 交给 Studio C 做成片，16:9 横屏发 B 站

用 Studio C 查一下 D:\final\demo.mp4 发抖音和小红书有没有合规风险

用 Studio C 装 https://github.com/HeyChengC/comic-scroll-explainer

把这条片的模块组合存成配方「财经竖屏口播」，下次直接用
```

---

## 项目文件夹

每做一条片，Studio C 在 `projects_root`（默认是当前目录下的 `studioc-projects/`，可以在 `studioc/config.json` 里改）下建一个文件夹：

```text
<projects_root>/
├── _profiles/<账号>/spoken.md        账号的口播风格档案，升级 Studio C 不会动
└── 2026-12-02_黄金为什么反而跌/
    ├── project.json                  画幅、时长、平台、配方和各模块状态
    ├── questions.json                等你回答的问题
    ├── log.jsonl                     每一步的运行记录
    ├── progress.html                 实时进度页
    ├── 00-input/                     你给的原件，不改
    ├── 01-topic/                     topic.md
    ├── 02-script/                    script.json  facts.md
    ├── 03-voice/                     voice.wav  words.json
    ├── 04-assets/                    素材文件  sources.json
    ├── 05-edit/                      shots.md  film.mp4  review.json
    ├── 06-cover/                     cover_*.png  meta.json
    ├── 07-compliance/                issues.json  report.md
    └── 08-publish/                   douyin.json  bilibili.json  channels.json ...
```

`03` 和 `04` 可以同时跑，写状态时靠 `.lock` 文件排队，不会互相覆盖。完整的文件格式见 [SPEC.md](SPEC.md) 和 [studioc/references/spec.md](studioc/references/spec.md)。

---

## 命令

平时由 Agent 在后台调用，排查问题时也可以自己跑 `studioc/engine/studioc.py`：

| 命令 | 做什么 |
| :--- | :--- |
| `new <父目录> "<题目>" [--aspect 9:16] [--duration 60] [--platforms douyin,bilibili]` | 建项目文件夹和进度页 |
| `add <项目> <文件> --kind host\|ref\|script\|audio\|other [--partial]` | 把原件收进 `00-input/`，不改原文件 |
| `format <项目> [--full] [--aspect ...] [--duration ...] [--platforms ...]` | 改画幅、时长或发布平台，`--full` 补齐收尾步骤 |
| `published <项目> --platforms douyin,bilibili` | 把已确认的发布结果同步到工作台 |
| `estimate <项目>` | 按配音或稿子字数估片长 |
| `set <项目> <模块> todo\|doing\|done\|skip\|back` | 改模块状态，刷新进度页 |
| `check <项目> [模块 ...] [--deep]` | 检查文件格式；`--deep` 用 ffmpeg 查画幅、时长、响度和黑屏 |
| `ask` / `answer <项目> ...` | 记下要问你的问题 / 写回你的回答 |
| `prefer [<模块> <skill>]` | 查看或设置每个模块默认用哪个 skill |
| `recipe <项目> "<配方名>"` | 把这次的模块组合存成配方 |
| `doctor [--fix] [--only <skill> ...]` | 查环境 |
| `progress <项目>` · `open <项目>` · `version` | 刷新进度页 / 在浏览器里打开进度页 / 看版本 |

<details>
<summary>环境变量</summary>

密钥和本机路径都走环境变量或仓库外的本机配置文件，不写进代码。旧的 `STUDIO_*` 变量也认。

| 环境变量 | 谁用 | 做什么 |
| :--- | :---: | :--- |
| `STUDIOC_TTS_KEY` | `voiceapi` | 火山引擎 API Key（也认 `DOUBAO_API_KEY`、`VOLC_TTS_KEY`；旧版控制台用 `DOUBAO_APP_ID` + `DOUBAO_ACCESS_KEY`）。不想用环境变量，可以跑 `api_voice.py --init` 在仓库外生成本机配置 |
| `STUDIOC_TTS_VOICE` | `voiceapi` | 音色 ID，本人复刻音色一般以 `S_` 开头 |
| `STUDIOC_OWN_VOICES` | `voiceapi` | 确认是本人或已授权的音色 ID，逗号分隔；不在里面的不合成 |
| `STUDIOC_TTS_RESOURCE` | `voiceapi` | 可不设；`S_` 开头默认 `seed-icl-2.0`，其余 `seed-tts-2.0` |
| `STUDIOC_TTS_RATE` | `voiceapi` | 可不设；语速 -50 到 100，0 是原速 |
| `WHISPER_MODEL` | `script` / `voicehost` | `faster-whisper` 模型，默认 `large-v3` |
| `FREESOUND_API_KEY` | `sound` | 可不设；有就走 Freesound 官方接口，没有就读公开搜索页 |
| `STUDIOC_CACHE_DIR` | `mediabgm` | 曲库和配乐缓存目录 |
| `STUDIOC_BROWSER_DIR` | `publish` | 专用发布浏览器的登录状态目录 |
| `STUDIOC_BROWSER` | `publish` | 指定本机 Chrome / Edge 路径 |
| `STUDIOC_BROWSER_PROXY` | `publish` | 默认不走代理，设成 `system` 跟系统代理 |

</details>

---

## 更新

拿到新版后跟 Agent 说「更新 Studio C」。会换掉的是 `SKILL.md`、`CHANGELOG.md`、`engine/`、`references/`、`assets/`；不会动的是 `config.json`、`registry.json`、`env.json`、`modules/`、`adapters/`、`recipes/`，以及你所有的项目和 `_profiles/`。

每一版改了什么见 [CHANGELOG](studioc/CHANGELOG.md)，还没做完的见 [TODO](studioc/TODO.md)。

---

## 许可、致谢和联系

- 许可：[MIT](LICENSE)。
- `check` 的检查思路参考了 `xilo-guoshen`（MIT），见 [NOTICE](studioc/modules/07-compliance/check/NOTICE.md)。
- `publish` 抖音发布页的页面结构参考了 `social-auto-upload`（MIT），按「只填不发、回读核对」重写，见 [NOTICE](studioc/modules/08-publish/publish/NOTICE.md)。
- `sound` 的思路参考了 [vibe-motion/sound](https://github.com/vibe-motion/sound)，代码和说明是自己重写的，不包含原仓库的文件。
- 配音只用本人或拿到授权的声音。素材授权和发布内容的合规责任由使用者自己承担，合规检查只是发布前自查，不保证过审。
- 联系：微信 `Yangdavee`（加的时候备注来意） · GitHub [@HeyChengC](https://github.com/HeyChengC)
