---
name: wallstreet
description: Studio C · Wallstreet（华尔街式财经/科技解读 05-edit 原生风格，v2.7.1）：1–3 分钟深度财经/科技/商业解读短片，同时支持 16:9 横屏（1920×1080，33 场景 + host 口播层 + 手写档）和 9:16 竖屏（1080×1920，20 个精装 vp-* 组件 + 4 种真图道具 + 29 个 v-* 场景）。按项目有无 03-voice/host.mp4 自动切真人口播模式或无人动效包装模式：真实人物、新闻原文截图和官方画面作主角，图形只演钱和关系，细斜纹深蓝织物底，克制 2.5D，镜镜承接。直接读取 Studio C 标准文件并交付 05-edit/shots.md、05-edit/film.mp4 和 05-edit/review.json，无需 adapter。
---

# Studio C · Wallstreet（华尔街式财经/科技解读 2.7.1）

**讲一笔账：真的人、真的新闻、真的画面作证据，图形把数字和关系演出来；每一镜都接住上一镜的东西往下走。**

## 由 Studio C 调用，只做 05 剪辑出片

这是 Studio C 的原生风格 skill（`registry.json` 里 module `05-edit`、role `main`、kind `style`、**无需 adapter**）。下文 `S` 指 `studioc` 根目录；本 skill 的命令均在本目录 `S/modules/05-edit/wallstreet/` 下执行，并直接传入 Studio C `<项目>` 路径。

| 项目 | 约定 |
|---|---|
| 读 | `project.json`（`format.aspect` 画幅与目标时长）；`02-script/script.json`（句子 id 与字幕正文）；`02-script/facts.md`（有就读，只抄「已核」数字与事实，R29）；`03-voice/words.json`（逐字 `[字, 起, 止]` 与音视频路径）；`[03-voice/host.mp4]`（真人口播模式）；`04-assets/sources.json` 与 `[04-assets/news/news.json]`（真素材与新闻荧光笔坐标） |
| 交 | `05-edit/shots.md`（严格照 `S/references/shots-template.md`，能过 `studioc.py check <项目> 05`）、`05-edit/film.mp4`（主成片：16:9 出 1920×1080，9:16 出 1080×1920）、`05-edit/review.json`（技术底线 + 审美复核） |
| 中间文件 | 全放 `05-edit/work/`：`index.html`、`film.css`、`film.js`、`timeline.json`、`script.json`、`sources_map.json`、`sfx.json`、`lib/`、`fonts/`、`assets/`（`kit/`、`img/`、`clips/`、`cut/`）、`sfx/`、`stills/`、`out/`、`preview.mp4`、`mix_master.wav`、`check.json`、`sheet.jpg`、`frame_latest.jpg`、`review_<n>.json` |
| 不做 | 选题（01）、写稿（02）、配音与逐字识别对齐（03）、素材搜寻下载与新闻网页截图（04）、封面标题标签（06）、合规审核（07）、发布（08）。发现上游问题写进 `review.json` 的 `back_to` 退回对应模块（错字/待核事实 → `02-script`；开口晚于 0.5s/临时配音/口播错字 → `03-voice`；缺真素材/留了占位图 → `04-assets`） |
| 不直接问用户 | 需要用户拍板的走 `python S/engine/studioc.py ask <项目> 05-edit "<问题>" --skill wallstreet --options <甲> <乙> --default 0`，写完先按默认继续，等 Studio C 汇总后答复 |
| 不抢前台 | Playwright 始终 `headless: true` 运行；严禁调用 `webbrowser.open`、`os.startfile`、`explorer`、`start`、`page.bring_to_front()` 或弹出播放器/文件夹窗口 |
| 声音底线 | 正式成片的配音与口播仅使用用户本人或取得本人授权的声音；若 `03-voice/words.json` 含 `x_tts.temp: true`，可先出预览片，但正式交片前须退回 `03-voice` 换正式配音重渲 |

## 先定画幅与模式（`new_film.mjs` 自动识别）

### 1. 双画幅（读 `project.json` 的 `format.aspect`）

