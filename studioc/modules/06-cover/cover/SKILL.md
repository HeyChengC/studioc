---
name: cover
description: Studio C 06 封面·标题·简介·标签的主 skill。双轨出封面：默认 0 元从成片或口播抽清晰帧再处理并用代码精确叠字（4 套母版、6 种画幅、焦点避让与可选人压字景深）；用户上传头像或原照要求做换装动作感封面时，锁定人物身份先报价确认后生成无字动作底图再代码排字（无生图 API 则输出规范提示词或退回抽帧）。同步产出五平台合规标题、视频号短标题、简介、话题标签与 X 独立正文，写入 06-cover/meta.json 和 copy.md，默认停下给用户 3 选 1。Studio C 走到 06，或用户说"做封面""换封面""写标题和标签""只要封面"时用。
---

# 封面 · 标题 · 标签（cover）

把文案最值得点开的瞬间变成封面，并把各平台的标题、短标题、简介、标签和 X 正文一次打包好，停下来让用户挑。

## Studio C 规矩

- **只写本模块目录**：成图（`cover_*.png`）、元数据（`meta.json`）、可读文案（`copy.md`）与中间文件（`work/`）一律落在 `06-cover/`。唯一例外：用户明确确认调用 `gen_bg.py` 生成 AI 底图时，按 `spec.md` 自动登记到 `04-assets/sources.json`（`src_url: "generated"`），让 07/08 准确判断是否勾选 AI 声明。
- **不抢前台、不越权**：在 Studio C 里跑时不直接打断用户；必须用户拍板的项（选封面和标题、生图 API 付费确认、缺本人原照/多张人脸身份不明）交给总包或用 `python S/engine/studioc.py ask <项目> 06 "<问题>"` 汇总问。独立使用时可直接问。
- **零私密硬编码、严防误扣费**：不写死个人账号、API 密钥或本机绝对路径；调生图 API 前必须先跑报价预览，用户点头才加 `--yes` 扣费。

---

## 1. 读输入与选双轨

优先从项目读取：`project.json`（`platforms`、`format.aspect`、`input`）、`01-topic/topic.md`、`02-script/script.json`、`03-voice/words.json`（及 `host.mp4`）、`05-edit/film.mp4`、`05-edit/shots.md`、`04-assets/sources.json`（关注需署名的 `x_credit` 与可复用高清素材），以及用户本轮的新指令或上传图片。

- 接受「做一个封面，内容是【文案】」这类简短指令；既无文案又无主题时，只问选题。
- **标明每张输入图的用途**：
  - **头像 / 原照**：身份源（锁定脸型、发际线、眉眼、眼距、鼻唇、下颌、肤色和可辨特征）；
  - **上一版成图**：仅作局部修改底图；
  - **动作参考**：只借姿势、重心和镜头；
  - **风格参考**：只借用户指定的字体、光影、配色或材质。若动作或风格参考图含另一张脸且可能干扰身份，优先保留身份图，裁掉无关人脸或改用文字描述。

按素材与需求自动走双轨：

| 轨道 | 适用场景 | 做法与成本 |
|---|---|---|
| **轨 1：抽帧再处理 + 代码排字（默认主力）** | 已有 `05-edit/film.mp4`、`03-voice/host.mp4` 或高清素材底图，常规成片出封面 | **0 元**。智能筛清晰帧 → 调色/焦点避让/可选本地抠像人压字 → `render.py` 精确叠中文大字。纯抽帧 + 代码排字（无 AI 生图底图）按 07 规则 `G7` 不额外触发 AI 画面声明。 |
| **轨 2：动作感人物构图（可选）** | 用户上传本人头像/原照要求换装与道具互动封面；或纯文案无视频画面可抽 | 锁定人物身份 + 设计动作句与道具接触点。有生图 API 时**先报价确认，再生成无字动作底图**并交回 `render.py` 叠中文大字；无生图 API 时输出规范生图提示词并说明原因，或询问改走轨 1 抽帧/素材底图。 |

> 轨 2 若用户明确要本人出镜但没有可用原照，先请用户上传一张面部清楚的照片；多张图有不同人脸且身份不明时，只确认用哪张；用户要求匿名人物或无人物封面时直接按主题构图。

---

## 2. 确定本次必出画幅

先查项目目标平台需要哪些封面比例：

```bash
python <本 skill>/scripts/meta.py aspects <项目>
```

- 项目配了 `platforms` 时，以 `meta.py aspects` 列出的比例为准（对应关系与安全区见 [references/platforms.md](references/platforms.md)）。
- 独立做封面未指定平台时，默认交 `3:4`；用户指定比例照做；只说「三个比例」时交 `9:16`、`3:4`、`4:3` 三张。
- **每个画幅（`3:4` / `9:16` / `4:3` / `16:9` / `1:1` / `4:5`）独立重构构图，绝不拿一张硬裁。** 分别识别封面画幅、视频画幅与画面中道具本身的比例。

---

## 3. 获取高质量底图

