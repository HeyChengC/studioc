# 05 剪辑出片（`05-edit`）

Studio C 最核心的模块。原则是：**随风格变的装进风格 skill，不随风格变的 Studio C 统一做**。风格 skill 管怎么讲、分镜、画面、字幕、动效和混音；Studio C 统一管分镜表格式、审片底线和退回重做。

## 固定三步

1. **写分镜表**：按风格 skill 和 [`references/shots-template.md`](../../references/shots-template.md) 写 `05-edit/shots.md`（首尾接上，每镜七栏填全）
2. **渲染出片**：调用风格 skill 渲出 `05-edit/film.mp4`（中间文件放 `05-edit/work/`）
3. **统一审片**：跑 `studioc.py check <项目> 05 --deep` 查底线（`-14 LUFS ± 1`、真峰值 `≤ -1`、安全区、无超 0.5 秒黑屏），再按风格的审美标准写 `05-edit/review.json`。不过就按 `back_to` 只改受影响的镜头，最多三轮

## 产出和规矩

| 项 | 说明 |
| :--- | :--- |
| **产出** | `05-edit/shots.md`、`05-edit/film.mp4`（其他画幅加后缀如 `film_9x16.mp4`）、`05-edit/review.json`、`05-edit/work/` |
| **怎么接风格** | 别人的风格不用按 Studio C 重写，总包在 [`adapters/`](../../adapters/README.md) 自动写一份转换 |
| **目录规范** | 主 skill（`kind: "style"`）放本目录子文件夹；外接 skill 放 [`addons/`](addons/README.md) |

## 已接入风格与外接

| Skill | 角色 | 做什么 | 入口 |
| :--- | :---: | :--- | :--- |
| **`wallstreet`** | 主（风格） | 华尔街式财经 / 科技解读短片风格（16:9 横屏 & 9:16 竖屏，真人口播与无人动效双模式） | [`wallstreet/SKILL.md`](wallstreet/SKILL.md) |
| **`sound`** | 外接 | 真录音效：从 Freesound 按下载量、评分人数和录音描述挑 CC0 音效，转 48k WAV 并登记出处（思路参考 vibe-motion/sound） | [`addons/sound/SKILL.md`](addons/sound/SKILL.md) |

## 可以接的公开风格

- [`HeyChengC/wallstreet-explainer`](https://github.com/HeyChengC/wallstreet-explainer) — 华尔街式财经 / 科技解读短片风格（支持 16:9 横屏 & 9:16 竖屏、真人口播与无人出镜双模式，内置 33 个横屏场景模板与 20 个竖屏 vpro 精装组件）
- [`HeyChengC/vibe-knowledge-film`](https://github.com/HeyChengC/vibe-knowledge-film) — 抖音「Vibe 知识大赏」式字幕科普短片风格（仅 16:9 横屏，内置「C 夜曲」与「B 寓言」双外观，Canvas + Playwright 逐帧代码直出与事件音效合成）
- [`HeyChengC/mixcut`](https://github.com/HeyChengC/mixcut) — 电影 / 影视混剪风格（默认 4:3，先有立论句与台词链、结构挂在音乐形状上，支持原片台词与旁白配音双模式）
- [`HeyChengC/bighead-collage`](https://github.com/HeyChengC/bighead-collage) — 9:16 竖屏大头剪贴人物短片风格（15–60 秒人物故事与反常事件，大头照片剪纸小舞台、曲线运镜、贴条大字、固定安全区字幕与自动音效混音）
- [`HeyChengC/comic-scroll-explainer`](https://github.com/HeyChengC/comic-scroll-explainer) — 9:16 竖屏长漫画人文解说风格（固定角色演动作、停-甩-停竖向长页 SVG 引擎、深色单行字幕条，纯配音驱动）

跟总包说「用 Studio C 装 `<仓库链接或本地目录>`」就能自动接进来。
