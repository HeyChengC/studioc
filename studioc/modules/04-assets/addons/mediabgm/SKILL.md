---
name: mediabgm
description: Studio C 04 素材的外接 skill：给片子找配乐。按稿子和配音定情绪、BPM、长度和起落，从授权写得清楚的公开曲库（Mixkit、incompetech）筛掉人声与违和风格后找候选，用客观声学体检（inspect）与 15 秒人声混音试听（audition）辅助拍板，存进 04-assets/audio/ 并登记出处和授权，再截到片长、加淡入淡出。用户说"配个乐""找 BGM""加背景音乐"时用。
---

# 配乐（mediabgm）

只管找曲子、客观体检与试听、登记授权、截长度。正式成片混音（配乐压到人声以下、整体响度）归 05 的风格 skill。风格 skill 自带配乐的（比如用代码合成底乐的风格），用风格自己的，不用找。

## 怎么做

脚本：`python <本 skill>/scripts/bgm.py <子命令> ...`

1. **定需求**：`plan <项目>` 写出 `04-assets/work/bgm_plan.md`，里面有片长、人声起止和每句的时间。把情绪、BPM、关键词、起落填上：
   - 有口播或配音的，只要纯音乐，不要人声和歌词。
   - 情绪跟着稿子的讲法走：拆一笔账、讲原因，用克制、有一点推进感的底乐；讲冲突、悬念，用暗一点、有张力的；结尾升华可以亮一点。一条片一首，最多两首。
   - BPM 一般 80–110。信息密、语速快的片子，别选太快、太满的。
   - 起：片头淡入。落：最后一句说完后 1–2 秒内收掉。
   - 还没有配音时按 project.json 的时长估，配音出来后再跑一次 plan。
2. **找候选**：`search`，两个库各挑一两首，关键词见下表。
   - `search <项目> --lib mixkit --genre rhythmic-underscore [--page 2] [--min-len 30] [--exclude 词]`：`--mood`、`--tag`、`--genre` 一次用一个。
   - `search <项目> --lib incompetech --feel Mysterious,Grooving --bpm 80-110 --min-len 60 --exclude metal,comedy,humorous,aggressive`：可加 `--q` 搜曲名、介绍、乐器。第一次要取目录，服务器慢，要等一两分钟。
   - **默认去人声 + 排除违和风**：`search` 默认开启 `--no-vocal`（自动过滤 `instruments`/`description`/`title`/`feel` 中含 `vocal`/`voice`/`choir`/`sing`/`chant`/`rap`/`lyrics`/`opera` 等人声词的曲目；确实要人声时加 `--allow-vocal`）；incompetech 默认排除 `metal,comedy`，口播/财经类建议按上例追加排除 `humorous,aggressive`（关闭排除加 `--exclude none`）。
   - 曲子要比片长长。
3. **体检与人声试听（解决 Agent 听不见声音的问题）**：
   - 先把 2–3 首候选用 `--preview` 下到工作区（**不写入 `sources.json`**）：
     `get <项目> <编号> --preview`
   - **客观声学体检**：`inspect <音频文件 ...> [--json] [--bpm] [--out 路径]`
     - 输出全局 `I`（LUFS）、`LRA`（动态起伏：偏稳 ≤5 / 适中 5–8 / 偏起伏 >8）、`TP`（真峰值）、前 3 秒响度与全曲均值差 `intro_delta_db`（判断开头冲不冲）、人声核心频段 `300–3400Hz` 能量占比 `vocal_band_ratio`（判断抢不抢人声/疑似含强人声）及高频占比，并给出结论标签（如 `适合口播垫底` / `开头偏冲建议截掉前奏` / `动态过大慎用` / `中频偏满注意降噪或压低`）。
     - 优先留下标记 `适合口播垫底`、`LRA` 偏稳、`vocal_band_ratio` 偏低（一般 `< 0.50`）的曲目；若提示 `开头偏冲建议截掉前奏`，后面截长度或试听时用 `--start` / `--offset` 避开前奏。
   - **15 秒人声混音试听**：`audition <项目> <bgm文件 ...> [--dur 15] [--offset 0] [--duck -20]`
     - 自动读取 `03-voice/voice.wav`（无配音时只出纯曲 15 秒片段），把每首候选截取 15 秒并按实际响度压低到人声下 `-20 dB`，拼成 `04-assets/work/audition_<名>.mp3`（不污染 `sources.json`）并打印各首时间段，交给用户 10 秒听完拍板（或配合 `studioc.py ask` 询问用户）。