### 轨 1：从视频智能抽帧（主力，0 元）

```bash
python <本 skill>/scripts/frames.py <项目>/05-edit/film.mp4 --out <项目>/06-cover/work/frames --count 8 --sheet
# 成片花字/字幕过满遮脸时，改抽精修口播原片，或指定具体秒数补抽：
python <本 skill>/scripts/frames.py <项目>/03-voice/host.mp4 --out <项目>/06-cover/work/frames --at 1.2,4.5,12.8 --sheet
```

- 自动过滤黑屏、过暗和运动模糊帧，产出带秒数标签的 `frames_sheet.jpg`。
- 看联系表挑 2–3 张高清候选帧：眼神清楚不眨眼、动作或表情有张力、主体偏一侧留出写字空间、不与原片大字幕打架；记录人物眼睛/手/接触点的归一化坐标 `focus: [x, y]`（0–1），供排字避让。

### 轨 2：动作感人物底图（按需，先报价再花钱）

1. **锁定人物，写动作句**：保留身份原照的脸型、发际线、眉眼、眼距、鼻唇、下颌、肤色和可辨特征（照片保自然肤质，插画沿用可见人设）；原照可只提供头部，服装、姿势、镜头和光影按选题重搭。写清一个主道具与具体动作接触点（按、推、抓、拉、接、掀）以及道具反应、受力与遮挡；默认轻到中度惊讶表情（眉毛抬起、视线停住、嘴微张），按题材调整，用户指定表情时照做。题材构图示例见 [references/direction.md](references/direction.md)。
2. **两步调用 `gen_bg.py`**（支持 OpenAI 兼容 `/images/generations` & `/images/edits`，适配火山方舟 Seedream / 阿里云百炼 Qwen-Image，密钥从环境变量读，详见 `gen_bg.py --help`）：

```bash
# 第 1 步（只报模型/尺寸/张数与预估价，返回码 2，不调接口、不扣费）：
python <本 skill>/scripts/gen_bg.py ...

# 第 2 步（用户明确确认费用后，加 --yes 执行，自动登记 04-assets/sources.json 且 src_url="generated"）：
python <本 skill>/scripts/gen_bg.py ... --yes
```

- **默认生无字底图**：在 prompt 里明确要求干净无文字、留出文字负空间，精准中文大字交回 `render.py` 渲染，彻底杜绝 AI 错字与笔画粘连。
- **合规提醒**：时事、政策、财经题材若使用 AI 生成底图，不能冒充真实新闻现场照片或真实行情图表（见 07 规则 `G5`），必要时标注「AI 生成示意」或退回轨 1 真实素材/抽帧。

---

## 4. 提炼封面大字与代码出 3 方案

### 让字少而有层级

- 先抓文案里最具体的**结果、冲突或反差**；中文钩子从 **2–6 个字**试起，读不懂时补 4–10 字副标或上下文。
- 只放大最关键的一两个词，其余缩小、移位或省略；避免同字号、同字重、满屏平均排布或英文全大写。
- 靠人物动作和道具已一眼可懂时，直接设 `noText: true` 做**无字封面**；用户要求无字或给逐字文案时严格照做。
- **封面大字与发布标题互补不重复**：封面给冲击词或悬念，发布标题补齐背景、人群和具体结论。

### 选母版并生成 3 方案联系表

`render.py` 内置 4 套代码母版（详细参数与 6 画幅重构规则见 [references/templates.md](references/templates.md)）：

| 母版 | 视觉特征 | 适合题材 |
|---|---|---|
| `action` | 动感压底大字、高对比冲击力、倾斜/错位层级 | 强动作、真人口播、工具实测、科技拆解（默认） |
| `editorial` | 杂志/粗宋卡片、克制留白、清晰主副标 | 法律简报、职场干货、深度观点、时尚改造 |
| `wallstreet` | 财经证据双栏、数据锚点与截图批注感 | 财经解读、财报数据、宏观与科技对比 |
| `clean` | 极简画框、呼吸感大字或 `noText: true` 无字 | 纪实摄影、探店 Vlog、强氛围人物特写 |

- 善用 `focus: [x, y]` 避开眼睛/手/接触点、`accent: "auto"` 自动吸取底图主题色、可选本地抠像前景 `cutout` 做「人压字」景深。脚本在 DOM 层自动校验文字不越界、不压焦点、不掉出安全区。
- 准备 3 套不同视觉方向的 `spec.json`（放 `06-cover/work/`），先出一张带**手机缩略图区 + 放大预览区**的联系表供用户 3 选 1：

```bash
python <本 skill>/scripts/render.py sheet \
  --specs <项目>/06-cover/work/a.json <项目>/06-cover/work/b.json <项目>/06-cover/work/c.json \
  --out <项目>/06-cover/work/sheet.jpg
```

- 单张或多比例独立重构渲染（落盘到 `06-cover/cover_<n>_<宽>x<高>.png`）：

