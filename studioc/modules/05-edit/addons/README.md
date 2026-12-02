# 05 剪辑出片 · 外接增强（`05-edit/addons`）

本目录存放配合 `05-edit` 风格 Skill 使用的外接增强能力（`role: "addon"`）。装了就在风格 Skill 需要该环节时自动调用，不装则由风格 Skill 按自身默认方案处理。

## 已接入外接能力

| Skill | 角色 | 做什么 | 入口 | 转换 |
| :--- | :---: | :--- | :--- | :--- |
| **`sound`** | 外接 | 真录音效（`github:vibe-motion/sound`）：从 Freesound 按下载量、评分、录音描述与 CC0/BY 许可检索下载实录拟音，自动转 48k WAV 并登记 `sources.json` | [`sound/SKILL.md`](sound/SKILL.md) | [`adapters/sound.md`](../../../adapters/sound.md) |

## 其他典型外接能力

- **专项转场 / 动效组件包**：为多套风格共享的通用镜头转场或可视化组件

接入规范见 [`references/intake.md`](../../../references/intake.md)。
