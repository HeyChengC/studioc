# 声音与混音（05-edit 职责）

> 边界说明：写稿归 `02-script`，配音、真人口播精修与逐字时间轴 `03-voice/words.json` 归 `03-voice`，寻找与授权登记 BGM 归 `04-assets/addons/mediabgm`。**05-edit 只负责音效合成、配乐让路与多轨混音定型到 -14 LUFS。**
> **声音授权底线**：正式配音只用用户本人的声音，或者拿到本人授权的声音。如果 `03-voice/words.json` 标记了 `x_tts.temp: true`，05 可先出预览片，但正式交片与发布前必须退回 `03-voice` 换成正式配音再重渲。

## 人声与原声总线

- `scripts/mix.py <项目>` 自动读取 `03-voice/words.json`：
  - 优先使用 `03-voice/voice.wav`（48k 干净人声，带口播视频时自动加 `highpass=f=70` 去低频喷麦）；
  - 若仅有 `03-voice/host.mp4` 而无单独 wav，则直接取 `host.mp4` 原声轨。
- 原声插段（`timeline.json` 的 `inserts`）会先单独抽成 48k wav，与主配音/口播汇入同一条人声总线，这样配乐侧链会自动给原声让路。
- 原声和主配音的响度差应控制在 2 dB 以内（用 `python scripts/mix.py <项目> --check` 复核）。若发现片头静音超过 0.5 秒、口播卡字或剪口断电，写进 `05-edit/review.json`（`back_to: "03-voice"` 或 `"04-assets"`）。

## 音效口味与克制原则

音效只跟画面里的动作走，一个动作一声，同一时刻只留一个。短片保持约 **25–32 个/分钟** 以内，不堆砌：

| 动作 | 推荐音效 | 峰值参考（`peak`） |
|---|---|---|
| 缩进窗、长回全屏、推满屏、横推换人、倒成桌面 | `whoosh_soft.wav`（软风声） | `-17` 到 `-21 dB` |
| 身后换世界、巨字长出来 | `whoosh_up.wav` + `impact_low.wav` | `-16` / `-13 dB` |
| 决定性的大数字落定、累加滚数停住、片名落地 | `impact_low.wav`（低沉撞击） | `-12` 到 `-15 dB` |
| 东西挂上墙、卡片亮起、荧光笔刷过 | `tick_soft.wav`（极轻的「嗒」） | `-24` 到 `-26 dB` |

- **不用**：金币、收银机、筹码这类卡通化「钱」音效；紧张滴答乐和放映机声（容易显得怪）。
- 零版权基础音效直接本地合成到 `05-edit/work/sfx/`：
  ```bash
  python scripts/sfx_synth.py <项目>
  ```
- 若项目挂了 `05-edit/addons/sound` 外接 skill，可用真实录制的音效放进 `05-edit/work/sfx/` 并在 `sfx.json` 引用。

## 配乐（BGM）与侧链让路

- 配乐文件来自 `04-assets/audio/`（由 `04-assets/addons/mediabgm` 下载、登记授权与署名并裁好长度），在 `05-edit/work/sfx.json` 的 `bed.file` 直接写相对项目根目录的路径（如 `"04-assets/audio/explain_fit.wav"`）。
- `mix.py` 默认把配乐压在人声下面（`gain` 一般 `-15` 到 `-18 dB`），并用 `sidechaincompress` 在人声出现时自动压低配乐、片名期间抬高（`lift_title`）。
- 若不需要配乐（纯干声或计划到平台 App 内加官方曲库），把 `sfx.json` 的 `"bed"` 设为 `null`。

## 混音与响度核验

```bash
python scripts/mix.py <项目> --check
```

- `mix.py` 采用 **两遍 EBU R128 loudnorm**（目标 `I=-14 LUFS`，真峰值 `TP=-1.5 dBTP`，`LRA=11`），稳定满足 Studio C 统一底线（`-14 ± 1 LUFS`，真峰值 `≤ -1.0 dBFS`）。
- 按峰值归一每个音效（`sfx.json` 里的 `peak` 字段），不靠盲猜增益。
- 混完看 `--check` 输出的整条响度、开头 2 秒、中段人声和原声插段数值；交片时提醒用户亲耳听一遍人声与配乐比例、原声剪口。
