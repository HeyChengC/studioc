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

*暂时还没内置默认主 skill。*

适合接进来的方向：代码生成封面、AI 生图封面、标题和话题标签 skill。跟总包说「用 Studio C 装 `<链接或文件夹>`」即可按 [`references/intake.md`](../../references/intake.md) 接入。
