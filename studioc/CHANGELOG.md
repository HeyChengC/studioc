# CHANGELOG

## 0.9.10（2026-12-20）
- 可切换四种封面比例，单独下载当前图片。待发布页按平台展示定稿和标签，支持复制与刷新状态。
- 专用浏览器支持提前登录、X 视频预填和公众号手动交接。抖音和 B 站分别填写两个封面位。
- 素材画布与封面选项按原比例显示，视频优先使用本地缓存的预览帧。预览、收藏和封面选择沿用原来的操作。
- B 站文案支持独立查看和复制简介，其他带独立简介的稿件可按平台启用。

## 0.9.9（2026-12-20）
- 看板按平台展示和复制标题与标签，X 保留发帖正文。

## 0.9.8（2026-12-20）
- 在成片、封面、待发布和交付页展示发布文案。可切换平台，查看候选标题，分项复制标题、简介、标签或整套文案。X 按帖子正文展示。

## 0.9.7（2026-12-20）
- 新建和接手视频默认包含封面、发布文案、体检与发布准备。平台待定时保留待办。用户明确要求单项交付时按指定范围执行。
- `format --full` 可恢复旧项目跳过的 06、07、08。已有制作进度和平台选择会保留。

## 0.9.6（2026-12-20）
- 区分配音片段、全稿估时与播放器时间。配音完成后显示音频时长。收录片段时可用 `add --partial`。已有项目中明确标注“仅前三段”等范围的录音也按片段处理。
- 汇总所有并行步骤上报的进度，去掉固定百分比和镜头数。重做时重新计时，重复确认完成时保留原结束时间。
- 进度页断开时保留已加载的项目并自动重试。审片待处理、待确认问题和试听配音会在交片前提示。

## 0.9.5（2026-12-12）
- 公开前整理：`sound` 改成 Studio C 自己重写的版本（命令不变，默认只搜 CC0，下载时记 `credits.json`），思路参考 vibe-motion/sound
- 会员风格不在公开版里；`.gitignore` 默认挡住 `05-edit` 下没放行的风格

## 3.0.1（2026-12-10）
- **进度页修正「跳过步骤」时的完成数**（`assets/progress.html`）：全部做完时的标题、说明、详情和成片卡片原先写死「8 / 8 步」「全部 8 步已完成」，跳过某一步（如不做选题）时会和左侧「7 / 7」对不上；现在都按实际步骤数显示
- **修复 agent 里进度页「拉不起来」**（`engine/studioc.py open`）：原来不管浏览器有没有弹出来都返回成功，只打印一条编码过的 `file://` 链接，agent 以为已经打开、对话里给的链接又常常点不开。现在会依次尝试系统默认浏览器、`os.startfile` / `start`、`open`、`xdg-open` / `wslview` / `gio open`，并如实输出「已打开：是 / 否」（退出码 `0` / `3`）和本地文件路径；新增 `--serve`（在 127.0.0.1 起只服务本项目的后台小服务器、给 http 链接，重复执行复用同一端口）和 `--no-browser`（只给链接不弹窗）；`SKILL.md`、`references/talk.md` 同步改成按输出结果处理
- **01 选题补上默认主 skill `topic`**（`modules/01-topic/topic`，v1.0.0）：按 HKRR 找宏大、深邃、换角度的选题，关键数字先核实，推荐 1–2 个；`scripts/topic.py` 写 spec 格式的 `01-topic/topic.md`，`--log 账号` 把选定题目记进仓库外的 `<projects_root>/_profiles/<账号>/used-topics.md`
- **临时配音 voicetemp 升级到 2.0.0**：默认也改成整篇一次合成，直接复用 voiceapi 的对齐、停顿和响度代码（三份重复代码合成一份），支持 `x_pause` / `--pause` / `--tighten`；临时音的节奏跟正式配音接近，换正式配音时画面挪得少。老的一句一句做法保留为 `--mode lines`
- **voiceapi 对齐再修两处**：句尾念法比写法长的词（「7%」念「百分之七」）不再被识别截短，延到后面静音开始；模拟接口的测试音频目录进缓存键，换测试音频会重新识别
- **正式配音 voiceapi 升级到 2.0.0**（`modules/03-voice/voiceapi`），换成 paper 系列验证过的做法：默认整篇一次合成（不按句拆开再拼、不加固定静音，长稿按句子边界分段、段间 0.12 秒），接口没给逐字时间时整条用 faster-whisper 识别并逐字对齐，落在静音里的句首字挪到声音回来的时刻；缓存按段算，改几句只重做那几句所在的段；新增 `x_pause` / `--pause` 指定句后停顿、`--tighten` 只剪静音收紧气口（逐字时间同步改，不用重新识别）；念法和写法字数差太多时提醒；打印实测语速（字/秒）和每句停顿。发布版配置：密钥改为「命令行 > 环境变量 > 仓库外本机 `voice_api.json` > 被忽略的 `scripts/local.json`」四层读取，仓库只放全空的 `local.example.json`；新增 `--init`（生成空白本机配置）和 `--check`（只查配置和依赖、不调接口，密钥打码显示）；音色必须先登记进 `own_voices`（本人或已授权）才合成。原来一句一句合成的做法保留为 `--mode lines`
- **最小字号提到 12px**：左侧步骤耗时、「制作管线」小标题、「就绪 / 已完成」小标签等原来 10–11.5px 的文字统一提到 12px，桌面、笔记本、手机三种尺寸回归截图版面无变形

