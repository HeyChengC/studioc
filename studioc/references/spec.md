# Studio C 文件格式（spec studio/1，2026-11-27）

> 本文件是 Studio C（studioc）skill 的 `references/spec.md`，跟着 skill 走。
> 这份规定每条片的项目文件夹里，每样东西叫什么、放在哪、长什么样。
> 格式照着现有 skill 已经在用的定（script.json、words.json、timeline.json、shots.md），老 skill 接进来转换最少。

## 总规矩

- 每个 json 都带 `"spec": "studio/1"`。同一个大版本里只加字段、不删不改；升到 `studio/2` 时，Studio C 自带升级脚本，老项目一键升级。
- 认不得的字段原样保留，不删。skill 自己要记的东西可以加字段，名字前面加 `x_`。
- 时间一律用秒（小数），从成片第 0 秒算起。
- 路径一律相对项目根目录，用 `/`。
- 给人看、要人改的用 md；给机器读的用 json。
- 每个模块只写自己编号的文件夹；风格 skill 自己的中间文件放 `05-edit/work/`，格式自定，Studio C 不管。
- `project.json`、`questions.json`、`log.jsonl` 只通过 studioc.py 改。项目根目录的 `.lock` 是它改文件时的锁，几秒就删；卡住超过两分钟的会自动清掉。

## 项目根目录

```
<日期_题目>/
├── project.json
├── questions.json
├── log.jsonl
├── 00-input/   ref/  script/  audio/  host/  other/
├── 01-topic/   topic.md
├── 02-script/  script.json  [facts.md]
├── 03-voice/   voice.wav  words.json  [host.mp4]
├── 04-assets/  <素材文件>  sources.json
├── 05-edit/    shots.md  film.mp4  [film_9x16.mp4 …]  review.json  work/
├── 06-cover/   cover_*.png  meta.json
├── 07-compliance/ issues.json  report.md  work/
└── 08-publish/ <平台>.json
```

## project.json（Studio C 写）

```json
{
  "spec": "studio/1",
  "studio": "0.3.0",
  "id": "2026-11-27_律师口播",
  "goal": ["film", "cover", "publish"],
  "format": {"aspect": "9:16", "duration": 60},
  "platforms": ["douyin", "bilibili"],
  "input": [
    {"file": "00-input/host/raw.mp4", "kind": "host", "note": "张律师第一条口播", "at": "2026-11-27T10:02"}
  ],
  "recipe": {
    "02-script": "script",
    "03-voice": "voicehost",
    "04-assets": {"main": "media", "addons": ["mediaclip", "medianews", "mediabgm"]},
    "05-edit": {"main": "wallstreet", "addons": ["sound"]},
    "06-cover": "cover-pack",
    "07-compliance": "check",
    "08-publish": "publish"
  },
  "status": {"03-voice": "done", "04-assets": "doing"}
}
```
- `studio`：建这个项目时的 Studio C 版本。
- `format`：`aspect` 画幅、`duration` 目标时长（秒）。时长由稿子、口播、音频决定的不写 duration，用 `studioc.py estimate` 看估算。
- `platforms` 由 `studioc.py new/format --platforms` 写入。含发布的项目默认 `douyin,channels,bilibili,wechat_mp,x`，确认后用当次选择。小红书 `xiaohongshu` 只准备文案。
- `goal`：完整视频默认包含以下三项。接手旧视频用 `format --full` 补齐目标并恢复被跳过的 06、07、08。`film` 成片、`cover` 封面标题标签、`publish` 待发布。
- `input.kind`：`ref` 参考视频、`script` 稿子、`audio` 音频、`host` 真人口播、`other` 其他。
- `input[].x_partial`：用 `add --partial` 收录的配音或真人口播片段记为 `true`，只供试听或参考。多份可拼成完整口播的文件按普通原件收录。片段的逐字稿也可在 `words.json` 标明 `x_partial: true`。
- `recipe` 里没写的模块表示还没选；不走的模块看 `status` 是不是 skip。整段可以存成配方（`recipes/`）。
- `live`：每个模块现在在做什么（note、progress、started、ended），由 studioc.py 维护，进度页用。
- `status`：`todo` / `doing` / `done` / `skip` / `back`（被退回）。

## 00-input/（Studio C 收，原件不改）

