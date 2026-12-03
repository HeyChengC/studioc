---
name: news-snap
description: Studio C 04 素材的外接 skill：新闻原文截图。给公开的新闻网页截一张干净的正文图（自动去广告/侧栏热榜并裁切主列），量出关键句的框（支持跨行内标签高亮），自动登记进 04-assets/sources.json。失败/白屏页会直接拦截报错，不污染素材库。主 skill 要用新闻原文、公告、报告当证据时调用它。
---

# 新闻原文截图（news-snap）

财经、科技解读要拿新闻原文当证据。这个 skill 截一张干净的原文图，并量出关键句在图上的精确位置。

## 规矩

- 只截公开、免费就能看的页面。要登录、要付费才能看的不截。
- 截图是引用：每张都登记出处，授权写 `unknown`，成片里标明来源。
- 页面打不开、白屏或被验证页拦截时，脚本会**直接返回非零退出码、删除废图，且绝不写入 `sources.json` 和 `news.json`**。改用核实过的文字自己排版（`article` 场景的 `mock`），不放那个网站的标志和名字。

## 命令

```
python <本 skill>/scripts/snap.py <网址> --project <项目> --name <名字> [--find 关键句 …] [--to 正文里的一句话] [--off 140] [--for l04] [--full] [--proxy URL]
```

- **净图与裁切**：截图前会清理悬浮弹窗、顶部横幅广告、带「广告」角标卡片、右侧热榜/推荐栏与分享条；默认开启 `--crop` 自动裁切正文主列（并避开底边把文字拦腰截断），需要整屏 1600×1000 时传 `--full`。
- **精准定位与跨标签高亮**：自动跳过隐藏空 `<h1>`，选取首个可见主标题滚动到离顶 `--off` 像素（截中段用 `--to`）；`--find` 按叶子块拼接文本偏移反查起止节点，支持跨 `<strong>`/`<span>`/`<a>` 高亮，并用 `elementFromPoint` 校验真实可见性、合并同行片段。
- **网络策略**：全程无头（`headless=True`），国内站点默认直连（`--no-proxy-server`），需要走代理时显式传 `--proxy http://...`。
- **输出**：
  - `04-assets/news/<名字>.png`：2 倍像素高清 PNG。
  - `04-assets/news/news.json`：含 `scale: 2`、`viewport`、`cssW`、`crop`、`h1`、`h1text`、`hits`。坐标已按 `crop` 原点偏移对齐，**任意高亮框坐标乘以 `scale`（2）即严格等于最终 PNG 像素坐标**。在 `05-edit` 的 `article`/`desk` 场景使用裁切图时，同时传入 `cssW: info.cssW`（`--full` 时 `cssW` 为 1600，可省略）。

## 依赖

Python 版 Playwright：`pip install playwright`，再 `python -m playwright install chromium`。没装 Chromium 时，会改用本机的 Edge 或 Chrome。可选安装 Pillow 用于纯色/白屏废图二次兜底检测。