## 0.9.4（2026-12-03）
- **进度页改成「复古苹果风剪辑软件」**（`assets/progress.html`）：老 Mac 菜单栏（彩虹条、状态灯、闪冒号时钟）+ 灰格子桌面 + 一个经典条纹标题栏窗口；打开时先播放老 Mac 的虚线框放大开窗动画。窗口左边是预览屏（做好直接播放，没做好显示带翻转沙漏的小对话框），右边只有一句标题、一句说明和要你做的事；底部是剪辑时间线：7 步是 7 段彩虹色片段，正在做的那段带行军蚁虚线框和斜纹进度，红色播放头停在当前进度，液晶小屏显示百分比。整页一屏，电脑、平板、手机都适配
- 质感细节：窗口换成老 Mac「白金」立体边框（高光、阴影、银灰细条纹标题栏、压印标题字、右下角拖拽角）；预览屏装进浅米色小显示器外壳（下巴带彩虹小标和指示灯）；右侧空白处放一叠拍立得风格的封面照片（胶带固定，鼠标移上去散开，点一下挑封面；封面没做好时是空白相纸）；时间线放进凹陷托盘
## 0.9.3（2026-12-03）
- **进度页改成「一屏电视」**（`assets/progress.html`）：整页只有一屏、不用滚动。中间是一块屏幕，视频做好就直接在里面播放，没做好时显示当前正在做什么；下面只留三样：现在到哪了、整体进度、需要你做什么（挑封面可一键弹出四张封面对比）。暗房氛围光（取封面颜色晕染四周）、淡胶片颗粒、进度数字和进度条缓动动画；大屏、笔记本、平板横竖屏、手机都能一屏放下
## 0.9.2（2026-12-03）
- **进度页重做成「故事线」风格**（`assets/progress.html`）：单列浅色排版，顶部一张大状态卡（做到第几步、正在干什么、要不要你动手），成片做好后紧跟着就能直接播放；下面按时间倒序写成「制作手记」，每一步做好的东西（口播稿、配音、素材、封面文案、发布前检查）直接嵌在对应段落里，全程大白话、零技术词
- **说话规矩补充「发消息前 5 秒自检」**（`references/talk.md` + `SKILL.md`）：小白读得懂、零黑话（给用户看的内容不用代码格式、不露路径和版本号）、进度播报不超过 3 行、链接文字写人话、下一步说清楚
## 0.9.1（2026-12-03）
- **重塑 `assets/progress.html` 首屏信息架构（电影制片监视器布局）**：彻底告别传统 OA 审批表单堆叠，改为「左屏首屏即成片影院台 + 右屏极简竖向 8 步流程轨与拍板卡片」双栏制片工作台；严控 3 主色（默认影院暗房深炭黑 + 暖象牙白 + 陶红单强调色，一键切画廊浅色），边缘铺满封面海报、零冗余提示条、手机端顶栏零重叠

