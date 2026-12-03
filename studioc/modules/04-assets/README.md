# 04 素材（`04-assets`）

默认优先用国内能直连的来源，按稿子逐句找实拍视频、新闻原文截图、公司公告和授权清楚的配乐，全部出处和授权自动记进 `sources.json`。可以和 `03-voice` 同时跑。

## 产出和规矩

| 项 | 说明 |
| :--- | :--- |
| **产出** | 素材文件（`video/`、`news/`、`audio/` 等）+ **`04-assets/sources.json` ★（定死的交接：出处和授权）** |
| **来源顺序** | 官方原文/公告 → 权威媒体原发截图 → 官方发布会视频 → 当事人公开影像 → 自绘数据图 → 免费图库 |
| **并发与署名** | 四个脚本写 `sources.json` 都带文件锁；要署名的 CC BY 配乐写进 `x_credit`，`08` 自动加到简介末尾（标了 `x_unused: true` 的不加） |

## 已接入 Skill

| Skill | 角色 | 做什么 | 入口 |
| :--- | :---: | :--- | :--- |
| **`media`** | 主 | 国内直连官方来源搜索（人民网新闻、B站官方号、巨潮公告 PDF 渲染）和授权判断 | [`media/SKILL.md`](media/SKILL.md) |
| **`mediaclip`** | 外接 | 实拍视频片段搜索（B站直连 / YouTube）、只下要用的几秒、带时间码联系表、镜头切点、原帧率抽帧、波峰查剪口响度 | [`addons/mediaclip/SKILL.md`](addons/mediaclip/SKILL.md) |
| **`medianews`** | 外接 | 公开新闻网页干净截图（去弹窗和悬浮条、等字体、修固定高度 `body` 滚动），量出关键句的框给荧光笔用 | [`addons/medianews/SKILL.md`](addons/medianews/SKILL.md) |
| **`mediabgm`** | 外接 | 按稿子和时长定情绪/BPM/起落，从 Mixkit 和 incompetech 找授权清楚的纯音乐，记授权和署名，截到片长并做淡入淡出 | [`addons/mediabgm/SKILL.md`](addons/mediabgm/SKILL.md) |