按 `kind` 放进 `ref/ script/ audio/ host/ other/`，文件名保留用户的原名，重名加 `_2`。

## 01-topic/topic.md

```markdown
# <题目>
- 一句话：<这条片让观众记住什么>
- 给谁看：<目标观众>
- 为什么现在：<热点、时间点；没有写"无">
- 参考：<00-input/ref/ 里哪条、或链接>
```

## 02-script/script.json

```json
{
  "spec": "studio/1",
  "title": "打仗了，黄金为什么反而跌",
  "lines": [
    {"id": "l01", "text": "光10月就跌了快7%。", "say": "光十月就跌了快百分之七。"}
  ]
}
```
- `text` 是字幕写法；`say` 是念法，给配音用，和 text 一样就不写。
- 一行一句，`id` 从 `l01` 起，后面所有模块用它对位。
- 和现有 `script.json`（`lines[].id/text`）同构。

## 02-script/facts.md（可选：事实和出处）

```markdown
| 说法 | 出处链接 | 日期 | 状态 |
|---|---|---|---|
| 10 月金价跌了约 7% | https://… | 2026-10-31 | 已核 |

预计时长：约 32 秒（每秒 4.5 字）
```
- 稿子里每个数字、引用、事件都列一行；查不到原始出处的写"待核"。
- 给用户确认稿子时，待核的一起说；07 稿子阶段拿它查不实信息。

## 03-voice/words.json（定死的交接）

```json
{
  "spec": "studio/1",
  "audio": "03-voice/voice.wav",
  "video": "03-voice/host.mp4",
  "duration": 28.84,
  "lines": [
    {"id": "l01", "text": "怎么样？最近黄金可得劲了。", "start": 0.0, "end": 2.74,
     "chars": [["怎", 0.0, 0.18], ["么", 0.18, 0.36], ["样", 0.36, 0.56]]}
  ]
}
```
- AI 配音、真人口播精修、基础修饰，交出来的都是这一份。
- 真人口播时 `video` 指向精修后的口播视频；纯配音时不写。
- `chars` 是 `[字, 起, 止]`，标点也算一个字。
- 和现有 `timeline.json` 的 `beats[].chars`（`[字, 起]`）、`words.json`（`{w, s, e}`）都能互转。
- `voice.wav`：48k，只有人声，不带配乐。

## 04-assets/sources.json（定死的交接）

```json
{
  "spec": "studio/1",
  "items": [
    {"id": "buffett", "file": "04-assets/photos/buffett.png", "kind": "image",
     "for": ["l03"], "src_url": "https://commons.wikimedia.org/…", "license": "Public domain",
     "author": "USA International Trade Administration", "note": "已抠图"}
  ]
}
```
- `kind`：`image` / `video` / `audio`（音频素材，包括 BGM、音效）。
- `for`：给稿子哪几行用，不确定就空着。
- `src_url` 必须有：自己做的写 `"self"`，AI 生成的写 `"generated"`。`license` 不知道就写 `"unknown"`，自己的写 `"own"`。授权由使用者负责，Studio C 只提醒。
- 要署名的素材（比如 CC BY 的配乐）写 `x_credit`，放署名原文，08 会加到简介末尾。登记了但最后没用上的候选写 `"x_unused": true`，文件留着。

## 05-edit/

- **shots.md**：分镜表格式见 `references/shots-template.md`，由 `studioc.py check <项目> 05` 校验。
- **film.mp4**：主成片。其他画幅或时长加后缀：`film_9x16.mp4`、`film_30s.mp4`。
- **review.json**：

```json
{
  "spec": "studio/1",
  "film": "05-edit/film.mp4",
  "pass": false,
  "base": {"lufs": -14.2, "safe_area": true, "black_frames": 0},
  "issues": [
    {"at": 12.3, "what": "数字出现比口播晚半秒", "fix": "第 4 镜数字提前到 11.8 秒", "back_to": "05-edit"}
  ]
}
```
- `base` 是统一的技术底线；`issues` 按风格自己的审美标准写。
- `back_to` 写退回哪个模块。

## 06-cover/

- 封面：`cover_1.png`、`cover_2.png`……，横竖版加后缀 `cover_1_9x16.png`、`cover_1_3x4.png`、`cover_1_16x9.png`。
- **meta.json**：

