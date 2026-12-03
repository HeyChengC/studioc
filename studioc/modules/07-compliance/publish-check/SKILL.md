---
name: publish-check
description: Studio C 07 合规审核的主 skill，做发布前自查。稿子写完查一次（stage script），封面标题做完再整体查一次（stage final）。覆盖稿子、字幕、实际念的话、画面里的字、封面标题标签和素材授权，对照法规和抖音、小红书、B站、视频号的规则，找出可能违规或被限流的地方，给出真正合规的改法。交 07-compliance/issues.json 和 report.md。Studio C 走到 07，或者用户说"发之前查一下""能不能过审""有没有违规"时用。
---

# 发布前自查（publish-check）

找出可能违反法规和平台规则的地方，给出真正合规的改法。它不保证能过审，不替平台下结论，也不报概率。

在 Studio C 里跑时不直接问用户，要问的用 `python S/engine/studioc.py ask <项目> 07 "<问题>"` 记下来。只写 `07-compliance/`。

## 两个阶段

| 阶段 | 什么时候 | 读什么 |
|---|---|---|
| script | 02 写完、出片前 | `02-script/script.json`、`02-script/facts.md`、`01-topic/topic.md` |
| final | 06 做完、发布前 | `05-edit/film.mp4` 和 `shots.md`；`03-voice/words.json`（实际念的话和时刻，不用再识别语音）；`02-script/script.json`（字幕）；`04-assets/sources.json`（素材授权，`src_url` 是 `generated` 的是 AI 生成）；`06-cover/meta.json`（封面、标题、标签、各平台文案） |

平台从 `project.json` 的 `platforms` 取（兼容旧 `recipe["08-publish"]` 平台列表）。取不到就按抖音、小红书、B站、视频号四个查，在报告里写明。场景默认普通投稿；有商业合作、带货、课程、投放的，按场景加查。

## 步骤

1. **看规则日期。** 读 `references/sources.md`。今天过了复核日期的条目，能联网就去官方原文核一遍再用；不能联网就照用，但相关问题标"需复核"。
2. **找线索。** 跑 `python <本 skill>/scripts/scan.py <项目> --stage script|final`，写出 `07-compliance/work/candidates.json`（含 `facts.md` 待核项与字幕/配音差异）。final 阶段先跑 `python <本 skill>/scripts/frames.py <项目>`：它抽帧（默认 960px 宽）拼联系表，本机有 OCR/OpenCV 就顺手读出画面里的字与二维码，给 scan.py 用。
3. **通读全部材料。** 线索只是线索，没被扫到不等于没问题。final 阶段逐张看联系表：画面里的字、二维码、网址、人脸、品牌、角标和水印。小字看不清，就回原片那一秒放大看。
4. **逐条判断。** 照 `references/checklist.md`，每条都走完这条链：在哪 → 原文 → 实际意思和目的 → 哪个平台、什么场景 → 依据（规则编号、来源）和适用条件 → 有没有例外 → 结论 → 改法。走不完的，结论就是"需复核"。
5. **分两层说。**
   - 平台机器可能怎么识别：外链、联系方式、二维码、广告结构、受限主题词。只能写"可能触发机器审核"。
   - 内容本身有没有问题：虚假承诺、违规荐股、没声明 AI、侵权、隐私、导流。要写清是怎么出问题的。
6. **写产出**（见下），再跑 `python S/engine/studioc.py check <项目> 07`。

## 产出

覆盖前，把上一份 `issues.json` 存成 `07-compliance/work/issues_<stage>_<n>.json`。

`07-compliance/issues.json`（格式见 Studio C 的 spec.md），每条写：
- `where`：script / subtitle / frame / cover / title / tag / audio / desc / asset
- `ref`：句子 id、秒数或文件名；成片里的问题另写 `x_at`（第几秒）
- `level`：block 是确定会发不出去的明确风险；warn 是可能限流、要复核、或者要用户定的；info 是提醒和"未检查"
- `x_kind`：明确风险 / 需复核 / 按用户要求 / 提醒 / 未检查
- `why`、`x_basis`（规则编号和来源链接）、`fix`、`back_to`

back_to 怎么对：稿子的字 → 02-script；字幕时刻 → 03-voice；画面里的字和画面 → 05-edit；封面、标题、标签、发布文案 → 06-cover；素材授权 → 04-assets。

`07-compliance/report.md` 是给用户看的：
1. 一句话结论，加上最先要改的一两处。
2. 逐条写原文、在哪、为什么、怎么改，block 在前。
3. 发布时要做的事，比如在发布页勾选 AI 生成声明。
4. 查了哪些、没查哪些（没给的封面、主页、评论区，识别不出的小字），规则核实到哪天。

## 改法的底线

- 改法要么真正去掉风险，要么补上真实的说明：出处、日期、合作关系、AI 声明。
- 不给任何绕审核的办法：谐音、拆字、变体字、藏联系方式、评论区暗号、删别人的水印。用户这么要求，只告诉正规做法。
- 不编平台的处罚理由，不报通过率，不说"保证能过"。
- 强观点、口语、情绪照留。说不清改了能降低什么风险的，不提改法。
- 个人偏好和平台规则分开写。不确定的写"需复核"，不硬下结论。

## 来源

检查思路参考了 xilo-guoshen（MIT），见 `NOTICE.md`。