```bash
# 单张指定输出路径：
python <本 skill>/scripts/render.py render --spec <项目>/06-cover/work/a.json --out <项目>/06-cover/cover_1_3x4.png
# 一次按多个比例独立重构并输出到目录：
python <本 skill>/scripts/render.py render --spec <项目>/06-cover/work/a.json --out <项目>/06-cover --aspects 3:4,4:3,16:9
```

- **出图双步复核**（完整清单见 [references/templates.md](references/templates.md)）：先看**手机缩略图区**确认一眼读懂动作与关键词，再看**放大预览区**核对脸/手/道具接触、安全区、换行与对比度；轨 2 必对照身份原图查脸有无漂移，无字封面检查有无误生杂字。

---

## 5. 写全平台标题、简介、标签与 X 正文

严格遵守各平台硬限制与 07 合规底线（完整规格、标点白名单与避坑表见 [references/platforms.md](references/platforms.md)）：

- **事实底线**：只写稿子/视频能兑现的内容；不加原稿没有的数字、日期、人名或「亲测/实测有效/最全」；禁用「暴雷/崩盘/必涨/稳赚/最后机会」和无出处「重磅/独家」；不蹭无关热点；简介里不放微信/手机号/站外引流词。
- **通用包**：
  - `titles`：3–5 个不同切入点的口语化候选标题（第一条放推荐），与封面大字互补；
  - `desc`：1–3 句精华概括（保留用户指定原文；`04-assets/sources.json` 的 `x_credit` 署名会由 08 自动附到末尾，手动平台在 `copy.md` 提醒）；
  - `tags`：3–5 个（具体选题词 + 垂类/受众/场景词；轻量模式用户只要两枚标签时输出一行可复制 `#标签1 #标签2`）。
- **分平台覆盖（`per_platform`）**：
  - **抖音（`douyin`）**：标题 ≤ 30 字；
  - **小红书（`xiaohongshu`）**：标题 ≤ 20 字，和封面大字互补；
  - **B站（`bilibili`）**：标题 ≤ 80 字，填好 `zone`（固定分区名），标签最多 10 个，转载填 `source`；
  - **视频号（`channels`）**：必写 `short_title`，**6–16 加权字数**（中文/全角=1，英文/数字/空格=0.5），**标点仅允许白名单 `《》“”：+？%℃` 及空格**（严禁逗号、感叹号、括号、顿号等），需要停顿用空格；
  - **X（`x`）**：**文字当先**，写进 `per_platform.x.text`，遮住视频独立成立、结论放第一行、不用 Markdown/装饰符；普通账号 `x_len <= 280`（中日韩/全角/表情=2，ASCII=1，网址=23），长帖配 `"long": true`。

先写草案 `06-cover/work/draft.json`，再用 `meta.py` 规范化写出 `06-cover/meta.json` 和可读 `06-cover/copy.md` 并自动校验：

```bash
python <本 skill>/scripts/meta.py init <项目> --input <项目>/06-cover/work/draft.json
python <本 skill>/scripts/meta.py check <项目>
```

---

## 6. 停下让用户挑、落盘与返修

1. **停顿选稿**：把 `06-cover/work/sheet.jpg` 和 `06-cover/copy.md` 一次交给用户（在 Studio C 中由总包呈现），附推荐项，请用户挑封面方案、标题及微调意见。
2. **用户确认后补全多比例并写入 `chosen`**：
   - 若选定方案只渲了单画幅，先用 `render.py render --aspects ...` 出齐本次全部目标画幅；
   - 再同步落盘 `chosen` 并刷新 `copy.md`：

```bash
python <本 skill>/scripts/meta.py choose <项目> \
  --cover 06-cover/cover_1_3x4.png \
  --covers 3:4=06-cover/cover_1_3x4.png,4:3=06-cover/cover_1_4x3.png,16:9=06-cover/cover_1_16x9.png \
  --title 0
```

3. **双检过关**：

```bash
python <本 skill>/scripts/meta.py check <项目>
python S/engine/studioc.py check <项目> 06
```

两项均通过后再交总包 `log` + `set done`，进入 `07-compliance`（`stage: final`）。

4. **局部修改与退回**：
   - **只改封面**：沿用已确认的标题、简介和标签；改字/色/位置直接改 `spec.json` 重跑 `render.py`（0 元）；轨 2 改姿势重搭手、道具和前后景，脸漂移回到指定身份原照重编。
   - **只改文案**（含 07 合规退回或 08 字数/符号超限退回）：不动已定封面图，只修 `meta.json` 并重跑 `meta.py check` 与 `studioc.py check 06`。
   - **轻量请求**：用户只要成图时省略繁复发布文案（Studio C 项目内仍写最小合规 `meta.json`）；只要标题标签时直接交付并通过 `meta.py check`；多个画幅共用同一套发布文案。

---

## 参考文档

- [题材与构图示例及常见反馈](references/direction.md)
- [多平台封面规格、安全区与文案硬规则](references/platforms.md)
- [代码渲染母版、6 画幅重构与双步复核清单](references/templates.md)
