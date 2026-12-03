---
name: temp-voice
description: Studio C 03 配音的临时配音 skill。用 edge-tts 自带的通用音色，把 02-script/script.json 念成 03-voice/voice.wav，同时给出逐字时间 words.json，让后面的画面先照着排；交片前换成正式配音。用户说"先出个临时音""先排时间线""先用 AI 配音顶着"时用。
---

# 临时配音（temp-voice）

用 edge-tts 自带的通用音色出一版配音，只用来排画面的时间。交片前换成正式配音：用户本人录的口播走 host-polish，用户本人的音色走 api-voice。换完会重新生成 words.json；画面是挂在字上的，时间会跟着走。

## 怎么跑

```
python <本 skill>/scripts/temp_voice.py <项目> [--voice zh-CN-YunxiNeural] [--rate +0%] [--gap 0.3] [--proxy URL] [--no-norm] [--redo]
```

- 有 say 就念 say，没有就念 text。字幕和逐字时间按 text 写；念法和写法不一样的（7% 和"百分之七"），脚本会自动对上。
- 句间停顿默认 0.3 秒，单句可以写 `x_gap`。音色和语速可以在 script.json 里写 `x_voice`、`x_rate`，整篇写或单句写都行。
- 句边界自动做 8ms 微淡入淡出防爆音；最终 `voice.wav` 默认规范到 `-16 LUFS / -1.5 dBTP` 并把实测响度写进 `words.json` 的 `x_lufs`（不做规范化加 `--no-norm`）。
- 合成过、文字也没变的句子不重做；加 `--redo` 全部重做。
- 要联网。国内一般能直连，连不上就加 `--proxy`。服务偶尔不回音频，脚本会等一会儿再试。
- 中间文件放在 `03-voice/work/temp/`。

## 交什么

- `03-voice/voice.wav`：48k 单声道，只有人声。
- `03-voice/words.json`：spec 格式，另加 `x_tts` 字段，标明这是临时配音。

跑完再跑 `python S/engine/studioc.py check <项目> 03`。

## 规矩

- 这是占位配音，不能当成片的声音交出去。如果成片最后用的就是 AI 配音，要按平台要求声明，07 会查。
- 依赖 edge-tts 7.3 以上（`pip install -U edge-tts`），版本太旧会被服务器拒绝。
