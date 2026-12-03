# 06 封面 · 标题 · 标签（`06-cover`）

封面、标题、标签决定了大部分点击，这一步默认停下来出几版给用户挑，并按要发的平台检查标题长度。

## 产出和规矩

| 项 | 说明 |
| :--- | :--- |
| **产出** | `06-cover/cover_*.png`（横竖版加 `_16x9` / `_9x16` / `_3x4` 后缀）+ `06-cover/meta.json` |
| **字数检查** | `studioc.py check 06` 按 `project.json` 的 `platforms` 检查上限：抖音 `30` 字、小红书 `20` 字、B 站 `80` 字、视频号短标题 `16` 字；含 `x` 时检查 `per_platform.x.text` |
| **交互** | 默认停下让用户挑封面和标题，结果记进 `meta.json` 的 `chosen` |
| **目录规范** | 主 skill 放本目录子文件夹（可以三样全包，也可以分开接） |

## 已接入 Skill

- **[`cover`](cover/SKILL.md)**（主，`v1.0.0`）：封面 · 标题 · 简介 · 标签全套打包
  - **轨 1（默认 0 元本地）**：`frames.py` 智能抽清晰帧 → `render.py`（Playwright 4 套母版 `action`/`editorial`/`wallstreet`/`clean` × 6 画幅 `3:4`/`9:16`/`4:3`/`16:9`/`1:1`/`4:5`、焦点避让、自动吸色、可选 `cutout` 人压字、DOM 自检 + 160px 手机缩略图联系表）
  - **轨 2（可选动作感人物生图）**：吸收 `create-action-covers` 锁脸 + 动作句与道具互动方法论，配套 `gen_bg.py` 本地隔离配置（环境变量 / `%LOCALAPPDATA%\studioc\image_api.json` / `.gitignore` 拉黑的 `local.json`），不加 `--yes` 只报价返码 `2`，生成无字动作底图并登记 `04-assets/sources.json` 后可交回 `render.py` 精确排中文大字
  - **五平台标题标签强校验**：`meta.py` 覆盖抖音、小红书、B站、微信视频号（6–16 加权短标题与白名单符号）、X（`x_len`）并导出可读 `06-cover/copy.md`

如需再接入其他封面 skill，跟总包说「用 Studio C 装 `<链接或文件夹>`」即可按 [`references/intake.md`](../../references/intake.md) 接入。