| `format.aspect` | 主成片 `05-edit/film.mp4` | 舞台与场景库 | 先读 |
|---|---|---|---|
| `16:9`（或未写） | **1920×1080** | 横屏版：33 个标准场景 + `host.js` 口播层 + `line`/`chain` + 手写档 `custom` | `references/thinking.md`、`references/motion.md`、`references/rules.md`、`kit/README.md` |
| `9:16` | **1080×1920** | 竖屏版：默认优先 **20 个精装 `vp-*` 组件** + 4 种真图道具 `props`（一个取自画面的主强调色 + 三个低饱和伴色），辅以 29 个 `v-*` 场景 | **`kit/VERTICAL.md`**（从最前面「精装组件 vpro」开始读） |
| 其他（如 `3:4`、`1:1`） | 不强行拉变形 | 先按最接近的 9:16 或 16:9 初始化，同时用 `studioc.py ask` 问用户改用 9:16/16:9 还是换风格 | — |

如需另出第二画幅（例如主片 16:9、附带 9:16 竖版），可用 `node scripts/render.mjs <项目> --film --out-film <项目>/05-edit/film_9x16.mp4`。

### 2. 双模式（自动按 `03-voice/host.mp4` 切换）

| 模式 | 判定条件 | 横屏 16:9 做法 | 竖屏 9:16（vpro）做法 |
|---|---|---|---|
| **真人口播模式** | 存在 `03-voice/host.mp4`（或 `words.json` 有 `video`） | 先读 `references/presenter.md`；她是片子的「地面」，用 `KIT_HOST.use(K,{faceY})` + 7 种样子（房间 / 挂墙 / 换世界 / 竖窗 / 圆窗），只在段落门上换样子（30 秒 ≤ 4–5 次，每段 ≥ 3 秒） | 同一套 `vp-*` 镜头表，在 `KIT_VERT.use` 打开 `host:{name:'host'}`；口播保持亮不压黑，主强调色用 `pick_accent.py` 取自她的一帧；证据镜头自动右上角带圆头像 |
| **无人动效包装模式** | 仅有 `03-voice/voice.wav` 与 `words.json` | 当事人实拍抠像站巨字前面（`person`），新闻桌面（`desk`）、原文刷黄（`article`）、圆盘关系网（`discs`/`network`）、实拍（`footage`）交替推进 | 同一套 `vp-*` 镜头表，不写 `host`，用 `KIT_VPRO.theme({accent, bg})` 给无口播镜头垫主图；第 1 镜把道具做大放中间、词往上挪 |

**竖屏开工第一步是并排对照**：对照 `examples/nvda-vertical/frames.jpg`（有口播）或 `frames_nohost.jpg`（无人）盯住五样：亮度（口播别压黑）、颜色（从口播/主图取主色 + 三个低饱和伴色，不默认金字棕边）、大小（做大、敢出框）、道具真假（真照片抠图或透明素材，不用代码画）、落定后动不动（一个像素不动）。

## 硬规矩摘要（完整编号 R1–R43、竖屏 V1–V6 见 `references/rules.md`）

1. **真东西是主角（R7、R8、R37–R40）**：横屏真素材镜头 ≥ 40%（向上取整），正式片严禁保留一张 `assets/kit/ph/` 占位图；素材全部来自 `04-assets/sources.json`。凡出现在 `film.mp4` 中的本地自制或 AI 生成视觉背景图 / 3D 道具图（如存放在 `05-edit/work/assets/img/` 下的图片），也须同步补登记进 `04-assets/sources.json`（`src_url` 填 `"self"` 或 `"generated"`），确保 `07-compliance` 实现 100% 素材可溯源。自排页面（`mock`/`headlines`/`flash`）不仿真实媒体版式与标志。
2. **克制画风与配色（R9–R13、V1–V2）**：横屏底只用细斜纹织物（`navy`/`charcoal`/`wine`，酒红最多一段），颜色光只在 `person` 身后，不用满屏 3D 与浮尘；同一公司全片同一颜色。竖屏用 `pick_accent.py` 取主色配三伴色，口播保持亮。
3. **一镜一主角、镜镜承接（R1–R6、R30–R33）**：每镜必填 `says`（观众多懂了什么），按决策表选场景；东西朴素出现，大运动交给镜头和原地换状态；同一种 `enter` 不连用，竖屏只用硬切。
4. **时刻挂在字上、开头快（R20–R26）**：所有时刻写成 `'@l03:关键词'`，不写死秒数；0.5 秒内开口（晚于 0.5 秒退回 `03-voice`）；第 0 帧就有实质画面；实拍停 ≥ 1.5s，原文刷黄后停 ≥ 1s。
5. **事实、字数与安全区（R14–R19、R27–R29）**：数字/引语只抄 `02-script/script.json` 与 `facts.md`「已核」行；滚数全片 ≤ 2 次且仅用于累加；横屏避开 y ≥ 900 字幕带，竖屏内容在 y 0–1574、单个分句 ≤ 14 字（`subMax:12`）。
6. **两档画风同一标准（模板档 + 手写档）**：默认用模板档 `K.film([...])`；仅个别镜头模板对不上时用 `scene:'custom'`（调用 `stage25d.js` / `moves.js`），不为了套模板硬凑画面。
7. **底线可验证（R41–R43）**：`render.mjs <项目> --check` 零报错、`05-edit/shots.md` 过 `studioc.py check <项目> 05`、`05-edit/film.mp4` 响度 -14 ± 1 LUFS、真峰值 ≤ -1.0 dBFS、画幅和时长达标、`05-edit/review.json` 齐全。
8. **财经画面文案与 OCR 避雷**：财经解读的大字标题、眉标（eyebrow）等浮层避免出现字面「无风险」等绝对化措辞（优先改用「国债收益率风向标」等客观表述）；新闻头图卡片入画前须裁掉银行/机构客服热线栏（如 `95566`、`400…` 等号码），防止平台 OCR 误判为导流信息或违规承诺。