## 0.9.0（2026-12-03）
- **小白大白话交互规范（`references/talk.md` + `SKILL.md`）**：新增 `references/talk.md` 并升级总包 `SKILL.md`，全面落地「小白大白话、去黑话、多段极简同步进度、带傻瓜回复示例的停顿确认、建项目主动打开并引导实时进度页」总调度对话规范
- **实时可视化制片预览看板（`assets/progress.html`）**：重设计零依赖单文件看板，支持离线 `file://` 自动无闪烁刷新、画廊暖白/影院暗房双主题、8 步交互式流程轨、内嵌成片视频（自动带封面海报）与配音播放器、封面对比与 160px 缩略图灯箱、抖音/视频号/小红书等分平台文案一键复制、红黄绿发前体检卡片与小白/专业双视图切换
- **引擎数据与主动引导能力（`engine/studioc.py` `0.9.0`）**：`_refresh` 向 `progress.js` 增量注入 `platforms`、`summary` 及 `artifacts`（选题/口播稿/配音/素材/成片/封面文案/合规/发布全量结构化预览，100% 向前兼容旧字段）；`progress` 命令支持自动平滑升级旧占位进度页；新增 `studioc.py open <项目>` 一键在默认浏览器主动打开并输出标准 `file:///` 链接
- **文档同步**：更新 `references/spec.md`、`TODO.md` 与根目录 `README.md` 至 `0.9.0`

## 0.8.10（2026-12-03）
- `05-edit / adapters`：新增 5 套公开风格转换层（`adapters/` 下 `.md` 说明 + `.py` 机械转换脚本）：`wallstreet-explainer`、`vibe-knowledge-film`、`mixcut`、`bighead-collage`、`comic-scroll-explainer`，不改动原风格仓库即可按 `studio/1` 契约接入 Studio C
- 更新 `modules/05-edit/README.md`「可以接的公开风格」清单，补全全部 5 个公开风格仓库链接与简介

## 0.8.9（2026-12-03）
- `engine/studioc.py`：`new` 建目录自动将 `%` 转为全角 `％` 并清理 `#`/`?`/`&`，根治 ffmpeg `image2` 路径解析与 `file:///` 断链；`doctor` 改为校验 Python/Node Playwright 实际 `executablePath()`、`--fix` 在 `npmmirror` 返回 404 时自动回退官方 CDN，`_font_dirs()` 同步识别 `WALLSTREET_FONTS_DIR` 与 `<projects_root>/_fonts`
- `07-compliance / check`：`frames.py` 对输出目录中的 `%` 做 `%%` 转义，避免存量含 `%` 目录静默漏帧
- `04-assets / medianews`：`snap.py` 默认固定 `timezone_id="Asia/Shanghai"`、`locale="zh-CN"`（支持 `--tz` 覆盖），消除国内站点客户端相对时间偏移（如「13小时后」）
- `05-edit / wallstreet`：`render.mjs` 导出规范化为标准 `yuv420p` + `-movflags +faststart` 与高效体积码率（60s 竖片从 ~250MB 降至合理体积、全平台秒播）；`SKILL.md` 补充自制视觉道具登记 `sources.json` 与财经 OCR 避雷规范
- 文档同步：更新根目录 `README.md` 与 `studioc/TODO.md` 至 `0.8.9`（15 个内置/外接 skill 与最新状态）

## 0.8.8（2026-12-03）
- `06-cover / coverai` 去模板化精修（`SKILL.md` + `references/direction.md`）：
  - 新增「绝不固化模板」最高创意原则：锁定「去 AI 味、反伪人、主色 ≤ 3 种、本人强锚定、大字主体且错落留安全边」等底层法则，但所有背景路线、服饰穿搭、实体道具、人物情绪和字体工艺均随每条文案自由发挥，移除硬编码相机型号与固定画风倾向
  - 补齐双参考图局部外科精修（`--ref <上一版成图> <身份原照>` 专修手/道具穿帮且保脸不漂移）与 6 问硬门槛全量对齐（纳入杂物墙、主色超 3 种、畸形多手与顶边切字核查）

## 0.8.7（2026-12-03）
- `06-cover / coverai` 锁定「主色严控 ≤ 3 种（点缀不限）」与「严禁 AI 假道具杂物墙/怼脸聚光灯」硬规矩：吸睛背景优先采用大块面通透实景（高空落地窗蓝天城市/现代极简大空间）或整幅实体纯色无缝摄影背景纸，杜绝杂物融化破绽与变相青橙滤镜

