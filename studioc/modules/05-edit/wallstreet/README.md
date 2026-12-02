# Studio C · Wallstreet（05-edit 原生风格 skill）

华尔街式财经/科技深度解读短片风格，作为 Studio C `05-edit` 剪辑出片模块的原生主风格 skill 接入（`name: wallstreet`，无需外部 adapter）。

- **双画幅**：16:9 横屏（1920×1080，33 个场景模板 + 真人口播层 + 手写档）与 9:16 竖屏（1080×1920，20 个精装 `vp-*` 组件 + 4 种真图道具 + 29 个 `v-*` 场景）。
- **双模式**：按项目有无 `03-voice/host.mp4` 自动切 **真人口播模式** 或 **无人动效包装模式**。
- **原生接 Studio C 标准文件**：直接读取 `project.json`、`02-script/script.json`、`02-script/facts.md`、`03-voice/words.json`、`[03-voice/host.mp4]`、`04-assets/sources.json`；中间文件全部收敛在 `05-edit/work/`；交付 `05-edit/shots.md`、`05-edit/film.mp4`、`05-edit/review.json`。

## 样例预览

- 横屏真人口播：`examples/gold-rates/`（《打仗了，黄金为什么反而跌》）
- 横屏无人动效：`examples/ai-burn-money/`（《AI 到底有多烧钱》）、`examples/google-apple-20b/`（《谷歌给苹果的两百亿》）
- 竖屏真人口播 & 无人同表对比：`examples/nvda-vertical/`（《英伟达拒绝老黄回归》）、`examples/gold-rates-vertical/`
- 竖屏图形组件画廊：`examples/vpro-gallery/gallery12.jpg`

> 声音与版权声明：所有正式项目的配音与口播仅使用用户本人或取得本人授权的声音。代码与文档采用 MIT 协议（见 [LICENSE](LICENSE)）；样例中的第三方新闻截图、人物照片与实拍为评论解读引用，不在 MIT 授权范围内，正式片所有素材须在 `04-assets/sources.json` 登记出处与授权。

## 依赖安装

由 Studio C 统一通过 `python S/engine/studioc.py doctor` 检查与安装；也可在本目录手动安装：

```bash
pip install -r requirements.txt
npm install
npx playwright install chromium
```

另外需安装 `ffmpeg` 与 `ffprobe` 并加入 `PATH`。

字体需自行下载商业免费字体（`Bebas Neue`、`阿里妈妈数黑体`、`MiSans`、`Montserrat`，文件名见 `kit/kit.css`），放入系统字体目录、本目录 `fonts/`，或在 `studioc/config.json` 的 `font_dirs` 中配置目录（也可设环境变量 `WALLSTREET_FONTS_DIR`）。

## 常用命令（直接传 Studio C 项目目录）

```bash
node scripts/new_film.mjs <项目>                  # 初始化/同步 05-edit/work/
python scripts/extract_clips.py host <项目>       # 真人口播按原片帧率抽帧
node scripts/render.mjs <项目> --check            # 查镜头表、规矩提醒与 shots.md 对表
node scripts/render.mjs <项目> --sheet            # 出每镜三帧联系表
python scripts/sfx_synth.py <项目>                # 合成 4 样无版权基础音效
python scripts/mix.py <项目> --check              # 两遍 loudnorm 混音到 -14 LUFS
node scripts/render.mjs <项目> --film             # 出主成片 05-edit/film.mp4
python scripts/check.py <项目> --write-review     # 底线自检并写 05-edit/review.json
```

完整规则与工作流见 [SKILL.md](SKILL.md)。
