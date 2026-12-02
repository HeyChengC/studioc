# 03 配音与口播精修（`03-voice`）

将确认后的 `02-script/script.json` 转化为 48k 纯人声轨与**逐字时间轴**。可与 `04-assets` 并行执行（经引擎 `.lock` 文件锁安全排队）。

## 模块契约

| 项 | 说明 |
| :--- | :--- |
| **标准产出** | `03-voice/voice.wav`（48k 纯人声）、**`03-voice/words.json` ★（硬契约：逐字时间轴）**、`[03-voice/host.mp4]`（真人口播精修时输出） |
| **版权铁律** | **只使用创作者本人声音或已获明确书面授权的声音**；使用 AI 配音（含本人复刻音色）时自动通过 `x_tts` 联动 `07/08` 勾选平台 AI 声明 |
| **占位拦截** | `temp-voice` 写入 `x_tts.temp: true`，禁止设为默认配音，并在 `07(final)` 与 `08` 阶段硬拦截 |

## 已接入 Skill

| Skill | 角色 | 适用场景 | 关键机制 | 入口文档 |
| :--- | :---: | :--- | :--- | :--- |
| **`host-polish`** | 主 | 真人口播视频 / 纯录音 | 复用 02 的 `asr.json`，缩过长停顿并做 10ms 淡入淡出防爆音；口头语与重复句只写入 `cuts.json` 建议，确认后才剪 | [`host-polish/SKILL.md`](host-polish/SKILL.md) |
| **`api-voice`** | 主 | 正式 AI 配音（火山豆包） | 需用户本人音色；不加 `--yes` 仅试算句数与字数（退出码 2），确认后再调；支持接口原生逐字时间轴或 Whisper 对齐；增量缓存省额度 | [`api-voice/SKILL.md`](api-voice/SKILL.md) |
| **`temp-voice`** | 主 | 前期排画面时间线 | 基于 `edge-tts` 快速出占位音与时间轴；**不可用于交片或发布**，终审前必须替换为 `api-voice` 或 `host-polish` | [`temp-voice/SKILL.md`](temp-voice/SKILL.md) |
