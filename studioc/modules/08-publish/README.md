# 08 待发布（`08-publish`）

将通过 `07` 终审的成片、封面、标题、简介、话题与 AI 声明填入各平台发布页，停在发布前的最后一步。**严守「只填不发、不存草稿、不定时、不抢前台」底线，永远由创作者本人点击发布。**

## 模块契约

| 项 | 说明 |
| :--- | :--- |
| **前置门禁** | 必须已通过 `07-compliance` 终审（`stage: final` 且无未修复 `block`），且严禁带临时占位配音（`x_tts.temp: true`）进入 |
| **标准产出** | `08-publish/<平台>.json`（`status`: `filled` 自动填完 / `ready` 手动交接 / `published` 用户发完回填链接） |
| **自动署名** | 自动汇总 `04-assets/sources.json` 中已使用的 `x_credit` 署名并追加到简介末尾 |
| **登录安全** | 需登录平台使用独立浏览器配置（`STUDIOC_BROWSER_DIR`），由用户本人扫码完成，不触碰密码与验证码 |

## 已接入 Skill

| Skill | 角色 | 平台覆盖 | 入口文档 |
| :--- | :---: | :--- | :--- |
| **`publish-fill`** | 主 | **自动填**：抖音（`douyin`）、B站（`bilibili`）、微信视频号（`channels`），含回读核对与截图<br>**手动交接**：小红书（`xiaohongshu`，规避强风控）<br>**文字当先交接**：X（`x`，精确加权计字 + 140s 校验 + 用户自有浏览器发帖框） | [`publish-fill/SKILL.md`](publish-fill/SKILL.md) |

> 第三方致谢见 [`publish-fill/NOTICE.md`](publish-fill/NOTICE.md)。
