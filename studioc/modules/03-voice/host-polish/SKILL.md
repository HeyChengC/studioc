---
name: host-polish
description: Studio C 03 配音里管真人口播精修的主 skill。用户自己录的口播视频（00-input/host/）会被缩短过长的停顿，逐字对齐到 02-script/script.json，交出 03-voice/host.mp4、voice.wav、words.json。口头语和重复说的句子只给建议，用户确认后才剪。用户给了真人口播，或者说"精修口播""剪掉停顿""对齐字幕"时用。
---

# 真人口播精修（host-polish）

只处理用户本人的声音，或者已经拿到本人授权的声音。

## 先要有什么

- `00-input/host/` 里的口播视频（一个机位、不切镜头），或者 `00-input/audio/` 里用户自己录的纯音频。
- `02-script/script.json`：视频或录音里实际说的话。由 02（`spoken-script/scripts/transcribe.py`）转稿并确认得来，字幕就用这一份。

## 怎么跑

```
python <本 skill>/scripts/polish.py <项目> [--max-pause 0.6] [--keep-pause 0.3] [--no-cut] [--apply-cuts] [--norm] [--re-asr]
```

1. 用 faster-whisper 逐词识别（默认开启 VAD 过滤并按音量边界吸附词起点；若 02 已经对同一原件生成 `02-script/work/asr.json`，默认直接复用，不再重复跑模型）。有显卡用显卡，没有就退回 CPU。模型名读环境变量 `WHISPER_MODEL`，默认 large-v3。
2. 超过 `--max-pause` 的停顿缩到 `--keep-pause`，开头和结尾只留一点空白。视频时画面和声音一起剪，且 `voice.wav` 直接从原件抽音不走二次 AAC 解码；接口处做 10 毫秒淡入淡出，避免爆音。`--no-cut` 表示一刀不剪（视频直接流复制不重编码）。
3. 口头语（嗯、呃……）和紧挨着说了两遍的句子，只写进 `03-voice/work/cuts.json`。Studio C 把这份清单给用户看，用户同意哪条，就把那条的 `apply` 改成 `true`，再加 `--apply-cuts` 重跑，删掉后会自动二次收拢多余空白。
4. 剪完按停顿与局部窗口把识别出的字逐字对到稿子上，并在 `words.json` 写入实测响度 `x_lufs`（需要统一到 `-16 LUFS` 可加 `--norm`）。字幕用稿子的写法，同音字识别错了不影响时刻。

## 交什么

- `03-voice/host.mp4`：精修后的口播视频（纯音频原件不出这个文件）。
- `03-voice/voice.wav`：48k，只有人声。
- `03-voice/words.json`：spec 格式。`x_polish` 字段记着剪掉了几秒、对上了几成字。

跑完再跑 `python S/engine/studioc.py check <项目> 03`。

## 要留意

- 对上的字不到八成，脚本会提示。这说明稿子和实际说的话差得多，先对照识别结果改 script.json，再重跑。
- 停顿阈值别设得太小，人说话本来要换气。默认的 0.6 秒、0.3 秒适合大多数口播。
- 依赖：faster-whisper；ffmpeg 和 ffprobe。第一次跑会下载模型，large-v3 约 3 GB。
