# 07 合规审核（`07-compliance`）

在**稿子完成（`stage: script`）**与**封面标题完成、即将发布（`stage: final`）**两个节点执行全链路自查，给出带依据与改法的结构化问题清单，并将阻断级问题通过 `back_to` 精准退回对应模块。

## 模块契约

| 项 | 说明 |
| :--- | :--- |
| **标准产出** | `07-compliance/issues.json`、`07-compliance/report.md`、`07-compliance/work/`（历史版本留档与抽帧联系表） |
| **双阶段审计** | `script` 阶段提前排雷避免渲染后返工；`final` 阶段覆盖成片画面帧/OCR、字幕、实际念的话（`words.json`）、封面标题简介与素材/配乐授权 |
| **硬拦截规则** | `final` 阶段检测到 `03-voice` 仍为临时占位音色（`x_tts.temp: true`）或存在未改完的 `block` 问题时，引擎硬拦截不允许通过 |
| **下游联动** | 可在 `issues.json` 顶层写入 `x_ai_declare` 布尔值，直接驱动 `08-publish` 勾选平台 AI 声明 |

## 已接入 Skill

| Skill | 角色 | 核心能力 | 入口文档 |
| :--- | :---: | :--- | :--- |
| **`publish-check`** | 主 | 内置 37 条法规与四平台规则（核实至 `2026-12-01`），附过期复核机制；`frames.py` 抽帧拼联系表 + 本地 OCR；`scan.py` 扫描财经/稳定币/RWA/AI 标识/素材与配乐权利线索；逐条给出证据链、`fix` 与 `back_to` | [`publish-check/SKILL.md`](publish-check/SKILL.md) |

> 合规检查仅作发布前辅助自查，不替代平台审核，也不构成法律意见。第三方致谢见 [`publish-check/NOTICE.md`](publish-check/NOTICE.md)。
