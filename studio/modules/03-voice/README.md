# 03 配音

- 产出：voice.wav、words.json（真人口播加 host.mp4）（格式见 references/spec.md）
- 主 skill 放在这个文件夹里，一个 skill 一个子文件夹。例：AI 配音（一种音色一个）、真人口播精修、基础修饰

已接：
- `temp-voice`（主）：临时配音，edge-tts 通用音色，给画面排时间用，交片前换正式配音
- `host-polish`（主）：真人口播精修，缩短停顿、逐字对齐；口头语和重复只给建议，确认后才剪
