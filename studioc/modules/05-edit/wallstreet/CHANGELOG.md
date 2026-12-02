# 更新记录

- v2.7.1（Studio C `05-edit` 原生迁入，2026-12-02）：
  - 拆改迁入 Studio C `modules/05-edit/wallstreet`（`name: wallstreet`，展示名 `Studio C · Wallstreet`），职责严格限定为 `05-edit` 剪辑出片；
  - 新增 `scripts/studioc_io.mjs`、`scripts/studioc_io.py`、`scripts/extract_clips.py`、`scripts/check.py`，改造 `new_film.mjs`、`render.mjs`、`mix.py`、`sfx_synth.py`、`motion_check.py`、`film_base.js`，直接读取 `project.json`、`02-script/script.json`、`03-voice/words.json`（兼容 `[字, 起, 止]` 三元组）、`03-voice/host.mp4`、`04-assets/sources.json` 及 `04-assets/news/news.json`，直接交付 `05-edit/shots.md`、`05-edit/film.mp4`、`05-edit/review.json`，无需外部 adapter；
  - 删去与 Studio C `03-voice` / `04-assets` 重复的 `temp_voice.py`、`host_timeline.py`、`timeline_stub.mjs`、`footage.py`、`snap_news.mjs`、`gen_prop.sh` 及本机私有配置 `local.json`；
  - `render.mjs` 强制 headless 渲染并只读挂载 `/04-assets/` 与 `/03-voice/`；`mix.py` 升级两遍 EBU R128 loudnorm 精准达标 -14 LUFS；`references/rules.md` 全量编号 R1–R43 与竖屏 V1–V6。
- v2.7.1（2026-11-20）：讲故事的镜头也用一点伴色（`vp-voices` 每个人的徽章一圈自己的颜色，`vp-paper` 的标签用杏橙）；竖屏样片对比展示真人口播与无人出镜双版。
- v2.7（2026-11-20）：vpro 图形组件加立体感与质感（透视斜台面、两层厚度、顶边高光、斜向反光、长方体柱子、鼓面徽章/圆环），配色升级为主色加三伴色（青绿、杏橙、天蓝，按主色自动配、低饱和）。
- v2.6（2026-11-20）：竖屏版加精装组件 `vpro`（20 个 `vp-*` 组件 + 4 种会动的道具 `obj`/`pour`/`hammer`/`bills` + `pick_accent.py` 取主强调色 + 有无口播同一份镜头表）。
- v2.5（2026-11-14）：竖屏版加导演层（一句话、最重一镜 `hero:true`、轻重三档、呼吸、配图清单）与 `--check` 导演自检。
- v2.4（2026-11-14）：竖屏版质感重构（黑底图标底纹 + 白纸卡 + 立体厚字 + 右上角圆头像）。
- v2.3（2026-11-14）：新增 9:16 竖屏版（1080×1920，29 个 `v-*` 场景）。
- v2.1（2026-10-31）：`--check` 补漏（参数名错拼纠正、占位图计数、报错大白话）。
- v2.0（2026-10-31）：新增模板档 `kit/`（31+ 场景、镜头表、`--check`、`--sheet`）与 `references/rules.md`。
