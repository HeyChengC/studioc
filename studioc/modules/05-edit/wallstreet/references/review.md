# 审片与交付前自检（对齐 `S/references/review.md`）

Studio C 的 05 剪辑出片统一跑完审片才算完成：先过技术底线，再按本风格审美标准看图，最后把结果写入 `05-edit/review.json`。

> 硬约束：严禁弹窗、严禁自动打开文件夹或播放器（不用 `explorer`、`start`、`webbrowser.open`）。看图全部通过工具读取本地 JPG/PNG，宽度控制在 1000px 以内，每次最多看 3 张。

## 一、自动技术底线（必跑）

1. **镜头表与导演表自检**：
   ```bash
   node scripts/render.mjs <项目> --check
   ```
   - 报错必须改；每条提醒都要改掉，或在 `review.json` 说明为什么保留。
   - 确认与 `05-edit/shots.md` 一镜对一镜，时间差在 0.15 秒以内。
2. **每镜三帧联系表**：
   ```bash
   node scripts/render.mjs <项目> --sheet
   ```
   查看 `05-edit/work/out/sheet.png`：
   - 第一镜「开头」格和 `--stills 0` 是否有内容（R21，会被截成封面）；
   - 每镜主角是否亮着、镜头有没有对准它（R3）；
   - 字是否截断、重叠，有没有压到字幕带（横屏 y ≥ 900；竖屏下沿与底条，R19）；
   - 有没有黑屏、空框、404 或占位图（R8）。
3. **成片底线自检 + 写 `review.json`**：
   ```bash
   python scripts/check.py <项目> --write-review [--motion]
   python S/engine/studioc.py check <项目> 05 --deep
   ```
   - 自动核对：`05-edit/shots.md` 七栏与衔接、`05-edit/film.mp4` 音视频流、画幅匹配 `project.json`、时长匹配 `words.json`、响度在 `-14 ± 1 LUFS`、真峰值 `≤ -1.0 dBFS`、无异常 `>0.5s` 黑屏（深色织物底触发告警时看联系表复核）。
   - 自动生成 `05-edit/work/sheet.jpg`（宽 ≤ 988px），覆盖旧 `review.json` 前自动归档到 `05-edit/work/review_<n>.json`。

## 二、本风格审美复核（看 `work/sheet.jpg` 与关键静帧）

### 通用检查（横竖屏都查）
- **静音测试**：关掉声音看每镜，陌生人说得出这是谁、在干什么吗（R37）？
- **承接**：每一镜接住了上一镜的什么（R4）？
- **停留**：实拍停够 ≥ 1.5 秒、原文刷黄后停够 ≥ 1 秒了吗（R23）？
- **事实核查**：屏上每个数字、人名、引语是否都来自 `02-script/script.json` 与 `facts.md`「已核」行（R29）？
- **动作连续帧**：对关键转场、抠像入场、竖屏道具动作跑连续帧查穿帮：
  ```bash
  python scripts/strip.py <项目>/05-edit/film.mp4 <起秒> <止秒> 8 <项目>/05-edit/work/strip_01.jpg
  ```
  查：抠像前几帧是否露出别人、有无拖着椅背/麦架、横推交界有没有黑边、推近是否糊成一片。

### 横屏 16:9 专项
- **画风对照**：底是不是同一张细斜纹深蓝织物（R9）？酒红底是否 ≤ 1 段（R10）？颜色光是否只在 `person` 身后（R11）？有没有满屏 3D 或浮尘（R12）？真素材镜头是否 ≥ 40%（R7）？
- **镜头运动量化**：跑 `python scripts/motion_check.py <项目>`（B-roll 参考区间见 `references/motion.md`），标 `✗` 的查是否整屏定死超过 2 秒或全平面平推。
- **横屏真人口播**：窗口有没有在短于 3 秒的片段里频繁跳动（`presenter.md` 要求在段落门上换，30 秒内 ≤ 4–5 次）？

### 竖屏 9:16（vpro）专项
- **五项并排对照**：和 `examples/nvda-vertical/frames.jpg`（或 `frames_nohost.jpg`）对照五样：
  1. **亮度**：口播画面保持亮，不压黑（V2）；
  2. **颜色**：一个取自画面的主强调色 + 三个低饱和伴色，不混杂荧光/警戒带/漫画描边（V1）；
  3. **大小**：大字与道具做大、敢出框（V2）；
  4. **道具真假**：真实抠图或高质量透明素材，不用代码画剪贴画（V5）；
  5. **落定后不动**：停住后一个像素不动（V4）。
- 确认全片恰好 1 镜 `hero:true`（V3），字幕单行不折行压画面（V6）。

## 三、写回 `05-edit/review.json` 与退回规则

发现任何风格问题，补进 `05-edit/review.json` 的 `issues`（并把 `pass` 改为 `false`），每条必须写清 `at`（第几秒）、`what`（哪里不对）、`fix`（怎么改）、`back_to`：
- 字幕错字、事实待核 → `back_to: "02-script"`
- 开口晚于 0.5 秒、口播卡顿、仍是临时占位配音 → `back_to: "03-voice"`
- 缺真素材、留了占位图、新闻截图不清或无授权 → `back_to: "04-assets"`
- 分镜、版式、动效、混音、响度、画幅问题 → `back_to: "05-edit"`

退回 `05-edit` 的只改受影响的镜头并重渲；最多三轮，仍未过就交给 Studio C 总包向用户说明卡在哪。