## 流程（对齐 Studio C 05 固定三步：导演表 → 出片 → 审片）

长耗时步骤及时向进度页报进度：`python S/engine/studioc.py set <项目> 05-edit doing --progress 0.6 --note "渲染 1080 成片"`。

| 站 | 做什么 | 命令 → 产出 |
|---|---|---|
| 0 盘点与初始化 | 读 `project.json`、`script.json`、`facts.md`、`words.json`、`sources.json`；自动建 `05-edit/work/`、转换 `words.json` → `timeline.json`、生成 `sources_map.json` 和初始 `sfx.json`；查第一句开口 ≤ 0.5s | `node scripts/new_film.mjs <项目>` → `05-edit/work/` |
| 1 导演表 | 写 `05-edit/shots.md`（严格照 `S/references/shots-template.md`，含全片节奏与每镜七栏）；横屏真人口播先分段再排镜，竖屏先写五行导演定调（一句话、最重一镜、轻重三档、呼吸、要图处） | `05-edit/shots.md`；`python S/engine/studioc.py check <项目> 05`（此时只看 shots.md 格式项） |
| 2 抽帧与抠像（按需） | 有 `03-voice/host.mp4` 必按原生帧率抽口播帧；有 `04-assets` 视频实拍按需抽帧；需挂墙/换世界/当事人立绘/透明道具时抠像；竖屏用 `pick_accent.py` 取主强调色 | `python scripts/extract_clips.py host <项目>`；`python scripts/extract_clips.py clip <项目> <名> <id或路径> --from <起> --dur <长>`；`python scripts/matte.py` / `cut_img.py` / `pick_accent.py` |
| 3 写镜头表与查表 | 把导演表一镜对一镜写成 `05-edit/work/film.js`（素材直接写 `'04-assets/...'` 或 `F.asset('<id>')`），跑 `--check` 查参数、规矩提醒和 `shots.md` 对表，改到零报错 | `node scripts/render.mjs <项目> --check` → `05-edit/work/out/check.json` |
| 4 看帧与联系表 | 出每镜三帧联系表与关键时刻静帧（第 0 帧、开口后 0.3s、关键动作），确认构图、字距、亮度、安全区、无占位图 | `node scripts/render.mjs <项目> --sheet` → `work/out/sheet.png`；`node scripts/render.mjs <项目> --stills 0,0.5,3.2` → `work/stills/` |
| 5 音效与混音 | 合成 4 样无版权基础音效（或配合 `05-edit/addons/sound`），写 `05-edit/work/sfx.json`（配乐直接指 `04-assets/audio/...`），两遍 loudnorm 混音到 -14 LUFS 并核验 | `python scripts/sfx_synth.py <项目>` → `work/sfx/*.wav`；`python scripts/mix.py <项目> --check` → `work/mix_master.wav` |
| 6 预览与成片 | 先出 720p 带声预览查节奏与口播对位，定稿后只渲一次 1080 主成片（横屏 1920×1080 / 竖屏 1080×1920）并自动混音封装成 `05-edit/film.mp4` | `node scripts/render.mjs <项目> --preview [--range 0:15]` → `work/preview.mp4`；`node scripts/render.mjs <项目> --film --workers 2` → **`05-edit/film.mp4`** |
| 7 自检与审片 | 跑底线自检生成 `work/sheet.jpg`（≤988px）并写 `05-edit/review.json`；对照 `references/review.md` 看图并查连续帧（`strip.py`），有风格问题补进 `issues` 设 `pass: false` 按 `back_to` 退回（最多三轮）；最后跑 Studio C 统一深检 | `python scripts/check.py <项目> --write-review [--motion]` → **`05-edit/review.json`**；`python S/engine/studioc.py check <项目> 05 --deep` |