## 0.8.6（2026-12-03）
- `06-cover / coverai` 升级场景背景规范：明确拒绝平淡素灰/大白墙与廉价赛博特效两极，改用色彩饱满、有辨识度的真实物理电影美术置景（如复古青蓝影棚墙+实体灯架/监视器/胶片罐/丰富场景陈设 + f/3.5 自然景深），大幅提升信息流吸睛度

## 0.8.5（2026-12-03）
- `06-cover / coverai` 深化「反伪人恐怖谷」与「错落立体质感大字」工艺规范：严禁圆瞪露眼白假惊讶、僵硬 O 型嘴、大光圈糊手与人工过锐胶片颗粒，改用 f/4–f/5.6 真实自然光抓拍与聚焦眼神；明确连核心 2–4 字内部也要打破一行齐平、用厚实哑光切纸/立体印刷层次做大主体，顶部留足 15% 防切字边距

## 0.8.4（2026-12-03）
- `06-cover / coverai` 精修实测落地规则：明确有字封面时核心 2–4 字必须作画面大主体（横跨 70–90% 宽、与人物头肩形成杂志前后景层次、具真实印刷/切纸肌理，严禁缩成角落小邮票）；明确锁定人物身份时优先抽中性无笑帧并显式覆盖原图微笑，避免把微笑带进惊讶封面

## 0.8.3（2026-12-03）
- `06-cover / coverai` 写入「去 AI 味实拍铁律」：严禁蓝橙霓虹、火星粒子、漂浮全息 UI、黑底烟雾、油光塑料脸与 3D 发光字；强制 28mm/35mm 自然光纪实相机抓拍质感 + 物理 100% 真实的实体道具大胆交互 + 干净平面杂志少字排版（禁贴最底边、禁整齐排排坐、顶边留足 10% 呼吸边，支持纯无字实拍）；新增账号级 `_profiles/<账号>/avatar.*` 持久化锚定本人形象，绝不擅自替身

## 0.8.2（2026-12-03）
- 06 封面·标题·标签新增独立并列主 skill **`coverai`**（`modules/06-cover/coverai`，v1.0.0），与 0 元代码抽帧版 `cover` 并列（同 `03-voice` 的 `voiceapi`/`voicehost` 分层）：
  - 完整保留并升级 `create-action-covers` 锁脸 + 动作句与道具互动 + 少字层级/无字封面 + 6 画幅独立重构 + 缩略图与放大返修方法论
  - `scripts/gen_cover.py`（及 `cover/scripts/gen_bg.py` 同步升级）：支持三层本机隔离配置（环境变量 → 仓库外 `%LOCALAPPDATA%\studioc\image_api.json` → `.gitignore` 拉黑的 `local.json`，兼容 `headers`/`no_proxy`/`quality`/`image[]` 与 `--fit` 精确比例裁切、`--model` 覆盖及 160px 缩略图联系表 `sheet`），仓库仅留全空 `local.example.json` 零密钥入库
  - 自带同源 `scripts/meta.py` 完成抖音 / 小红书 / B站 / 视频号短标题 / X 五平台标题、简介与标签打包强校验

## 0.8.1（2026-12-03）
- 06 封面·标题·标签接入原生主 skill **`cover`**（`modules/06-cover/cover`，v1.0.0）：
  - 融合 `create-action-covers` 动作感构图与少字层级方法论，补齐可执行双轨工具链：
    - 轨 1（默认 0 元）：`frames.py` 从成片/口播智能抽清晰帧 + ASCII 联系表；`render.py`（Playwright 4 套母版 `action`/`editorial`/`wallstreet`/`clean` × 6 种比例独立重构、焦点防切头与避让、Pillow 自动吸色、可选 `cutout` 人压字、DOM 像素自检 + 160px 手机缩略图联系表）
    - 轨 2（可选动作人物生图）：`gen_bg.py` 严格三层本机隔离配置（环境变量 → 仓库外 `%LOCALAPPDATA%\studioc\image_api.json` → `.gitignore` 拉黑的 `local.json`，仓库仅留全空 `local.example.json`），不加 `--yes` 只报价脱敏返码 `2`，生成后自动登记 `04-assets/sources.json`（`generated`）供 07 识别 AI 声明
  - `meta.py` 补齐五平台（抖音/小红书/B站/微信视频号/X，附 YouTube/公众号速查）封面比例推算、标题/视频号短标题（6–16 加权与符号白名单）/X 加权正文/标签强校验与 `06-cover/copy.md` 导出
