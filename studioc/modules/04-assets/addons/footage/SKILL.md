---
name: footage
description: Studio C 04 素材的外接 skill：实拍视频。搜 B站（国内直连）或 YouTube，只下要用的那一小段，出带时间码的联系表，找镜头切点，按原片帧率抽帧，查原声剪口的响度；每下一段都自动登记进 04-assets/sources.json。主 skill 要用新闻画面、发布会、官方视频时调用它。
---

# 实拍素材（footage）

给财经、科技解读找公开的新闻视频和官方视频片段。用法是新闻评论里的适当引用：只取说明问题要用的那几秒，标明出处。

## 规矩

- 只下公开、免费就能看的视频。会员、付费、要登录才能看的不下。
- 只下要用的那一段，不整片搬运。
- 来源优先找官方：央视新闻、新华社、公司官方号、发布会原片。转载号的片子出处要追到原发方。
- 每段都登记进 sources.json，授权写 `unknown`。07 会提醒，用不用由用户决定。

## 命令

```
python <本 skill>/scripts/footage.py search "<关键词>" [--site bili|yt] [-n 8]
python <本 skill>/scripts/footage.py get <链接> --project <项目> [--from 秒 --to 秒] [--audio] [--name 名字] [--for l03,l04]
python <本 skill>/scripts/footage.py sheet <视频> [--from 0 --to 60] [--step 2]
python <本 skill>/scripts/footage.py scenes <视频> [--from 0 --to 60]
python <本 skill>/scripts/footage.py extract <视频> <起秒> <时长> <输出文件夹>
python <本 skill>/scripts/footage.py wave <音频或视频> <起秒> <止秒>
```

- **search**：默认搜 B站，国内直连，走 B站网页用的公开搜索接口。`--site yt` 搜 YouTube，要能访问外网。每行输出：链接、时长、上传者、标题。
- **get**：下到 `04-assets/video/`，`--audio` 时下到 `04-assets/audio/`，默认 720p。`--for` 写这段给稿子哪几句用。
- **sheet**：先看联系表再定入点，不要凭标题猜。
- **scenes**：入点和出点要落在同一个镜头里。出点别压在切点上，否则最后一帧会露出下一个镜头。
- **extract**：按原片帧率抽帧。24 帧的片子硬抽成 30 帧，人一动就卡。
- **wave**：截原声前看一下：开口前留 0.05 秒，句尾等最后一个字的能量落下去。数字静音（-75 dB 以下）截进去听着像断电。

## 依赖

yt-dlp（过期会被拒，先 `pip install -U yt-dlp`）、ffmpeg、ffprobe。
