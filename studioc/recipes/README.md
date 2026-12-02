# 配方库（`recipes/`）

把一条跑顺的成片所使用的目标（`goal`）、画幅（`format`）和 8 个模块的 Skill 组合沉淀为可复用的 JSON 配方，下次做同类型视频一句话直接复用，也可以分享给团队成员。

## 怎么保存和复用

**保存配方**（对总包说「存成配方」，或手动运行）：

```bash
python engine/studioc.py recipe <项目目录> "<配方名>"
```

**复用配方**：对总包说 `用「<配方名>」配方做一条新片，题目是……`。总包会读取 `recipes/<配方名>.json` 作为默认组合，仅在配方中的 Skill 缺失或本次输入文件类型不同时给出简短说明。

配方 JSON 格式见 [`references/spec.md`](../references/spec.md) 的 `recipes/<配方名>.json` 一节。
