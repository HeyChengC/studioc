# 怎么给 Studio C 加新 Skill 或改代码

## 一、三种接法

| 类型 | 放哪 | 例子 | 说明 |
| :--- | :--- | :--- | :--- |
| **模块主 skill** | `studioc/modules/<模块>/<名>/` | `script`、`voiceapi`、`wallstreet-explainer` | 能自己交出这个模块在 [`spec.md`](studioc/references/spec.md) 里规定的文件 |
| **外接 skill** | `studioc/modules/<模块>/addons/<名>/` | `mediaclip`、`medianews`、`mediabgm`、`sound` | 给主 skill 补一项能力，不单独交整个模块 |
| **老 skill 转换** | `studioc/adapters/<名>.md`（可带 `.py`） | 现成的风格 skill | 不用改原 skill，调用前后把文件转成 `studio/1` 就行 |

## 二、写一个原生 skill 要守的规矩

1. **拷出去也能单用**：每个子 skill 都是完整的 `SKILL.md` 文件夹（带 `name` 和 `description`）。
2. **在 Studio C 里跑时不直接问用户**：要用户定的事，记进待问列表，由总包攒着一起问：
   ```bash
   python S/engine/studioc.py ask <项目> <模块> "<问题>" --options 选项A 选项B --default 0
   ```
3. **只写自己编号的目录**：输入从 `00-input/` 和前面模块读，中间文件全放 `<模块>/work/`。
4. **并发写要加锁**：写 `04-assets/sources.json` 要加文件锁；`project.json`、`questions.json`、`log.jsonl` 只通过 `studioc.py` 改。
5. **依赖写进 `registry.json` 的 `needs`**（写法见 [`studioc/references/intake.md`](studioc/references/intake.md) 第 6 步）：
   - 命令行工具：`ffmpeg`、`node>=18`、`yt-dlp`
   - Python 包：`py:faster_whisper=faster-whisper`、`py:playwright`
   - Node / 浏览器：`npm:<路径>`、`chromium:<路径>`
   - 要人自己装的：`font:<字体名>`、`file:<路径>`（可写成 `{"need": "...", "hint": "..."}`）
6. **安全和版权**：密钥走环境变量，不写进文件；花钱的接口先报字数问过再调；发布类 skill 只填不发，不碰密码和验证码。

## 三、写 `05-edit` 风格 skill

原则很简单：**随风格变的装进风格 skill，不随风格变的 Studio C 统一做。**

- 风格 skill 管：怎么讲、分镜和画面、素材处理、字幕样式和动效、配色字体、BGM 混音、自己的审美标准和正反例。
- Studio C 统一管：分镜表格式（[`shots-template.md`](studioc/references/shots-template.md)）、技术底线（`-14 LUFS`、安全区、无黑屏，见 [`review.md`](studioc/references/review.md)）和退回重做。

手头已经有能出片的风格 skill，照 [`studioc/references/intake.md`](studioc/references/intake.md) 写一份 `adapters/<名>.md` 就能接上，不用动它原来的代码。

新加的公开风格要在 `.gitignore` 里放行：`!studioc/modules/05-edit/<名字>/`。

## 四、提交前查四件事

1. 拿一条测试片跑过 `python studioc/engine/studioc.py check <测试项目> --deep`。
2. 跑过 `python studioc/engine/studioc.py doctor`。
3. 没把 `.env`、`local.json`、浏览器登录态目录或个人项目文件提交进来。
4. 改了内置 skill 同步改 `studioc/registry.json` 和对应模块的 `README.md`；发新版本同步改 `studioc.py` 的 `VERSION`、`studioc/SKILL.md` 标题版本和 `studioc/CHANGELOG.md`。
