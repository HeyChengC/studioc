# CHANGELOG

## 0.4.0（2026-12-01）
- 02 写稿接入主 skill `spoken-script`：一个账号一份风格档案（`<projects_root>/_profiles/<账号>/spoken.md`）；写稿、整理用户给的稿子、按意见只改受影响的句子；`lint.py` 查表达毛病、缺念法、长句和时长；交 `script.json` 和 `facts.md`（事实和出处）
- 07 合规审核接入主 skill `publish-check`：稿子阶段和发布前各查一次，财经、AI 声明、素材权利、导流细查；发布前直接用 `03-voice/words.json`，不再识别语音；`frames.py` 抽帧拼联系表，`scan.py` 找线索；交 `issues.json` 和给人看的 `report.md`
- spec：加 `02-script/facts.md`、`07-compliance/report.md` 和 `work/`、风格档案；issues.json 的 where 加 `desc`、`asset`，block 和 warn 必须写 fix 和 back_to
- check：02 查 say 的类型、提醒待核的事实；07 查改法和退回的模块，缺 report.md 时提醒
- 第一次写稿、还没有风格档案时，跟风格、画幅一起问要不要给几篇旧稿

## 0.3.0（2026-11-27）
- 每条新片开做前一次问清：风格、画幅（都问）、时长（给了稿子、真人口播、音频就按内容估，不问；估不了才问）
- 新命令 `studio.py estimate`：按配音、口播、音频时长或稿子字数（每秒约 4.5 字）估片长；`studio.py format`：写画幅和时长

## 0.2.0（2026-11-27）
- 定清楚什么时候问用户。要问：环境缺东西（装前问）、风格（每条片都问）、每个模块用哪个 skill（只有第一次问）、选题（用户没给题目时）、稿子（出片前一定确认）、成片、封面·标题·标签、合规要改原意的、登录花钱发布删东西、实在做不下去。其余按推荐直接做，收尾列"替你定了这些"
- 每个模块确认过的选择记进 config.json 的 `choices`，新命令 `studio.py prefer`
- 新增本文件

## 0.1.0（2026-11-27）
- 总包初版：8 个模块、每条片一个项目文件夹、文件格式 spec studio/1
- studio.py：new / add / set / log / check / progress / recipe / ask / answer / doctor / version
- 文件锁（同时跑的模块不互相覆盖）、环境检查、进度页占位
