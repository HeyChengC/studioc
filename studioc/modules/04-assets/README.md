# 04 素材（`04-assets`）

面向国内直连网络环境，按稿子逐句筹备实拍视频、权威新闻原文截图、公司公告与授权清晰的背景音乐，并将全部出处与授权信息自动登记进 `sources.json`。可与 `03-voice` 并行执行。

## 模块契约

| 项 | 说明 |
| :--- | :--- |
| **标准产出** | 各类媒体文件（`video/`、`news/`、`audio/` 等）+ **`04-assets/sources.json` ★（硬契约：出处与授权台账）** |
| **优先级原则** | 官方原文/公告 → 权威媒体原发截图 → 官方发布会视频 → 当事人公开影像 → 自绘数据图 → 免费图库 |
| **并发与署名** | 全部下载/截图/配乐脚本写 `sources.json` 均带文件锁；需署名的 CC BY 配乐写入 `x_credit`，由 `08` 自动追加至简介末尾（`x_unused: true` 自动忽略） |

## 已接入 Skill

| Skill | 角色 | 核心能力 | 入口文档 |
| :--- | :---: | :--- | :--- |
| **`cn-sourcing`** | 主 | 国内直连官方来源检索（人民网新闻、B站官方号、巨潮上市公司公告 PDF 渲染）与基础授权判定 | [`cn-sourcing/SKILL.md`](cn-sourcing/SKILL.md) |
| **`footage`** | 外接 | 实拍视频片段检索（B站直连 / YouTube）、只下载所需区间、生成带时间码联系表、镜头切点检测、原帧率抽帧、波峰查剪口响度 | [`addons/footage/SKILL.md`](addons/footage/SKILL.md) |
| **`news-snap`** | 外接 | 公开新闻网页干净截图（去弹窗与悬浮条、等待字体、修复固定高度 `body` 滚动），精确量取关键句高亮框坐标 | [`addons/news-snap/SKILL.md`](addons/news-snap/SKILL.md) |
| **`bgm`** | 外接 | 按稿子与配音时长规划情绪/BPM/起落，从 Mixkit 与 incompetech 检索授权清晰的纯音乐、自动登记署名并裁切淡入淡出 | [`addons/bgm/SKILL.md`](addons/bgm/SKILL.md) |
