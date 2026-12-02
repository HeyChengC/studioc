# 配方（`recipes/`）

把一条跑顺的片子用过的目标（`goal`）、画幅（`format`）和 8 个模块的 skill 组合存成一份 JSON 配方。下次做同类型片子一句话直接套，也可以发给别人用。

## 怎么存、怎么用

**存成配方**（对总包说「存成配方」，或手动跑）：

```bash
python engine/studioc.py recipe <项目目录> "<配方名>"
```

**用配方**：对总包说「用 `<配方名>` 配方做一条新片，题目是……」。总包会读 `recipes/<配方名>.json` 当默认选择，只列出和配方不一样的地方（比如哪个 skill 没装，或者这次给的材料不同要跳过的模块不同）。

JSON 格式见 [`references/spec.md`](../references/spec.md) 的 `recipes/<配方名>.json` 一节。
