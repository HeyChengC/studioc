# 07 合规审核（`07-compliance`）

查两次：**稿子写完先查一次（`stage: script`）**，省得渲完才返工；**封面标题做完、发布前再整体查一次（`stage: final`）**。查出 `block` 问题按 `back_to` 退回负责的模块去改。

## 产出和规矩

| 项 | 说明 |
| :--- | :--- |
| **产出** | `07-compliance/issues.json`、`07-compliance/report.md`、`07-compliance/work/`（历史存档与抽帧联系表） |
| **查什么** | `script` 查稿子和待核事实；`final` 查成片画面帧/OCR、字幕、实际念的话（`words.json`）、封面标题简介、素材与配乐授权 |
| **拦截条件** | `final` 阶段发现 `03-voice` 还是临时占位配音（`x_tts.temp: true`）或还有未改完的 `block`，`check` 直接不通过 |
| **给 08 用** | 可在 `issues.json` 顶层写 `x_ai_declare`（`true` / `false`），`08` 直接照它勾 AI 声明 |

## 已接入 Skill

| Skill | 角色 | 做什么 | 入口 |
| :--- | :---: | :--- | :--- |
| **`publish-check`** | 主 | 37 条法规和四平台规则（核实至 `2026-12-01`，过期提醒重核）；`frames.py` 抽帧拼联系表 + 本地 OCR；`scan.py` 扫财经、稳定币/RWA、AI 声明、素材与配乐授权线索；每条给依据、`fix` 和 `back_to` | [`publish-check/SKILL.md`](publish-check/SKILL.md) |

> 检查只作发布前自查，不保证过审，也不代替法律意见。第三方致谢见 [`publish-check/NOTICE.md`](publish-check/NOTICE.md)。
