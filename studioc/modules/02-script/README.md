# 02 写稿（`02-script`）

负责产出结构化口播分句稿与事实核验表。无论从零写稿、整理用户原稿还是真人口播 ASR 转稿，都统一收敛为 `script.json`，作为后续配音、找素材、分镜和字幕的唯一文案基准。

## 模块契约

| 项 | 说明 |
| :--- | :--- |
| **标准产出** | `02-script/script.json`（必选）、`02-script/facts.md`（可选，记录事实与出处） |
| **分句约定** | 一行一句，`id` 从 `l01` 递增；`text` 供字幕展示，`say` 供配音朗读（仅在读法不同时填写） |
| **下游联动** | 完稿后先跑 `07-compliance` 稿子阶段预审，确认无误再并行进入 `03 配音` 与 `04 素材` |
| **目录规范** | 主 Skill 放本目录子文件夹；外接增强 Skill 放 [`addons/`](addons/README.md) |

## 已接入 Skill

| Skill | 角色 | 核心能力 | 入口文档 |
| :--- | :---: | :--- | :--- |
| **`spoken-script`** | 主 | 维护账号口播风格档案（`<projects_root>/_profiles/<账号>/spoken.md`）；从零写稿、整理原稿、`transcribe.py` 口播/音频 ASR 转稿、按意见只改受影响句子（保持 `id` 不变）、`lint.py` 查表达/读法/长句与时长 | [`spoken-script/SKILL.md`](spoken-script/SKILL.md) |

## 外接扩展槽位

见 [`addons/README.md`](addons/README.md)（支持去 AI 味、事实核查、开头钩子、口播流畅度等外接能力）。