- `engine/studioc.py`：`c_cover` 同步支持校验 `per_platform.channels.short_title`（中 1 英数 0.5 加权 6–16 字及符号白名单），与 06/08 校验口径 100% 统一；`.gitignore` 拉黑 `06-cover/**/local.json`、`studioc/env.json` 与 `studioc/recipes/*.json`

## 0.8.0（2026-12-02）
- 全套内置 skill 按方案 A 工位词头分层完成无横杠改名：
  - `02-script`：`spoken-script` → `script`
  - `03-voice`：`api-voice` → `voiceapi`、`host-polish` → `voicehost`、`temp-voice` → `voicetemp`
  - `04-assets`：`cn-sourcing` → `media`、`footage` → `mediaclip`、`news-snap` → `medianews`、`bgm` → `mediabgm`
  - `07-compliance`：`publish-check` → `check`
  - `08-publish`：`publish-fill` → `publish`
  - `05-edit` 的 `wallstreet`、`sound` 保持原名不变
- `engine/studioc.py` 内置 `SKILL_ALIASES` 旧名无感兼容：`prefer`、`doctor --only`、`set`、`log`、`ask`、`recipe` 及老项目/旧 `config.json` 读写自动将旧名映射至新名；`prefer` 同时拦截 `voicetemp` 与旧名 `temp-voice` 设为默认配音

## 0.7.2（2026-12-02）
- 现有 10 个 Skill 实效体检 Top 5 全面优化：
  - `04 news-snap`：清理新闻站静态广告横幅/侧栏热榜并默认 `--crop` 裁出干净正文列（同步升级 `wallstreet` `cssWidth` 自动读取 `news.json` 的 `cssW`）；修人民网隐藏 `<h1>` 致坐标失效；支持跨行内标签 `--find` 与可见性核验；白屏/报错页返回非零且绝不污染 `sources.json`
  - `04 cn-sourcing` & `04 footage`：B站检索扩充官媒与科技/财经官号白名单并支持 `--official`/`--order`/`--max-dur`、`★` 置顶；新闻去重、`http://` 升 `https://` 并聚合高时效直连快讯；`footage` 默认 `1080p`（优先 `avc1`）、支持显式 `--cookies`/`--cookies-from-browser`、新增 `preview` 直拉 B站 `videoshot` 雪碧图、修 `sheet` 自适应列数与绝对时间码
  - `04 bgm`：`fetch()` 3 次退避重试；清理失效 `--mood upbeat`；incompetech 默认 `--no-vocal` 并支持 `--exclude` 过滤重金属/喜剧；新增 `inspect` 客观声学体检（响度/LRA/前 3 秒陡度/300–3400Hz 人声频段占比）与 `audition` 15 秒人声混音试听
  - `02 spoken-script` & `03` 三套配音：`lint.py` 降误报并校验 `say` 内容与长度、`A股/B站` 与 `【】[]/~`；`transcribe.py` 与 `host-polish` 统一开 `vad_filter=True`、修中英混排空格粘连、36 字硬上限与孤立标点剔除；三套 `align()` 大小写归一化与符号补全；`temp-voice`/`api-voice` 加 8ms micro-fade 并默认规范响度至 `-16 LUFS`；`host-polish` 新增 `snap()`、删口头语二次收拢静音、原片无损抽音、`--no-cut` 流复制与分块对齐；全链路 JSON 改 `utf-8-sig`
  - `07 publish-check` & `08 publish-fill`：07 接入 `ocr.json` 二维码、`facts.md` 待核扫描、全局跳过 `x_unused`、去重并补强财经委婉荐股/导流/水印线索、`frames.py` 默认升至 960px 且标签改 ASCII 去豆腐块；08 修 `error` 误写 `filled`、视频号短标题 6–16 加权字符与符号白名单校验、抖音改 `js_click()` + 逐行 `insert_text()`、三平台校验末尾 `x_credit` 署名、X 长帖超长自动回退 `compose/post` + 剪贴板

