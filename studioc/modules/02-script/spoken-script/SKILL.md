---
name: spoken-script
description: Studio C 02 写稿的主 skill。按账号的风格档案写短视频口播稿；把用户给的稿子整理成 script.json；按修改意见只改受影响的句子。交 02-script/script.json 和 facts.md。Studio C 走到 02，或者用户说"写稿""改稿""把这篇改成口播"时用。
---

# 口播稿（spoken-script）

在 Studio C 里跑时不直接问用户。要问的用 `python S/engine/studioc.py ask <项目> 02 "<问题>"` 记下来，由 Studio C 攒着一起问。S 是 studioc 文件夹。

## 先看手里有什么

| 情况 | 做什么 |
|---|---|
| 只有题目或材料（`01-topic/topic.md`、`00-input/other/`） | 写稿 |
| 用户给了稿子（`00-input/script/`） | 整理：不改原意，只改错别字和断句，列出改了哪里 |
| 用户给了真人口播或录好的音频（`00-input/host/`、`00-input/audio/`） | 口播转稿：先跑 `python <本 skill>/scripts/transcribe.py <项目>`（只处理用户本人或拿到授权的声音），把识别结果校对错别字和断句、不改原意，列出改了哪些字后交 `script.json` |
| 用户对上一版提了意见 | 只改受影响的句子，其余原样，id 不变 |

再读三样：
1. `project.json`：画幅、目标时长、选中的 05 风格。
2. 风格 skill 对文案的要求：在 `registry.json` 里找到它的路径，读它 SKILL.md 里讲文案和配音的部分（比如要口语、数字写读法、插原声前先写一句铺垫）。
3. 风格档案 `<projects_root>/_profiles/<账号>/spoken.md`。projects_root 看 Studio C 的 config.json，没设就是当前目录下的 `studioc-projects/`；账号没指定就是 `default`。没有档案就按风格 skill 推荐的写法。建档和更新见 `references/profile.md`。

## 写稿

1. 先用一句话写清：这条片让谁知道什么。写不出来，就是题目还没想清楚，回去看 topic.md。
2. 列手里的真材料：数字、事件、原话、出处。缺关键事实先查；查不到的，换成能证实的说法，或者在 facts.md 标"待核"。不编经历、收入、实测结果和数据。
3. 开头直接给最有冲击的具体信息或问题。开头许下的，正文要兑现。
4. 一句只说一件事。跟着画面往下走，观众正看着的东西不用再念一遍。
5. 收尾落在观众能带走的一句话上，不喊口号。
6. 时长按每秒约 4.5 个字算。有目标时长就照它控字数，超了先删重复和铺垫。

## 交什么

`02-script/script.json`（格式见 Studio C 的 `references/spec.md`）：
- 一行一句，id 从 l01 起。text 是字幕写法；念法不一样时写 say，常见的是数字、百分号、英文缩写、单位、年份。
- 画面提示这类不念的内容不放进 text，写在这一行的 `x_note` 里。
- 风格 skill 要的额外字段（比如停顿、原声插段），照它的写法加，字段名前面加 `x_`。

`02-script/facts.md`：每个数字、引用、事件一行，写说法、出处链接、日期、已核或待核；最后一行写预计时长。

## 交稿前

1. 通读一遍，用 `references/expression.md` 的四个问题改。
2. 跑 `python <本 skill>/scripts/lint.py <项目>/02-script/script.json --project <项目>`，逐条看：是毛病就改；档案里写明是这个账号风格的，就留着。
3. 从头念一遍，念着拗口的地方改掉。
4. 跑 `python S/engine/studioc.py check <项目> 02`，过了再 log、set done。

Studio C 给用户确认稿子时，会给看全文、改了哪些、哪些事实待核。用户改过的地方，按 `references/profile.md` 记进档案。

## 边界

- 表达规矩管的是好懂、像人说话。它不是用来躲 AI 检测的，也不是为了隐瞒用了 AI。稿子是 AI 写的，按平台要求声明，07 会查。
- 事实不为风格让步。用户确认过的风格可以覆盖表达规矩。
- 只写 `02-script/` 和风格档案。