```json
{
  "spec": "studio/1",
  "covers": ["06-cover/cover_1_16x9.png", "06-cover/cover_1_9x16.png"],
  "titles": ["打仗了，黄金为什么反而跌？", "乱世买黄金？这次不灵了"],
  "desc": "通用简介（可选，07 会扫描，08 各平台没有单独 desc 时使用）",
  "tags": ["黄金", "利率", "财经"],
  "chosen": {"cover": "06-cover/cover_1_16x9.png", "covers": {"16:9": "06-cover/cover_1_16x9.png", "9:16": "06-cover/cover_1_9x16.png"}, "title": 0},
  "per_platform": {
    "xiaohongshu": {"title": "…", "tags": ["…"]},
    "bilibili": {"title": "…", "desc": "B 站独立简介", "tags": ["…"]},
    "x": {"text": "文字当先的帖子正文"}
  }
}
```

工作台按 `per_platform` 生成平台页签。06 展示标题、视频号 `short_title`、简介或正文 `desc`、X 的 `text` 等可填写字段。08 复用同一份文案，逐平台展示完整定稿和 `tags`，按需保留 B 站分区和来源、视频号标注、公众号作者和摘要。X 展示完整帖文。字段可独立复制，复制文案时排除分区、标注、校验提示。两页共用 `chosen.covers` 的比例预览，点击缩略图切换大图，下载按钮保存当前比例，切换比例独立于方案选择。明确留空用空字符串。左侧 06、08 始终可查，跳过的步骤不计入进度。

## 07-compliance/issues.json

```json
{
  "spec": "studio/1",
  "stage": "final",
  "items": [
    {"where": "subtitle", "ref": "l04", "text": "包赚", "level": "block",
     "why": "承诺收益", "fix": "改成"历史上涨过"", "back_to": "03-voice"}
  ]
}
```
- `stage`：`script`（稿子写完先查）/ `final`（发布前整体查）。
- `where`：`script` / `subtitle` / `frame`（画面里的字）/ `cover` / `title` / `tag` / `audio` / `desc`（发布文案）/ `asset`（素材授权）。
- `ref`：行号、秒数或文件名。
- `level`：`block` 发不出去 / `warn` 可能限流 / `info` 提醒。
- `block` 和 `warn` 必须写 `fix` 和 `back_to`。
- 常用的扩展字段：`x_at`（成片第几秒）、`x_basis`（依据和来源）、`x_kind`（明确风险 / 需复核 / 提醒 / 未检查）。
- 覆盖之前，上一份存成 `07-compliance/work/issues_<stage>_<n>.json`。
- `report.md`：给人看的报告，先写结论和最先要改的，再逐条写，最后写查了哪些、没查哪些、规则核实到哪天。

## 08-publish/<平台>.json

```json
{
  "spec": "studio/1",
  "platform": "douyin",
  "video": "05-edit/film_9x16.mp4",
  "cover": "06-cover/cover_1_9x16.png",
  "title": "…",
  "desc": "…",
  "tags": ["…"],
  "status": "filled",
  "url": null
}
```
- `status` 支持 `ready` 手动交接、`filled` 已预填、`published` 已发布、`need_login` 待登录、`need_verify` 待验证、`error` 未完成。`x_covers` 保存该平台采用的比例与文件路径，`x_note` 补充当前情况。
- 常用扩展字段：`x_page`（发布页网址）、`x_todo`（要用户自己补的项）、`x_ai`（要不要勾 AI 声明）、`x_shot`（填好后的截图）、`x_handoff`（手动交接的文案文件）。
- 07 可以在 issues.json 顶层写 `x_ai_declare`（true / false），08 直接照它勾 AI 声明。

## questions.json（skill 交回给 Studio C 的问题）

```json
[
  {"id": "q1", "from": "05-edit/wallstreet", "ask": "第 3 镜用哪张照片？", "options": ["04-assets/a.png", "04-assets/b.png"],
   "default": 0, "answer": null}
]
```
skill 用 `studioc.py ask` 加问题，Studio C 用 `studioc.py answer` 写回答案，不直接改这个文件（同时跑的模块会互相覆盖）。Studio C 汇总后一次问用户，再让 skill 接着做。

## log.jsonl（每一步追加一行）

