# 02 写稿（`02-script`）

负责产出分句口播稿和事实出处表。从零写稿、整理用户原稿，或者真人口播 ASR 转稿，都统一交出 `script.json`，后面的配音、找素材、分镜和字幕都以它为准。

## 产出和规矩

| 项 | 说明 |
| :--- | :--- |
| **产出** | `02-script/script.json`（必交）、`02-script/facts.md`（可选，记事实和出处） |
| **分句写法** | 一行一句，`id` 从 `l01` 起；`text` 给字幕用，`say` 给配音念（读法不同才写） |
| **下一步** | 稿子写完先过 `07-compliance` 稿子阶段检查，确认后再并行跑 `03 配音` 和 `04 素材` |
| **目录规范** | 主 skill 放本目录子文件夹；外接 skill 放 [`addons/`](addons/README.md) |

## 已接入 Skill

| Skill | 角色 | 做什么 | 入口 |
| :--- | :---: | :--- | :--- |
| **`spoken-script`** | 主 | 维护账号口播风格档案（`<projects_root>/_profiles/<账号>/spoken.md`）；从零写稿、整理原稿、`transcribe.py` 口播/音频转稿、按意见只改受影响的句子（`id` 不变）、`lint.py` 查表达毛病和长句 | [`spoken-script/SKILL.md`](spoken-script/SKILL.md) |

## 外接增强

见 [`addons/README.md`](addons/README.md)（去 AI 味、事实核查、开头、口播流畅度等）。