## 导演表：`05-edit/shots.md` 写法

格式严格遵守 `S/references/shots-template.md`，标题行 `## 镜 n ｜ 起–止 秒` 与七个必填栏名一字不改（`studioc.py check` 和 `scripts/check.py` 按此校验）：

- 开头四行：
  - `时长`：`03-voice/words.json` 的 `duration`
  - `画幅`：`1920x1080`（16:9）或 `1080x1920`（9:16）
  - `这条片要观众懂`：一句话主旨
  - `参考代号`：`W = wallstreet 组件画廊 kit/gallery/ 与样例 examples/`；若 `00-input/ref/` 有用户参考片，追加 `U = 00-input/ref/<文件名> <秒数> 秒`
- 每一镜七栏：
  - `观众要懂`：一句话具体结论（即 `film.js` 的 `says`）
  - `屏上有什么`：底色/口播形态（房间/挂墙/换世界/圆窗/竖窗或竖屏 vp 组件）+ 主物件 + 屏上文字
  - `怎么变`：挂在哪个词（`@l02:关键词`）、镜头怎么走或状态怎么变、停多久
  - `怎么接上一镜`：横屏写承接物件与 `enter` 走法，竖屏写硬切与承接关系；第 1 镜写「开场」
  - `对应参考`：如 `W vp-newspile` / `W desk` / `U 0:04–0:08`
  - `哇点`：这一镜抓人的那一刻（铺垫镜写「无：铺垫，给下一镜让路」）
  - `素材来源`：`03-voice/host.mp4`、`04-assets/sources.json` 的素材 id 与路径、`02-script/facts.md` 行号，或「代码生成」
  - `声音（可选）`：人声/原声 + 音效落点 + 配乐起伏

示例（9:16 竖屏一镜）：

```markdown
## 镜 1 ｜ 0.0–3.8 秒
- 观众要懂：金价在打仗时反而大跌，打破常识
- 屏上有什么：真人口播全屏亮底；胸口先后落出「乱世买黄金」「反跌 7%」两行立体词（主强调色取自口播画面）；底沿字幕、底部平台留白黑条
- 怎么变：0.2s 开口即出画面；说到「反跌」景别硬切 1.16 倍，「反跌 7%」整行翻出后完全静止
- 怎么接上一镜：开场
- 对应参考：W vp-words
- 哇点：「反跌 7%」翻牌落定瞬间配景别跳，反差立住
- 素材来源：03-voice/host.mp4；数据核自 02-script/facts.md 第 1 行；文字排版代码生成
- 声音（可选）：口播干声 + 轻底乐；「反跌」处叠 impact_low（-14 dB）
```

## 读哪份

| 在做什么 | 读 |
|---|---|
| 竖屏版（9:16）：vpro 20 组件、4 种道具、29 个 v- 场景、导演五行 | `kit/VERTICAL.md` |
| 横屏版（16:9）：33 个场景参数、时刻写法、接法与画廊 | `kit/README.md`、`kit/gallery/00_sheet.jpg` |
| 真人口播融合：七种样子、挂墙坐标、段落门换窗节奏 | `references/presenter.md` |
| 硬规则（R1–R43、V1–V6）与场景决策表 | `references/rules.md` |
| 怎么构思每一镜与镜镜承接 | `references/thinking.md`、`references/grammar.md` |
| 动效原理、量化目标、手法库与 2.5D 手感 | `references/motion.md` |
| 横屏视觉语言（舞台、巨字、圆盘、图表、字幕） | `references/style.md` |
| 开头钩子菜单 | `references/opening.md` |
| 05-edit 消费 `04-assets`、本地抽帧与抠像 | `references/assets.md` |
| 05-edit 音效、配乐让路与两遍 loudnorm 混音 | `references/audio.md` |
| 审片标准与 `review.json` 退回规则 | `references/review.md`、`S/references/review.md` |
| 踩过的坑与并排对照复盘 | `references/lessons.md` |
| 横竖屏 & 真人/无人完整示例 | `examples/`（`nvda-vertical`、`gold-rates`、`gold-rates-vertical`、`ai-burn-money`、`google-apple-20b`、`vpro-gallery`） |