```json
{"t": "2026-11-27T10:15", "module": "03-voice", "skill": "真人口播精修", "version": "1.2.0", "in": ["00-input/host/raw.mp4", "02-script/script.json"], "out": ["03-voice/words.json"], "ok": true, "note": ""}
```
这份日志加上 review.json，就是每个风格"出过哪些片、被打回过什么"的验证记录，自动攒下来。

## 老 skill 怎么接：Studio C 自动写转换

- 接入一个 skill 时，Studio C 读它的说明和脚本，弄清它要什么输入、出什么，**自己写一份转换说明**，存进 `skills/studioc/adapters/<skill名>.md`（需要的话带一个小脚本）。用户和作者都不用管。
- 之后每次调用：Studio C 先按转换把标准文件变成它要的样子，跑完再把它的产出转回标准文件，最后用检查脚本验格式。
- 这个 skill 升级后检查不过，Studio C 重写转换。
- 例：wallstreet-explainer
  - `02-script/script.json` → 它的 `film/script.json`（字段一样，直接拷）
  - `03-voice/words.json` → 它的 `film/timeline.json`（`lines` 改名 `beats`，`chars` 去掉止时间）
  - `04-assets/sources.json` → 它的 `assets/manifest.json`
  - 它的工程放在 `05-edit/work/`，成片拷成 `05-edit/film.mp4`

## 进度页（实时可视化制片预览看板）

- Studio C 在项目根目录生成 `progress.html`（来源 `assets/progress.html`），开工时即提供给用户；之后每走完一步、每有一个要问的问题，就更新一次数据。
- `assets/progress.html`（`v0.9.0` 起）为完整的零依赖单文件离线实时可视化看板：
  - 离线 `file://` 双击即开、定时无闪烁自动刷新；旧项目执行 `studioc.py progress` 可自动平滑升级旧占位页；
  - 支持画廊暖白 / 影院暗房双主题，以及「小白大白话视图 / 专业明细视图」切换；
  - 内置 8 步交互式流程轨、内嵌成片视频与配音播放器、封面候选对比与灯箱放大（含 160px 缩略图检查）、分平台标题/简介/标签一键复制，以及红黄绿发前合规体检卡片。
- 页面和数据分开：Studio C 每次只重写 `progress.js`，页面不动。
  - `progress.js` 内容是 `window.STUDIO_PROGRESS = {...};`。用 js 不用 json，因为双击打开的本地页面（`file://`）读不了 json，但能加载同目录的 js。
  - 页面每隔几秒重新加载一次 `progress.js`（地址后面加时间戳防缓存），实现实时刷新。
- 数据从 `project.json`、`log.jsonl`、`questions.json` 和各模块的产出里汇总；`v0.9.0` 按「只加不删」总规矩增量注入 `platforms`、`summary`、`artifacts`，**100% 向前兼容原有全部字段**（`spec`、`id`、`title`、`updated`、`goal`、`format`、`input`、`modules`、`questions`、`log` 保持不变）：

```js
window.STUDIO_PROGRESS = {
  spec: "studio/1",
  id: "2026-11-27_律师口播",
  title: "律师口播示例",
  updated: "2026-11-27T10:15:30",
  goal: ["film", "cover", "publish"],
  format: {aspect: "9:16", duration: 60},
  platforms: ["douyin", "channels"],       // v0.9.0 新增：目标发布平台列表
  summary: {                               // v0.9.0 新增：顶栏总览指标（完成进度、当前阶段、时长、待确认数等）
    /* done / total / percent / stage / duration_sec / pending_questions 等 */
  },
  modules: [
    {id: "03-voice", name: "配音", skill: "voicehost", addons: [], status: "done", started: "…", ended: "…",
     outputs: ["03-voice/words.json"], preview: null},
    {id: "05-edit", name: "剪辑出片", skill: "wallstreet", addons: ["sound"], status: "doing", progress: 0.4,
     note: "渲染到第 6 镜", preview: "05-edit/work/frame_latest.jpg"}
  ],
  artifacts: {                             // v0.9.0 新增：8 个模块的结构化预览产出（缺省为空或 null）
    topic:      { /* 01 选题：标题、核心角度与摘要 */ },
    script:     { /* 02 口播稿：分句/字数、预估时长与事实核查摘要 */ },
    voice:      { /* 03 配音：音频路径、时长、是否临时音色及逐字轴摘要 */ },
    assets:     { /* 04 素材：图片/视频/新闻截图/配乐分类清单与授权统计 */ },
    edit:       { /* 05 成片：成片视频路径、最新渲染帧、分镜与 review.json 审片指标 */ },
    cover:      { /* 06 封面文案：候选封面图、160px 联系表与分平台标题/简介/标签 */ },
    compliance: { /* 07 合规体检：红黄绿等级结论、问题分组与报告摘要 */ },
    publish:    { /* 08 待发布：各平台填表/交接状态与核对截图 */ }
  },
  questions: [{id: "q1", ask: "第 3 镜用哪张照片？", options: ["…"]}],
  log: [{t: "…", module: "03-voice", text: "逐字对齐完成，28.8 秒"}]
};
```
- `status` 和 `project.json` 一样：`todo` / `doing` / `done` / `skip` / `back`；`progress` 是 0–1，只有能算出来的模块才写。
- `preview` 放这一步可以给人看的东西：封面图、成片帧、成片路径。
- `platforms`、`summary`、`artifacts` 均为 `v0.9.0` 增量扩展字段：所有原有字段保持 100% 兼容，旧数据可在新版看板中自动降级展示；后续如需扩展字段，继续遵守「只加不删」的总规矩。

