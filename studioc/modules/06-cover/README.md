# 06 封面 · 标题 · 标签（`06-cover`）

用户选定方案后，按 9:16、3:4、4:3 和 16:9 独立构图。点击比例切换预览，下载按钮保存当前图片。标题、简介、正文和标签按平台检查。

## 产出和规矩

| 项 | 说明 |
| :--- | :--- |
| **产出** | `06-cover/cover_*.png`（横竖版加 `_4x3` / `_16x9` / `_9x16` / `_3x4` 后缀）+ `06-cover/meta.json` |
| **字数检查** | `studioc.py check 06` 按 `project.json` 的 `platforms` 检查上限：抖音 `30` 字、小红书 `20` 字、B 站 `80` 字、视频号短标题 `16` 字；含 `x` 时检查 `per_platform.x.text` |
| **交互** | 默认停下让用户挑封面和标题，结果记进 `meta.json` 的 `chosen` |
| **目录规范** | 主 skill 放本目录子文件夹（可以三样全包，也可以分开接） |

## 已接入 Skill（并列主 Skill，按需二选一或联动）

- **[`cover`](cover/SKILL.md)**（主，`v1.0.0`，0 元本地代码路线）：`frames.py` 从成片/口播智能抽清晰帧 → `render.py`（Playwright 4 套母版 `action`/`editorial`/`wallstreet`/`clean` × 6 画幅、焦点避让、自动吸色、可选 `cutout` 人压字、DOM 自检 + 160px 手机缩略图联系表）+ `meta.py` 五平台标题标签强校验
- **[`coverai`](coverai/SKILL.md)**（主，`v1.0.0`，AI 生图 API 动作大片路线）：完整升级自 `create-action-covers`——锁定人物身份原照 + 动作句与主道具受力交互 + 少字层级/无字封面 + 6 画幅独立重构；`gen_cover.py` 三层本机隔离配置（环境变量 → 仓库外 `%LOCALAPPDATA%\studioc\image_api.json` → `.gitignore` 拉黑的 `local.json`，**零密钥入库**），不加 `--yes` 只报价返码 `2`，生成后自动登记 `04-assets/sources.json`（`generated`），配套 160px 联系表与同源 `meta.py` 五平台标题/视频号短标题/X 正文强校验（生字反复出错时也可先出无字动作底图交 `cover/scripts/render.py` 精确排中文）

如需再接入其他封面 skill，跟总包说「用 Studio C 装 `<链接或文件夹>`」即可按 [`references/intake.md`](../../references/intake.md) 接入。
