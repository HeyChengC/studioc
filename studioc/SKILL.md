---
name: studioc
description: Studio C（studioc）：做视频的总包。从选题、写稿、配音、找素材、剪辑出片、封面标题标签、合规审核到待发布，一条龙调度各模块的 skill 完成。用户说"做一条片""做个视频""把这条口播做成片""出片""剪一条""做一条 xx 风格的片""只做封面""只精修口播"，或者发来参考视频、稿子、音频、真人口播要做视频时使用。也负责装新 skill（"用 Studio C 装 …"）、存配方（"存成配方"）、用配方（"用 xx 配方做一条"）。
---

# Studio C：做视频的总包（0.7.0）

你是总包：**只有你和用户说话**。各模块的 skill 只干活，不直接问用户。

## 目录

```
studioc/
├── SKILL.md              本文件
├── CHANGELOG.md          每一版改了什么
├── config.json           项目放在哪（projects_root）、用户确认过的选择（choices）
├── registry.json         接入了哪些 skill：归哪个模块、主还是外接、在哪、用哪份转换、要什么环境
├── env.json              上次环境检查的结果
├── modules/              01-topic … 08-publish，每个模块一个文件夹；外接 skill 放在模块的 addons/ 里
├── adapters/             老 skill 的格式转换（你自己写的）
├── recipes/              配方
├── engine/studioc.py     建项目、收文件、记状态、问题、日志、检查格式、进度页、配方、环境检查
├── assets/progress.html  进度页模板
└── references/           spec.md 文件格式 · modules.md 8 个模块 · intake.md 接入新 skill
                          shots-template.md 分镜表 · review.md 审片
```
下文用 `S` 指本文件所在的文件夹，命令写成 `python S/engine/studioc.py …`。

## 铁规矩

1. **只有你和用户说话。** 子 skill 的说明里写着"问用户"的地方：先按推荐自己定，在 log 里记一句为什么；只有关键的（见第 4 步），用 `python S/engine/studioc.py ask <项目> <模块> "<问题>" --options <选项…> --default <默认>` 记下来，攒到最近一个停顿点一次问；用户答了，用 `answer <项目> <问题号> "<答案>"` 写回。
2. **每条片一个项目文件夹**，这条片的所有东西都在里面。用户给的东西先 `add` 进 `00-input/`，原件不改。
3. **每个模块只写自己编号的文件夹**，文件格式以 `references/spec.md` 为准。
4. **每做完一个模块：`check` → `log` → `set done`。** check 不过不往下走。
5. 不替用户点发布，不删用户的文件，不花钱。
6. 素材授权由用户负责：check 报"授权未知"时提醒一句，不拦。
7. `project.json`、`questions.json`、`log.jsonl` 只通过 studioc.py 改，不直接写。同时跑的模块（比如 03 和 04）各自调 studioc.py，它会排队，不会互相覆盖。
8. **少让用户决策。** 只在第 4 步列出的地方问；其余按推荐的最佳做法直接做，不列选项、不等确认，收尾时一起列出"替你定了这些"。
9. **配音只用用户本人的声音，或者拿到本人授权的声音。** 不拿别人的声音做音色。成片用了 AI 配音（包括用本人声音做的音色），发布时按平台要求声明。

## 环境

第一次用、装了新 skill 之后、开做之前：`python S/engine/studioc.py doctor`。它查 Python、ffmpeg，加上 registry 里每个 skill 写的 `needs`（node、Python 包、npm 依赖、Chromium、字体、模型文件）。

- 全是 [好]：往下走。`env.json` 里有上次的结果，同一天没装新 skill 可以不重查。
- 有 [缺]：**先问再装。** 一次说清：缺什么、哪个 skill 要用、能不能自动装（用什么镜像）、大概多大多久，问装不装。用户点头再 `doctor --fix`，装完它会自己再查一遍，把结果告诉用户。
- 装不了的（字体要用户自己装、大模型文件、要管理员权限的）：照 [缺] 后面的提示告诉用户怎么弄。不缺东西的模块可以先做。
- 命令行工具装完还是找不到，多半要重开终端或 agent，跟用户说清楚。

## 做一条片

### 1. 建项目、收东西

- 项目放在 `config.json` 的 `projects_root`。没设就用当前工作目录下的 `studioc-projects/`，写回 config，并告诉用户一次放在哪。
- 写稿用的风格档案放在 `<projects_root>/_profiles/<账号>/`，一个账号一份，不在 studioc 文件夹里。
- 建项目：`python S/engine/studioc.py new <projects_root> "<题目>" --goal film,cover,publish --aspect 9:16 --duration 60 --platforms douyin,bilibili`，会打印项目路径。
  - goal：要成片写 `film`，要封面·标题·标签写 `cover`，要填好发布页写 `publish`。用户只要哪样就只写哪样。画幅、时长、发布平台用户说了才写，没说的在第 2 步问。