## registry.json（studioc 根目录：接入了哪些 skill）

```json
{
  "spec": "studio/1",
  "skills": [
    {"name": "wallstreet", "module": "05-edit", "role": "main", "kind": "style",
     "path": "modules/05-edit/wallstreet", "adapter": "adapters/wallstreet.md",
     "needs": ["node>=18", "ffmpeg", "npm:modules/05-edit/wallstreet", "chromium:modules/05-edit/wallstreet"],
     "version": "2.7", "checked": "2026-11-27", "note": ""},
    {"name": "sound", "module": "05-edit", "role": "addon", "kind": null,
     "path": "../sound", "adapter": null, "needs": [], "version": null, "checked": "2026-11-27",
     "note": "在 agent skills 目录，原地登记"}
  ]
}
```
- `role`：`main` 主 / `addon` 外接。`kind`：05 的主 skill 写 `style`，其余不写。
- `path`：相对 studioc 根目录。放在 modules/ 里的写 `modules/…`；在 agent skills 目录原地登记的写 `../<名>`。
- `checked`：最近一次核对转换的日期。
- `needs`：它要的环境，写法见 intake.md 第 6 步；`studioc.py doctor` 按它检查和安装。

## config.json（studioc 根目录）

```json
{"spec": "studio/1", "projects_root": "D:/videos/projects",
 "choices": {"02-script": "口播稿整理", "03-voice": "真人口播精修", "05-edit": {"main": "wallstreet", "addons": ["sound"]}},
 "choices_at": "2026-11-27T10:00:00"}
```
`projects_root` 为空时，用当前工作目录下的 `studioc-projects/`。`choices`：用户确认过的每个模块用哪个 skill，`studioc.py prefer` 写；有的模块不再问。05 只记外接，风格每条片都问（记的 main 只当默认）。可选 `font_dirs`：除系统字体目录外，doctor 还去哪找字体。

## 风格档案（`<projects_root>/_profiles/<账号>/`）

- 写稿 skill 用。一个账号一个文件夹，`spoken.md` 是口播风格；账号默认叫 `default`。
- 和项目文件夹放在一起，不在 studioc 文件夹里：更新 Studio C 不会动它，拷 Studio C 给别人也不会带走。
- 文件开头写 `status: draft`（还没让用户确认）或 `confirmed`（用户确认过）。

## env.json（studioc 根目录，doctor 写）

```json
{"spec": "studio/1", "studio": "0.3.0", "checked": "2026-11-27T10:00:00", "ok": false, "missing": ["chromium:modules/05-edit/wallstreet"]}
```

## recipes/<配方名>.json

```json
{"spec": "studio/1", "name": "律师口播", "goal": ["film", "cover", "publish"], "format": {"aspect": "9:16"},
 "recipe": {"02-script": "口播转稿", "05-edit": {"main": "wallstreet", "addons": ["sound"]}},
 "skip": ["01-topic"], "from": "2026-11-27_律师口播", "saved": "2026-11-27T11:00:00"}
```
`recipe` 和 project.json 里的一样；`skip` 只是记录当时跳过了哪些，下次按新的 00-input 重新判断。