## 0.7.1（2026-12-02）
- 05 剪辑出片接入原生风格 `wallstreet`（v2.7.1）：从 `wallstreet-explainer` 拆分纯 05 剪辑出片能力，去掉上游找素材/新闻截图/临时配音等重复脚本与本机配置，新增 Studio C 原生读写桥接（`studioc_io.mjs`/`studioc_io.py`、`extract_clips.py`、`check.py`），直接读 `02-script`、`03-voice`、`04-assets` 并交付 `05-edit/shots.md`、`film.mp4`、`review.json`，支持 16:9 / 9:16 双画幅与真人口播 / 无人动效双模式

## 0.7.0（2026-12-02）
- 正式更名为 **Studio C（`studioc`）**：仓库改为 `HeyChengC/studioc`，总包目录 `studio/` → `studioc/`，引擎 `studio.py` → `studioc.py`，skill 名 `name: studioc`，进度页加上 Studio C 标识
- 保持向后兼容：`spec` 协议号继续为 `"studio/1"`，`window.STUDIO_PROGRESS` 与 `project.json` 的 `studio` 版本字段不变；本机浏览器与配乐缓存环境变量升级为 `STUDIOC_BROWSER_DIR` / `STUDIOC_BROWSER` / `STUDIOC_BROWSER_PROXY` / `STUDIOC_CACHE_DIR`，同时自动兼容旧 `STUDIO_*` 变量和旧默认目录，保留已有登录态

## 0.6.1（2026-12-02）
- 08 publish-fill：新增 B站（`bilibili.py`，真账号实测通过）和微信视频号（`channels.py`，无界 shadow DOM 交互核对与模拟测试通过）自动填；X 改为在用户自己的浏览器文字当先交接并补充 `references/x-text.md`；默认不抢前台
- 07 publish-check：合入 2026-12-01 财经/科技解读、AI 标识与素材权利调研（37 条来源更新至 `2026-12-01`）；`scan.py` 补扫 `meta.json` 顶层 `desc`、稳定币/RWA 与 `x_tts.temp` 占位音色线索
- 体检 P0/P1 修复：
  - `project.json` 新增顶层 `platforms`（`studio.py new/format --platforms`），06/07/08 共用；`fill.py` 未指定平台时不再静默默认开抖音
  - 占位配音（`x_tts.temp: true`）全链路拦截：`prefer` 禁止把 `temp-voice` 设为默认配音，`check 07(final)`、`check 08`、`fill.py` 一律硬拦
  - 02 `spoken-script` 新增 `scripts/transcribe.py`（从真人口播或纯音频转稿并落盘 `asr.json`），打通 02→03 真人口播/纯音频链路；03 `host-polish` 支持 `00-input/audio/` 纯音频并可复用 02 的 `asr.json`
  - 04 `news-snap` 修好固定高度 `body`（如新华网）滚动失效；04 四个脚本（`fetch/snap/footage/bgm`）写 `sources.json` 全部加文件锁防并发丢条目；`cn-sourcing` 不再跨模块改 `02-script/facts.md`；`footage` 低分辨率提醒
  - 08 `fill.py` 修好封面挑选忽略 `chosen.cover`、3:4 封面误当横封面以及 `chosen.title` 越界静默回退
  - `studio.py`：修 `check 05` 在 `pass: false` 时返回 0、支持「已有成片」路线、修非对象条目崩溃、无 `format.duration` 时改拿配音时长对比；`doctor` 实查 Python Playwright 对应版本 Chromium 并支持 `py:` 版本号与 `--only <skill>`；修 `estimate` 59.6 秒显示 `0 分 00 秒`、`format --duration 0` 清空时长、`set --addons` 保留主 skill、`SKILL.md` 不再自动批量收入外部 `skills/` 目录