4. **正式下载登记**：`get <项目> <编号> --for l01,l02 --note "情绪，用在哪几句"`。编号是最近一次 search 列出来的；若前面已 `--preview` 下载过，会直接复用 `04-assets/work/` 里的文件不再重下。incompetech 服务器慢，实测 3 MB 下了数分钟；Mixkit 一两秒。若已有两首正式登记过，没选上的那首在 `sources.json` 里加 `"x_unused": true`（文件留着），08 就不会给它署名。
5. **截长度**：`fit <项目> <04-assets/audio 里的文件> --len <片长>`，默认淡入 0.5 秒、淡出 1.5 秒。开头太平或 `inspect` 提示太冲，用 `--start` 换个起点。会量响度；装了 librosa 的还会估 BPM。

用户自己下好的曲子：放进 `00-input/audio/`，问清从哪下的、什么授权、作者是谁，再登记：
`add <项目> <文件> --src-url <链接> --license <授权> --author <作者> [--for ...]`

## 关键词

| 片子要的感觉 | Mixkit（均已实测有效） | incompetech `--feel`（口播默认配 `--exclude metal,comedy,humorous,aggressive`） |
|---|---|---|
| 拆一笔账、讲原因（默认） | `--genre rhythmic-underscore`、`underscore`、`corporate-music`；`--tag documentary`、`background`、`news` | Grooving、Relaxed、Mysterious |
| 悬念、冲突 | `--mood mysterious`、`suspenseful`、`tension` | Mysterious、Suspenseful、Dark |
| 严肃、沉重 | `--mood serious`、`sombre`、`reflective` | Somber、Calming |
| 轻松、好奇 | `--mood playful`、`quirky`、`happy`、`energetic`、`cheerful` | Bouncy、Bright（需要幽默感时用 `--feel Bouncy,Humorous --exclude metal`） |
| 科技、未来 | `--mood futuristic`；`--tag technology`、`science` | Driving、Bright |
| 收尾升华 | `--mood hopeful`、`uplifting` | Uplifting、Bright |

## 授权规矩

- 只用授权清楚的。脚本只接两个库，结论和复核日期在 `references/libraries.md`，过了复核日期，先重新打开条款页核一遍。
  - **Mixkit**：免费授权，社交平台的视频可以用，不用署名；不能用在电视电台播出、CD/DVD、游戏里，不能把曲子单独再发布。条款不许脚本整库抓取，所以一次只翻一页列表，只下选中的那首。
  - **incompetech**：CC BY 4.0，必须署名。`get` 把署名原文写进 sources.json 的 `x_credit`，08 发布时写进简介。
- 用户给的曲子，带 NC（非商用）、ND（禁止改编）、SA（相同方式共享）、"仅供学习"的不用，`add` 会拦。用户确认另有授权的，加 `--force`。
- 平台 App 自带的曲库（剪映、抖音等）只能在平台里加，Studio C 在本机出片，混不进去。用户想用，成片先不带配乐，发布时在 App 里自己加。
- 网络请求都直连不走代理，带明确超时与 3 次指数退避重试；JSON 读取兼容 UTF-8 BOM（`utf-8-sig`）。incompetech 的目录缓存在本机（`STUDIOC_CACHE_DIR`，兼容旧 `STUDIO_CACHE_DIR`，不设就放在系统的缓存目录），30 天更新一次。

## 交什么

- `04-assets/audio/`：原曲 mp3，和截好的 `*_fit.wav`（48k 立体声）。
- `04-assets/sources.json`：两个正式文件都登记，kind 是 audio，有 src_url、license、author、for、note；截好的那条另有 `x_from`、`x_cut`、`x_lufs`；incompetech 的有 `x_credit`。
- `04-assets/work/bgm_plan.md`：需求和挑的理由；`04-assets/work/audition_*.mp3`：试听混音（不进 `sources.json`）。

## 怎么检查

1. `python S/engine/studioc.py check <项目> 04`。
2. 对候选和 `*_fit.wav` 跑 `inspect` 核验无开头偏冲、动态不过大、中频不抢人声，并结合 `audition` 试听确认人声清晰、结尾收得住。
3. 要署名的，`x_credit` 要在，08 填简介时带上。
