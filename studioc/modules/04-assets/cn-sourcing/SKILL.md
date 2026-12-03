---
name: cn-sourcing
description: Studio C 04 素材的主 skill，在国内网络环境下找素材。按稿子逐句定要什么素材（新闻原文、官方视频、公告和数据、人物、配图、配乐），优先用国内直连就能打开的官方来源，找到的下好，出处和授权登记进 04-assets/sources.json。Studio C 走到 04，或者用户说"找素材""配画面"时用。
---

# 国内找素材（cn-sourcing）

很多用户没有代理，YouTube、Google、维基都打不开。这个 skill 默认只用国内能直连的来源，海外来源只当补充，用到时标"要外网"。

在 Studio C 里跑时，不直接问用户。要问就用 `python S/engine/studioc.py ask <项目> 04 "<问题>"`。只写 `04-assets/`。

## 流程

1. **读稿子。** 读 `02-script/script.json`；有 `05-edit/shots.md` 就按镜头来，每镜写了要什么素材。
2. **列需求表**，写到 `04-assets/work/plan.md`，一句一行：

   | 句子 | 要证明什么 | 素材类型 | 去哪找 | 找到的 |
   |---|---|---|---|---|

   素材类型按下面的顺序挑，越靠前越好：
   1. **官方原文**：政府、央行、监管、交易所的公告和数据，公司公告。
   2. **权威新闻原文**：新华社、人民日报、央视、财联社、澎湃等原发稿件，用截图。
   3. **官方视频**：发布会、新闻联播、官方账号的片段。
   4. **当事人**：公众人物的公开新闻影像、官方照片。
   5. **数据图**：用官方数据自己画（05 来画），不截别家做好的行情图。
   6. **氛围配图和空镜**：免费图库。

   不是每句都要素材。口播在讲道理、没有具体对象的句子，交给 05 用图形演。
3. **搜。** 照 `references/cn-sources.md` 的表去找。三类有现成脚本，国内直连、纯标准库、不走代理：

   ```
   python <本 skill>/scripts/search.py "<关键词>" --type news [--source all|people|eastmoney|thepaper|cctv] [-n 8]
   python <本 skill>/scripts/search.py "<关键词>" --type video [--official] [--order totalrank|pubdate|click] [--max-dur 300] [-n 8]
   python <本 skill>/scripts/search.py "<关键词>" --type filing [-n 8]
   ```

   - **`--type news`**：默认 `--source all` 聚合人民网（含新华社原发链）+ 东方财富财经/科技快讯 + 澎湃新闻，也可单独指定 `people`/`eastmoney`/`thepaper`/`cctv`；自动按规范化标题与去协议 URL 去重，自动把 `http://*.people.com.cn` / `http://*.news.cn` 升级为 `https://`，单一入口偶发失败时自动降级不崩。
   - **`--type video`**：搜 B站视频，内置权威官媒（央视/新华社/人民日报/观察者网/玉渊谭天/第一财经/财联社等）与知名科技企业官号名单（不再误伤粉丝团），`★` 官方号结果自动置顶；加 `--official` 自动翻页并追加官媒词只筛官方号，加 `--max-dur 300` 过滤长唠嗑，`--order pubdate|click` 切最新/播放排序。
   - **`--type filing`**：巨潮资讯上市公司公告全文搜索，直接给 PDF 链接。
   - 其他来源照表里写的办法，到网站上搜。
4. **下载并登记。** 每样都要登记出处：
   - 视频预览与下载：外接 `footage`，先 `footage.py preview <B站链接或BV号> --project <项目> --name <名>` 拉百 KB 雪碧图定入点，再 `footage.py get <链接> --project <项目> --from 秒 --to 秒 --for l03`（默认 1080p H.264）
   - 网页原文截图：外接 `news-snap`，`python <studioc>/modules/04-assets/addons/news-snap/scripts/snap.py <网址> --project <项目> --name <名字> --find <关键句>`
   - 图片、PDF 的某一页：`python <本 skill>/scripts/fetch.py <链接> --project <项目> --name <名字> --author <出处> [--license …] [--page 3] --for l05`
   - 配乐：外接 `bgm`。
5. **查授权。** 照 `references/rights.md` 填 license，判断不了就写 `unknown`，07 会提醒用户。
6. **交付。** 把找到的填回 plan.md，再跑 `python S/engine/studioc.py check <项目> 04`。

## 找素材的规矩

- 转载的要追到原发：B站找实拍优先加 `--official --max-dur 300`，追到央视、新华社或公司官号原片；聚合站的新闻追到原发稿件。
- 数字以官方原文为准。新闻里引的数，回到统计局、央行、公司公告里核一遍，核到的出处记进 `04-assets/work/plan.md` 和 `sources.json`（只写 `04-assets/`，不直接改 `02-script/facts.md`；需同步事实表的交由 Studio C 处理）。
- 只取说明问题要用的那一段：视频先 `preview` 再截几秒，网页截那一屏。
- 只用公开、免费就能看的内容。要登录、要付费才能看的不用。
- 找不到合适的就写"没找到"，交给 05 用图形或文字演，不硬凑不相干的画面。
