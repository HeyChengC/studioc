# 接入新 skill

两种情况都按这份做：
- 用户说"用 Studio C 装 <链接 / 文件夹>"
- 盘点时，在 agent 的 skills 目录（studioc 的上一级）发现 registry.json 里没有的 skill

## 1. 读懂它

读它的 SKILL.md，翻一下 scripts/ 和 references/，弄清三件事：它产出什么、要什么输入、需要什么环境。

## 2. 归哪个模块

按它**产出什么**判断：

| 产出 | 归 |
|---|---|
| 选题、选题打分、对标拆解 | 01-topic |
| 稿子、开头；改稿、去 AI 味（只改不写的算外接） | 02-script |
| 配音、口播精修、逐字时间轴、去停顿、改错别字 | 03-voice |
| 找图、找视频、找配乐、下载素材 | 04-assets |
| 成片、一整套画面风格 | 05-edit · 主（风格 skill） |
| 给出片补一样东西：音效、某种转场、某类动效 | 05-edit · 外接 |
| 封面、标题、标签 | 06-cover |
| 敏感词、平台风险、违规检查 | 07-compliance |
| 发布、填发布页 | 08-publish |

跟做片无关的（整理电脑、写代码、调度窗口……）不接，告诉用户一句"它跟做片无关，没接进 Studio C"。

## 3. 主还是外接

- **主**：能自己交出这个模块的产出（比如风格 skill 能自己出成片）。
- **外接**：只补一项能力，要和主 skill 一起用才有意义（比如 sound 给出片找真录的音效）。

## 4. 放在哪

- 用户让你装的：放进 `modules/<模块>/<名>/`，外接放进 `modules/<模块>/addons/<名>/`。链接就下载解压到这里，文件夹就拷过来。
- 在 agent skills 目录发现的：**原地不动**（用户可能会直接用它），只在 registry 里登记路径。
- 名字用它 SKILL.md 里的 name。

## 5. 对格式，必要时写转换

对照 spec.md：它要的输入、交的产出，和这个模块的标准文件一样吗？
- 一样：不用转换。
- 不一样：写 `adapters/<名>.md`，照下面的样子。纯机械的转换（改字段名、拷文件、换路径）顺手写成 `adapters/<名>.py`，在 md 里写怎么调用。

```
# <名> 的转换
- 归：05-edit · 主
- 调用前：把 <标准文件> 转成 <它要的文件>（怎么转）
- 怎么调用：<照它 SKILL.md 的哪一步、哪条命令>
- 调用后：把 <它的产出> 转成 <标准文件>（怎么转）
- 中间文件：放 05-edit/work/
- 检查：studioc.py check <项目> 05
```

例：wallstreet-explainer
- 调用前：`02-script/script.json` 拷成它的 `film/script.json`（字段一样）；`03-voice/words.json` 转成它的 `film/timeline.json`（`lines` 改名 `beats`，`chars` 只留 `[字, 起]`）；`04-assets/sources.json` 转成它的 `assets/manifest.json`
- 调用后：它的工程在 `05-edit/work/`，成片拷成 `05-edit/film.mp4`
- needs：`node>=18`、`ffmpeg`、`npm:<它的文件夹>`、`chromium:<它的文件夹>`、`py:faster_whisper=faster-whisper`

## 6. 它要什么环境

看它的说明、脚本、package.json、requirements.txt，把它要的东西写进 registry 的 `needs`：

| 写法 | 意思 | `doctor --fix` 会不会自动装 |
|---|---|---|
| `node>=18`、`ffmpeg`、`git`、`yt-dlp` | 命令行工具，可以带最低版本 | 会（Windows 用 winget，Mac 用 brew） |
| `py:faster_whisper=faster-whisper` | Python 包，写成 import 名=pip 名，两个一样就只写一个 | 会（华为云 PyPI 镜像） |
| `npm:<它的文件夹>` | 这个文件夹要 `npm install` | 会（npmmirror） |
| `chromium:<它的文件夹>` | Playwright 的 Chromium | 会（npmmirror） |
| `font:MiSans` | 字体，按文件名找 | 不会，提示用户自己装 |
| `file:<路径>` | 模型、素材库这类大文件 | 不会，照提示告诉用户 |

路径相对 studioc 根目录（agent skills 目录里原地登记的就是 `../<名>`）。要给用户特别提示的，写成对象：`{"need": "font:MiSans", "hint": "去字体官网下载，注意授权"}`。写完跑 `python S/engine/studioc.py doctor`。

## 7. 登记

写进 registry.json（格式见 spec.md），然后跟用户说一句结果，比如"把 sound 接进了 05 剪辑出片 · 外接"。归哪个模块、主还是外接拿不准，就放进最像的那个，告诉用户一声；放错了用户会说，再挪。

## 8. 用起来以后

- 第一次真用它，跑完一定 check；不过就改转换，在 registry 的 note 里记一句。
- 它的 SKILL.md 改过了（版本号变了，或者修改时间比 registry 里的 checked 新），下次用之前重核一遍转换。
- 用户说不要它了：从 registry 删掉；放在 modules/ 里的，问用户要不要一起删。