## 0.6.0（2026-12-01）
- 03 配音：`api-voice`（正式配音，调语音合成接口，先接豆包；用用户本人声音做的音色；不加 `--yes` 只报句数和字数，问过用户才调；逐字时间用接口返回的字幕时间，没有就用 faster-whisper 对齐）
- 04 素材：外接 `bgm`（配乐：按稿子定情绪、BPM、长度和起落；从 Mixkit、incompetech 找曲子；登记授权，CC BY 的署名写进 `x_credit`；截到片长、淡入淡出、量响度）
- 08 publish-fill：sources.json 里要署名的素材（`x_credit`），署名自动加到简介末尾；标了 `x_unused` 的不加
- 07 publish-check：S2 配乐授权带 NC、ND、SA、仅供学习的按 block；新增 S3 要署名的素材；scan.py 给这两条出线索
- 08 publish-fill 用真账号实测抖音：修了 AI 声明没传进去的错；再次登录时接着用已经开着的页面，不换新二维码
- 03 api-voice 用真接口实测豆包（本人音色、seed-icl-2.0）：逐字时间正常返回

## 0.5.0（2026-12-01）
- 03 配音：`temp-voice`（edge-tts 临时配音，逐字时间直接取，念法和写法自动对齐）、`host-polish`（真人口播精修：缩停顿、逐字对齐，口头语和重复只给建议、确认后才剪）
- 04 素材：主 skill `cn-sourcing`（国内直连来源表，新闻、B站、公告三个搜索入口，PDF 渲页，授权判断）；外接 `footage`（实拍视频截段、联系表、切点、抽帧）、`news-snap`（新闻原文截图、关键句的框）。下载的东西都自动登记进 sources.json
- 08 待发布：`publish-fill`，抖音自动填到发布前（专用浏览器窗口，用户自己扫码登录），小红书、B站、视频号手动交接；不点发布、不存草稿
- publish-fill 的专用窗口默认不走代理（`--no-proxy-server`），要走系统代理设 `STUDIO_BROWSER_PROXY=system`
- spec：08 的 status 加 `ready`（手动交接）；07 可以写 `x_ai_declare` 给 08 用
- 总规矩加第 9 条：配音只用本人或拿到授权的声音，用了 AI 配音按平台要求声明

## 0.4.0（2026-12-01）
- 02 写稿接入主 skill `spoken-script`：一个账号一份风格档案（`<projects_root>/_profiles/<账号>/spoken.md`）；写稿、整理用户给的稿子、按意见只改受影响的句子；`lint.py` 查表达毛病、缺念法、长句和时长；交 `script.json` 和 `facts.md`（事实和出处）
- 07 合规审核接入主 skill `publish-check`：稿子阶段和发布前各查一次，财经、AI 声明、素材权利、导流细查；发布前直接用 `03-voice/words.json`，不再识别语音；`frames.py` 抽帧拼联系表，`scan.py` 找线索；交 `issues.json` 和给人看的 `report.md`
- spec：加 `02-script/facts.md`、`07-compliance/report.md` 和 `work/`、风格档案；issues.json 的 where 加 `desc`、`asset`，block 和 warn 必须写 fix 和 back_to
- check：02 查 say 的类型、提醒待核的事实；07 查改法和退回的模块，缺 report.md 时提醒
- 第一次写稿、还没有风格档案时，跟风格、画幅一起问要不要给几篇旧稿

## 0.3.0（2026-11-27）
- 每条新片开做前一次问清：风格、画幅（都问）、时长（给了稿子、真人口播、音频就按内容估，不问；估不了才问）
- 新命令 `studio.py estimate`：按配音、口播、音频时长或稿子字数（每秒约 4.5 字）估片长；`studio.py format`：写画幅和时长

## 0.2.0（2026-11-27）
- 定清楚什么时候问用户。要问：环境缺东西（装前问）、风格（每条片都问）、每个模块用哪个 skill（只有第一次问）、选题（用户没给题目时）、稿子（出片前一定确认）、成片、封面·标题·标签、合规要改原意的、登录花钱发布删东西、实在做不下去。其余按推荐直接做，收尾列"替你定了这些"
- 每个模块确认过的选择记进 config.json 的 `choices`，新命令 `studio.py prefer`
- 新增本文件

## 0.1.0（2026-11-27）
- 总包初版：8 个模块、每条片一个项目文件夹、文件格式 spec studio/1
- studio.py：new / add / set / log / check / progress / recipe / ask / answer / doctor / version
- 文件锁（同时跑的模块不互相覆盖）、环境检查、进度页占位