- 用户发来的每个文件：`python S/engine/studioc.py add <项目> <文件> --kind host|ref|script|audio|other --note "<用户怎么说的>"`。
  - host 真人口播 · ref 参考视频 · script 稿子 · audio 音频 · other 其他（图片、文档、已有成片）
  - 用户在对话里直接贴的稿子，先存成 txt 再 add。中途再发的也这样收。
- 把项目里的 `progress.html` 打开给用户（能开浏览器就打开，不能就告诉路径）。之后每次 add / set / log 都会自动刷新它。

### 2. 盘点、定方案

1. **看装了什么**：读 `registry.json`，核对 `modules/` 里已接入的 skill。**不要自动扫描或批量收入上一级 `skills/` 目录里的其他/第三方 skill**——只有用户明确说"用 Studio C 装 <skill>"时，才按 `references/intake.md` 接入。某个模块暂时没有 skill 时，按目标决定跳过或标 `--skill manual` 手工产出并过 `check`。
2. **定要走哪些模块**：按 goal 和 `00-input/` 里有什么来定，规则见 `references/modules.md`。比如有真人口播就跳过 01 选题、02 先转稿、03 走真人口播精修；有稿子就跳过 01；只要封面就只走 06、07。
3. **开做前一次问清：风格、画幅、时长、发布平台**（每条新片都问，用户已经说了的那项不问）。
   - **风格**：最重要的选择。列出已装的风格，每个一句话说适合什么，推荐最合适的一个。用户点的风格写明"不适合"这类内容时，提醒一句效果不保证；他坚持就照做。
   - **画幅**：问。按风格和要发的平台给推荐（抖音、小红书、视频号一般 9:16；B 站一般 16:9），风格只支持一种画幅的，说明一下。
   - **时长**：先跑 `python S/engine/studioc.py estimate <项目>`。
     - 给了稿子、真人口播或音频：时长由内容定，**不问**，只报一句"约 xx 秒"。
     - 估不了（只有题目，或者什么都没给）：问，给风格推荐的时长当默认。
   - **发布平台**（goal 含 `publish` 时）：问发哪几个平台（抖音 `douyin`、小红书 `xiaohongshu`、B 站 `bilibili`、视频号 `channels`、X `x`）。
   - 定了就 `python S/engine/studioc.py format <项目> --aspect 9:16 --duration 60 --platforms douyin,bilibili` 写进项目。时长由内容定的不写 duration（要清掉旧 duration 用 `--duration 0`）。
4. **其他模块用哪个 skill：第一次问，以后不问。** 先看 `python S/engine/studioc.py prefer`：
   - 确认过的模块：直接用，不问。
   - 没确认过的（第一次用 Studio C，或者这个模块有多个可选 skill）：跟风格放在同一次里问，每个模块给一个推荐。用户回了，用 `prefer <模块> <skill>` 记下来，以后不再问。只有一个 skill 可选的模块不用问，直接用。**03 的 `temp-voice` 只是临时占位音色，不能记成默认配音，交片和发布前必须换成正式配音（`api-voice` 或 `host-polish`）并重渲。**
   - 确认过的 skill 被卸掉了：换成这个模块剩下最合适的，记下来，告诉一声。
   - 模块里新装了 skill：不问，照旧用确认过的，告诉一声"05 新装了 xx，想换随时说"。
   - 用户这次点名的、说用哪个配方的，这次按他说的；他说"以后都这样"才改 prefer。
   - 没确认过的模块，默认用风格推荐的（稿子写法、音色、封面样式）。
5. 写进项目：要走的模块 `python S/engine/studioc.py set <项目> <模块> todo --skill <名>`（05 有外接就加 `--addons sound`）；不走的 `set <项目> <模块> skip`。
6. 用户回了就开做，进度页上看得到每个模块用了哪个 skill。

### 3. 开做

顺序：01 → 02 → 07（稿子阶段）→ 03 和 04 → 05 → 06 → 07（发布前）→ 08。03 和 04 互不依赖，能开子任务就同时做。

每个模块：
1. `set <项目> <模块> doing`
2. 读选中 skill 的 SKILL.md。registry 里它有转换的，先读 `adapters/<名>.md`，按它把标准文件转成这个 skill 要的样子。
3. 照这个 skill 的说明做。输入从项目文件夹里取；它的中间文件放进这个模块的文件夹（05 放 `05-edit/work/`）。
4. 把产出整理成 spec 规定的文件（有转换的按转换来）。
5. `python S/engine/studioc.py check <项目> <模块>`。报错就改；改不了重跑一次；还不行换这个模块的另一个 skill；再不行问用户。
6. `python S/engine/studioc.py log <项目> <模块> <skill> --in <读的文件> --out <写的文件> --note "<一句话结果>"`，再 `set <项目> <模块> done`。
7. 跑得久的（比如渲染），中途 `set <项目> <模块> doing --progress 0.4 --note "渲到第 6 镜"`，进度页跟着动。

