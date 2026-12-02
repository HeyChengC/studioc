# 05 剪辑出片（`05-edit`）

Studio C 流水线的**核心风格插槽**。遵循「随风格变的装进风格 Skill，不随风格变的由 Studio C 统一做」原则：风格 Skill 管讲法、分镜、画面排版、动效、字幕与混音，Studio C 统一管分镜格式、审片底线与退回闭环。

## 固定三步流程

1. **导演分镜表**：按风格 Skill 与 [`references/shots-template.md`](../../references/shots-template.md) 写出 `05-edit/shots.md`（每镜起止首尾衔接、七栏填全）
2. **渲染出片**：调用风格 Skill 渲染主成片 `05-edit/film.mp4`（中间工程文件一律放 `05-edit/work/`）
3. **统一审片**：执行 `studioc.py check <项目> 05 --deep` 检查底线（`-14 LUFS ± 1` 响度、真峰值 `≤ -1`、安全区、无超 0.5s 黑屏），叠加风格审美标准写 `05-edit/review.json`。不通过时按 `back_to` 只改受影响镜头，最多三轮自动迭代

## 模块契约

| 项 | 说明 |
| :--- | :--- |
| **标准产出** | `05-edit/shots.md`、`05-edit/film.mp4`（多画幅加后缀如 `film_9x16.mp4`）、`05-edit/review.json`、`05-edit/work/` |
| **风格接入** | 风格 Skill 无需按 Studio C 重写，总包自动在 [`adapters/`](../../adapters/README.md) 生成转换规则 |
| **目录规范** | 主 Skill（`kind: "style"`）放本目录子文件夹；外接能力放 [`addons/`](addons/README.md) |

## 内置原生风格

- **`wallstreet`**（`modules/05-edit/wallstreet`，v2.7.1）— 华尔街式财经 / 科技 / 商业解读短片：支持 16:9 横屏（33 场景 + 口播层 + 手写档）与 9:16 竖屏（20 个精装 `vp-*` 组件 + 29 个 `v-*` 场景），真人口播与无人动效包装双模式
- **`lawbrief`**（`modules/05-edit/lawbrief`，v0.2.0）— 法律简报风 9:16 竖屏：粗宋网格、条款/对比/流程/分屏/时间轴/贴纸/砸章，真人口播与纯配音双模式

对总包说 `用 Studio C 装 <风格仓库链接或本地目录>` 即可自动接入其他风格并登记依赖。