## 工具（`scripts/`）

| 脚本 | 干什么 |
|---|---|
| `studioc_io.mjs` / `studioc_io.py` | Studio C 原生读写桥接：`project.json`、`script.json`、`words.json`（`[字, 起, 止]` 自动兼容对齐）→ `timeline.json`、`sources.json` + `news.json` → `sources_map.json`、字体目录自动发现 |
| `new_film.mjs` | 直接传 `<项目>` 自动按画幅与有无口播初始化或 `--sync` 更新 `05-edit/work/`；也支持离线 `--demo` / `--demo2` / `--demo-v` |
| `render.mjs` | 直接传 `<项目>`，Headless Playwright 逐帧渲染（自动挂载只读 `/04-assets/` 与 `/03-voice/`）：`--check`、`--sheet`、`--stills`、`--preview`、`--video --h 720|1080`、`--film`（出 `05-edit/film.mp4`）、`--moves` |
| `extract_clips.py` | 纯本地 05-edit 抽帧：`host <项目>` 按原片帧率抽 `03-voice/host.mp4`；`clip` / `batch` 抽 `04-assets/` 实拍到 `work/assets/clips/` 并登记 `counts.json` |
| `sfx_synth.py` | 合成 4 样无版权基础音效（`whoosh_soft`、`whoosh_up`、`impact_low`、`tick_soft`）到 `05-edit/work/sfx/` |
| `mix.py` | 直接传 `<项目>` 读 `03-voice/voice.wav`（或 `host.mp4`）+ `04-assets/audio/` BGM + `sfx.json`，两遍 loudnorm 到 -14 LUFS → `work/mix_master.wav`，支持 `--check`、`--mux` |
| `check.py` | 成片技术底线自检（画幅、时长、响度、真峰值、黑屏、`shots.md` 七栏与对表、占位图与开口检查、生成 ≤988px `work/sheet.jpg`），`--write-review` 写 `05-edit/review.json` 并归档旧版 |
| `cut_img.py` | 单图透明抠图（本地 `isnet-general-use.onnx`，用于 `vp-person` 与竖屏道具） |
| `matte.py` / `matte_clean.py` / `matte_despill.py` | 实拍逐帧抠人、清理与头肩中心跟踪、色边去溢色 |
| `pick_accent.py` | 从口播帧或主图提取竖屏 `vpro` 主强调色 |
| `motion_check.py` | 光流镜头运动量化检查（支持直接传 `<项目>`） |
| `sheet.py` / `strip.py` | 单帧拼联系表 / 8 帧连续动作条检查穿帮 |
| `film_base.js` / `moves.js` / `stage25d.js` | 渲染底座（兼容 `words.json` 与 `F.asset(id)`）、手法库、2.5D 分层工具 |

## 运行环境与字体

- 基础依赖：Node 18+、ffmpeg、ffprobe、Playwright 与 Chromium（本目录 `npm install && npx playwright install chromium`）、Python 3.10+（`numpy`、`Pillow`、`opencv-python`）。
- 可选抠像依赖（使用 `cut_img.py` / `matte.py` 时）：`onnxruntime-gpu`（N 卡）或 `onnxruntime`（CPU）及本机 `isnet-general-use.onnx` 模型。
- 商业可用字体（不随包分发，文件名以 `kit/kit.css` 为准）：`BebasNeue-Regular.ttf`、`AlimamaShuHeiTi-Bold.ttf`、`MiSans-Regular/Medium/Semibold/Bold.ttf`、`Montserrat-VF.ttf`、`Montserrat-Italic-VF.ttf`。放进系统字体目录、本目录 `fonts/`、环境变量 `WALLSTREET_FONTS_DIR` 或在 `studioc/config.json` 配置 `font_dirs`，`new_film.mjs` 会自动发现并接入。
