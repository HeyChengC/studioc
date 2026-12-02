# 贡献与扩展开发指南

Studio C 采用 **「总包调度 + 可插拔 Skill」** 架构。无论你是想贡献核心引擎修复、新增某个工序的通用 Skill，还是接入自己的 `05-edit` 视频风格 Skill，都可以按本指南快速上手。

## 一、三类扩展方式

| 扩展类型 | 放置位置 | 典型例子 | 要求 |
| :--- | :--- | :--- | :--- |
| **模块主 Skill** | `studioc/modules/<模块>/<名>/` | `spoken-script`、`api-voice`、`wallstreet-explainer` | 能独立交付该模块在 [`spec.md`](studioc/references/spec.md) 中规定的标准产物 |
| **模块外接 Addon** | `studioc/modules/<模块>/addons/<名>/` | `footage`、`news-snap`、`bgm`、`sound` | 为主 Skill 增强单项能力，不单独承担模块交付 |
| **老 Skill 适配器** | `studioc/adapters/<名>.md`（+ 可选 `.py`） | 已有现成视频风格 Skill | 无需改造原 Skill 代码，在调用前后完成与 `studio/1` 格式的双向映射 |

## 二、编写一个原生 Studio C Skill 的铁律

1. **目录即完整 Skill**：每个子 Skill 都包含独立的 `SKILL.md`（带 YAML frontmatter：`name`、`description`），即使单独拷出也能独立使用。
2. **不直接打断用户**：在 Studio C 下运行时，不要在对话中反复向用户提问；需要确认的事项通过总包引擎入队：
   ```bash
   python S/engine/studioc.py ask <项目> <模块> "<问题>" --options 选项A 选项B --default 0
   ```
3. **目录隔离**：只读前置模块与 `00-input/`，只写自己编号的目录；临时/中间文件一律放进 `<模块>/work/`。
4. **并发写安全**：写入共享台账（尤其是 `04-assets/sources.json`）时使用文件锁；`project.json`、`questions.json`、`log.jsonl` 只能通过 `studioc.py` 修改。
5. **诚实声明依赖**：在 `studioc/registry.json` 的 `needs` 字段中完整列出运行依赖（详见 [`studioc/references/intake.md`](studioc/references/intake.md) 第 6 步）：
   - 命令行工具：`ffmpeg`、`node>=18`、`yt-dlp`
   - Python 包：`py:faster_whisper=faster-whisper`、`py:playwright`
   - Node / 浏览器：`npm:<路径>`、`chromium:<路径>`
   - 人工项：`font:<字体名>`、`file:<路径>`（可写成 `{"need": "...", "hint": "..."}` 附带提示）
6. **严守安全与版权边界**：
   - 不在脚本或文档中硬编码密钥，敏感配置一律通过环境变量读取；
   - 涉及计费 API（如语音合成）须支持试算预检（如 `--yes` 确认机制）；
   - 发布类 Skill 严禁代点发布、严禁碰用户密码与验证码。

## 三、开发 `05-edit` 风格 Skill

`05-edit` 是 Studio C 最核心的模块。原则是：**随风格变化的装进风格 Skill，不随风格变化的由 Studio C 统一做**。

- **风格 Skill 负责**：讲法结构、分镜视觉语言、素材处理、字幕动效与排版、配色字体、配乐混音策略、专属审美标准与正反例。
- **Studio C 统一负责**：分镜表格式校验（[`shots-template.md`](studioc/references/shots-template.md)）、技术底线检查（`-14 LUFS` 响度、安全区、无黑屏，见 [`review.md`](studioc/references/review.md)）与 `back_to` 退回闭环。

如果已有独立的视频渲染 Skill，参考 [`studioc/references/intake.md`](studioc/references/intake.md) 编写 `adapters/<名>.md` 即可接入，无需破坏原仓库结构。

## 四、提交前自检清单

提交 Pull Request 或发布新版本前，请确认：

1. **格式与契约校验**：对至少一条端到端测试项目跑通：
   ```bash
   python studioc/engine/studioc.py check <测试项目> --deep
   ```
2. **环境体检通过**：
   ```bash
   python studioc/engine/studioc.py doctor
   ```
3. **无敏感文件混入**：确认未提交 `.env`、`local.json`、浏览器登录态目录、个人项目文件或临时测试输出。
4. **同步文档与版本**：
   - 新增/修改内置 Skill 时，同步更新 `studioc/registry.json` 及对应模块的 `README.md`；
   - 变更核心引擎或契约时，同步更新 `studioc/engine/studioc.py` 的 `VERSION`、`studioc/SKILL.md` 标题版本及 `studioc/CHANGELOG.md`。
