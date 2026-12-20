# 08 待发布（`08-publish`）

把过完 `07` 检查的成片、封面、标题、简介、话题和 AI 声明填进各平台发布页，停在发布前。**只填，不发；不存草稿，不定时，不抢前台，最后由你自己点发布。**

## 产出和规矩

| 项 | 说明 |
| :--- | :--- |
| **前置条件** | 必须过完 `07` 发布前检查（`stage: final` 且没有未改完的 `block`），且不能带着临时占位配音（`x_tts.temp: true`）进发布 |
| **产出** | `08-publish/<平台>.json`（`status`：`filled` 已填好 / `ready` 手动交接 / `published` 发完回填链接） |
| **自动署名** | 自动把 `04-assets/sources.json` 里用上的 `x_credit` 署名加到简介末尾 |
| **登录安全** | 专用浏览器配置放在 `STUDIOC_BROWSER_DIR`，扫码和验证码都由用户在窗口里自己完成，脚本不碰密码 |

在待发布页按平台复制完整定稿。用户确认发布后，执行 `python studioc/engine/studioc.py published <项目> --platforms douyin,channels,bilibili`，只列已发布的平台。

## 已接入 Skill

| Skill | 角色 | 支持平台 | 入口 |
| :--- | :---: | :--- | :--- |
| **`publish`** | 主 | 抖音、B 站、视频号和 X 预填。微信公众号手动交接，小红书仅备文案。 | [发布指南](publish/SKILL.md) |

> 第三方致谢见 [`publish/NOTICE.md`](publish/NOTICE.md)。
