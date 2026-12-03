---
name: publish-fill
description: Studio C 08 待发布的主 skill。把成片、封面、标题、简介、话题和 AI 声明放进各平台的发布页，停在发布前，由用户自己点发布。抖音、B站、视频号自动填（专用浏览器窗口，用户自己扫码登录）；小红书手动交接；X 文字当先，在用户自己的浏览器里打开填好正文的发帖框。Studio C 走到 08，或者用户说"填好发布页""准备发布"时用。
---

# 待发布（publish-fill）

只填，不发。不点发布，不存草稿，不定时，不批量发。

## 开始前

- 07 发布前那次检查（stage final）要做过，而且没有没改完的 block，否则脚本不往下走。
- 标题超过平台上限（抖音 30 字、小红书 20 字、B站 80 字；视频号短标题优先读 `per_platform.channels.short_title`，按中文 1、英文/数字/空格 0.5 加权须在 6–16 字之间且符号仅允许 `《》“”：+？%℃` 及空格）的，退回 06，在 `meta.json` 的 `per_platform` 里改好。脚本不自己截断。
- 第一次在抖音、B站或视频号用：先用 `studioc.py ask` 问用户要不要打开专用浏览器登录，用户同意了再跑：

  ```
  python <本 skill>/scripts/fill.py --login douyin    # bilibili、channels 同理
  ```

  扫码、短信、验证码都由用户在窗口里自己完成，skill 不碰密码和验证码。

## 怎么跑

```
python <本 skill>/scripts/fill.py <项目> [--platforms douyin,xiaohongshu] [--ai auto|yes|no] [--open]
```

不抢前台：手动交接默认只写文案，不开页面。用户说"现在就发"，再加 `--open` 打开发布页和文件夹。自动填在专用窗口里做，窗口不切到前面，用户空了再去看。

平台优先从 `--platforms` 或 `project.json` 的 `platforms` 字段取（兼容旧 `recipe["08-publish"]` 平台列表）；没写会停下来提示指定平台，不再静默默认开抖音。

| 平台 | 做法 | 停在哪 |
|---|---|---|
| 抖音 | 自动填：传视频，填标题、简介、话题，传竖横两张封面，需要时勾自主声明里的"内容由AI生成"。每项填完读回来核对，再截一张图 | 发布页留在专用窗口里，用户检查完自己点发布 |
| 小红书 | 手动交接：用默认浏览器打开发布页，文案写进 `08-publish/work/xiaohongshu_文案.md`，打开素材所在的文件夹，列出要勾的声明。不做任何自动操作，因为小红书风控最严 | 用户自己填、自己点 |
| B站、视频号 | 自动填，做法和抖音一样。B站的分区写在 `per_platform.bilibili.zone`，转载的写 `source`（来源）。`scripts/` 里没有这个平台的模块时，退回手动交接 | 同抖音 |
| X | 文字当先：帖子正文写在 `meta.json` 的 `per_platform.x.text`，没写就不往下走。正文按 `references/x-text.md` 写，给用户确认过再写进去。脚本按 X 的算法数字数（中文一个字算 2，网址算 23，普通账号 280；Premium 写 `"long": true`），普通账号的视频最长 140 秒。然后在用户自己的浏览器（已经登录 X 的那个）里打开发帖框，正文已经带上，也复制到剪贴板，资源管理器里选中成片。要署名的素材放不下，提醒发出后回复一条 | 用户把视频拖进去、检查、自己点发帖 |

**AI 声明。** 07 在 issues.json 写了 `x_ai_declare` 就照它来。没写的话，下面任意一条成立就要勾：

- 配音是 AI 合成的，包括用本人声音做的音色（03 的 words.json 里有 `x_tts`）；
- 有 AI 生成的素材（sources.json 里有 `src_url` 是 `generated` 的）。

`--ai yes|no` 可以手动指定。

## 交什么

每个平台写一份 `08-publish/<平台>.json`：

- `status`：`filled` 表示自动填好了，`ready` 表示手动交接，`error` 表示自动填写或上传失败（附 `x_error` 说明，不伪装成 `filled`）；
- `x_todo`：要用户自己补的项，比如封面没设上、某个话题没加上；
- `x_shot`：填好后的截图，放在 `08-publish/work/`。

跑完再跑 `python S/engine/studioc.py check <项目> 08`。用户说发了，把 status 改成 `published`，填上链接。

## 规矩

- **遇到阻拦就停。** 弹验证码、短信验证、实名验证、风控提示时，停下来告诉用户，不重试，也不想办法绕过去。
- **只动发布页。** 不读评论、不点赞、不搜索。一次只做一条片，平台一个接一个来，不同时上传。
- **不用反检测手段。** 不改浏览器指纹，不模拟鼠标轨迹，窗口一直开着给用户看。
- **登录状态只存在本机。** 在专用目录里：Windows 是 `%LOCALAPPDATA%\studioc\browser\<账号>`，macOS 是 `~/Library/Application Support/studioc/browser/<账号>`，也可以用环境变量 `STUDIOC_BROWSER_DIR`（兼容旧 `STUDIO_BROWSER_DIR`）改。不进项目文件夹，也不进仓库。skill 不读、不导出 cookie。要退出登录，就删掉这个目录，删之前先问用户。
- **截图会拍到账号昵称和头像。** 项目要拷给别人时，提醒一句。
- **不走代理。** 专用窗口默认直连（国内平台不需要代理，走海外出口登录容易触发风控）。确实要走系统代理的，设环境变量 `STUDIOC_BROWSER_PROXY=system`（兼容旧 `STUDIO_BROWSER_PROXY`）。
- **调试端口。** 专用窗口开着时，本机的程序都能连上它的调试端口。发布完提醒用户关掉这个窗口。

## 依赖

Python 版 Playwright（`pip install playwright`）。用本机的 Chrome 或 Edge，不用另外下载 Chromium。

脚本是从调试端口连上专用窗口的。Playwright 文档说这种连法不如它自己启动的浏览器稳，第一次在新机器上用，要看一眼大视频能不能传完、封面能不能设上。

平台页面一改版，选择器就会失效：失效的项会进 `x_todo`，留给用户自己填。各平台的字段、上限、声明位置和已知的坑，见 `references/platforms.md`。
