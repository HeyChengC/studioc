# 03 配音与口播精修（`03-voice`）

把确认过的 `02-script/script.json` 做成 48k 纯人声和**逐字时间轴**。可以和 `04-assets` 同时跑（通过 `.lock` 文件锁排队，不会互相覆盖）。

## 产出和规矩

| 项 | 说明 |
| :--- | :--- |
| **产出** | `03-voice/voice.wav`（48k 纯人声）、**`03-voice/words.json` ★（定死的交接：逐字时间轴）**、`[03-voice/host.mp4]`（真人口播精修时输出） |
| **声音规矩** | **只用用户本人的声音，或拿到本人书面授权的声音**；用了 AI 配音（含本人复刻音色）会写进 `x_tts`，由 `07/08` 联动勾平台 AI 声明 |
| **占位拦截** | `voicetemp` 会标 `x_tts.temp: true`，不让记成默认配音，在 `07(final)` 和 `08` 会直接拦住 |

## 已接入 Skill

| Skill | 角色 | 适用场景 | 怎么做 | 入口 |
| :--- | :---: | :--- | :--- | :--- |
| **`voicehost`** | 主 | 真人口播视频 / 纯录音 | 复用 02 的 `asr.json`，缩短过长停顿并做 10ms 淡入淡出防爆音；口头语和重复句只写进 `cuts.json` 给建议，用户同意才剪 | [`voicehost/SKILL.md`](voicehost/SKILL.md) |
| **`voiceapi`** | 主 | 正式 AI 配音（豆包） | v2.0：用本人音色（须登记进 `own_voices`）；默认整篇一次合成、整条识别逐字对齐，可指定句后停顿或只剪静音收紧；密钥放仓库外本机配置（`--init` / `--check`）；不加 `--yes` 只报段数和字数（退出码 2），问过再调；只重做改过的段 | [`voiceapi/SKILL.md`](voiceapi/SKILL.md) |
| **`voicetemp`** | 主 | 前期先排画面时间线 | 用 `edge-tts` 快速出占位音和时间轴；**不能当成片交出去**，发布前必须换成 `voiceapi` 或 `voicehost` | [`voicetemp/SKILL.md`](voicetemp/SKILL.md) |