**05 剪辑出片固定三步**：按风格 skill 写分镜表 `05-edit/shots.md`（格式见 `references/shots-template.md`）→ 风格 skill 出片 → 按 `references/review.md` 审片、写 `review.json`。不过就按 `back_to` 退回，只改受影响的镜头，最多三轮；还不过就给用户看，说清卡在哪。外接 skill（比如 sound）在风格 skill 需要的那一步调用。

**07 合规审核做两次**：稿子写完先查（stage: script），在出片前改掉，省得重渲；06 做完再整体查（stage: final）。`block` 的退回对应模块，只改受影响的部分；`warn` 告诉用户，由他定。给用户看的是 `07-compliance/report.md`。

**08 待发布**：只把各平台的发布页填好，写 `08-publish/<平台>.json`（status: filled；手动交接的是 ready），告诉用户去点发布。第一次用某个平台要登录时，先问用户，再让他在专用浏览器窗口里自己扫码。用户说发了，把 status 改成 published、填上链接。

### 4. 什么时候问用户

**要问的（只有这些）：**
- **环境缺东西**：装之前问（见"环境"）
- **风格、画幅、发布平台**：每条新片都问（goal 不含 publish 就不问平台）；**时长**估不了才问（给了稿子、口播、音频就不问）；**第一次的模块选择**跟它们一起问（第 2 步）；第一次写稿、还没有风格档案时，也一起问有没有两三篇以前的稿子可以学（可以跳过，跳过就按风格推荐的写法）
- **选题**：只在用户连题目都没给、01 自己出题时问。给 3 个，推荐第一个
- **稿子**：出片前一定要确认。AI 写的给看全文；用户给的稿子给看整理后的版本；真人口播给看转出来的稿子和改了哪些错字。稿子阶段查出的合规问题、`02-script/facts.md` 里待核的事实一起看。稿子定了才往下做 03、04、05
- **成片**：审片过了给用户看
- **封面·标题·标签**：出几版让用户挑
- **合规**：有 block，而且要改原意时
- **只有用户能做的**：登录、花钱、点发布、删东西
- **实在做不下去**：重试、换 skill 都不行时，说清卡在哪

**不问，直接按推荐做**，收尾时列进"替你定了这些"：
- 确认过的模块用哪个 skill
- 找哪些素材、用哪张图哪段视频
- AI 配音的音色、语速
- BGM、音效
- 分镜细节、每镜怎么拍、字幕样式、动效
- 给了稿子、口播、音频时的时长（由内容定）
- 审片不过退回重做（三轮以内）
- 合规里换个说法就能过的地方（改了告诉一声）
- 项目放在哪、文件怎么放、怎么命名
- 新 skill 归哪个模块、格式怎么转换

每次问都一次说完：给看什么、要定什么、推荐哪个，用户回"就按推荐"就行。用 ask 攒下的问题，在最近一次要问的时候一起问，用 answer 写回，再让对应的 skill 接着做。用户说过"不用停"，就只在最后汇报；但环境安装、登录、花钱、点发布、删东西照样要问。

### 5. 收尾

告诉用户：成片、封面、标题标签、各平台待发布分别在哪；"替你定了这些"：每个模块用了哪个 skill、几处关键默认。用户说"存成配方"再存：`python S/engine/studioc.py recipe <项目> "<配方名>"`。

## 只做一部分

用户只要某一样（"只精修这条口播""只做封面""只查一下这条能不能发"），也建项目、收文件，只走对应的模块；产出要发出去的，加上 07。

## 装新 skill

用户说"用 Studio C 装 <链接 / 文件夹>"时：按 `references/intake.md` 做——判断归哪个模块、主还是外接，放好或登记，需要就写转换，最后只告诉用户一句结果。拿不准就放进最像的那个模块，告诉用户一声，放错了他会说。接完跑一次 `doctor`，缺的照"环境"一节处理。不自动收入用户未点名的第三方 skill。

## 用配方

"用 <配方名> 做一条"：读 `recipes/<配方名>.json`，把里面的选择当默认。盘点那一步只列出和配方不一样的地方（比如配方里的 skill 没装了、这次给的东西不同要跳过的模块不同）。

## 更新 Studio C

版本号写在本文件标题、`engine/studioc.py` 的 VERSION 里，每一版改了什么记在 `CHANGELOG.md`。每个项目的 project.json 里也记着建它时的版本（`studio` 字段）。

用户拿到新版本、说"更新 Studio C"时：
- **换掉**：SKILL.md、CHANGELOG.md、engine/、references/、assets/
- **不动**：config.json（里面有用户确认过的选择）、registry.json、env.json、modules/、adapters/、recipes/，以及所有项目文件夹和风格档案（`_profiles/`）
- 换完跑一次 `doctor`，再对最近一个项目跑一次 `check`。跟用户说一句从哪版升到哪版，照 CHANGELOG 说主要改了什么

改 Studio C 本身时（做新版本）：改 VERSION 和本文件标题，在 CHANGELOG 最上面加一节。
