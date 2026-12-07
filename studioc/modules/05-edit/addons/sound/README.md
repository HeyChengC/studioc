# `sound` — Studio C 真录音效外接模块

用于从 [Freesound](https://freesound.org/) 检索并下载真实录制的拟音与音效片段，供 Studio C `05-edit` 剪辑阶段使用。

## 功能特点

- **纯 Python 标准库**：仅需 Python 3.10+，无需安装任何第三方 pip 包。
- **开箱即用，免 Key 可跑**：不配置 API Key 时直接解析 Freesound 公开网页；配置 `FREESOUND_API_KEY` 后自动切换官方 API v2，两边命令、输出格式与 `credits.json` 结构完全一致。
- **按实录热度挑候选**：默认抓取前 3 页相关度搜索结果，过滤许可与时长后按下载量从高到低排序，快速捞出经过大量剪辑师验证的好声音。
- **商用许可兜底**：默认只搜 `CC0`；下载阶段自动拦截非商用 `CC BY-NC` 音效，下载 `CC BY` 时自动输出标准署名行并记录完整出处到 `credits.json`。
- **本地缓存与稳定重试**：搜索与音效元数据本地缓存 24 小时；网络请求默认 60 秒超时、瞬态失败自动重试 3 次，自动遵循系统代理与终端 `HTTPS_PROXY` 环境变量。

## 环境要求

- Python 3.10 及以上（标准库即可运行 `scripts/sfx.py`）。
- 若要进一步转码为 48 kHz 立体声 PCM WAV 并登记进项目的 `04-assets/sources.json`，配套使用 `studioc/adapters/sound.py` 时需要 `ffmpeg` 与 `ffprobe`。

## 命令用法

### 1. 搜索音效：`freesound`

```bash
python -X utf8 scripts/sfx.py freesound "<英文关键词>" \
  [--license cc0|by|any] \
  [--sort relevance|downloads|rating|newest] \
  [-n 8] [--pages 3] [-p 1] [--urls] [--max-dur 秒]
```

常用参数说明：

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--license` | `cc0` | 许可筛选：`cc0`（免署名可商用）、`by`（需署名可商用）、`any`（不限） |
| `--sort` | `relevance` | `relevance`（抓 `--pages` 页相关度后按下载量降序）、`downloads`、`rating`、`newest` |
| `-n` / `--limit` | `8` | 输出条数 |
| `--pages` | `3` | 最多抓取页数 |
| `-p` / `--page` | `1` | 起始页码 |
| `--urls` | 关 | 在每条结果下方额外打印高清试听 MP3 链接和 Freesound 页面链接 |
| `--max-dur` | 不限 | 最长时长（秒），过滤掉过长录音 |

输出格式（每条一行）：

```text
fs:<id>  ↓<下载量>  ★<评分>(<人数>)  <许可>  <时长>s  <名字> — <描述前 60 字>
```

如果没有找到符合条件的音效，脚本会在标准错误输出中文提示并以退出码 `2` 结束。

### 2. 下载音效与登记出处：`get`

```bash
python -X utf8 scripts/sfx.py get <输出目录> fs:<id> [fs:<id> ...] [--allow-nc]
```

- 同时支持 `fs:140463` 与纯数字 `140463` 格式。
- 下载高清试听 MP3 保存为 `<输出目录>/fs_<id>.mp3`。
- 自动向 `<输出目录>/credits.json` 追加或更新（按 `id` 去重）以下结构的 JSON 数组条目：

```json
[
  {
    "id": "fs:140463",
    "name": "Packaging Paper Rub Sliding Between Hands.wav",
    "author": "afleetingspeck",
    "license": "CC0",
    "url": "https://freesound.org/s/140463/",
    "file": "fs_140463.mp3"
  }
]
```

### 3. 交给 Studio C 入库转码

```bash
python -X utf8 studioc/adapters/sound.py ingest <项目目录> <项目目录>/05-edit/work/sfx_raw/fs_140463.mp3 \
  --id paper_slide --key fs:140463 --max-dur 0.6 --for l04 --note "纸张滑动拟音"
```

## 环境变量：`FREESOUND_API_KEY`（可选）

- **未设置时**：自动访问 `freesound.org` 公开页面，无需注册账号即可使用。
- **已设置时**：自动改用 Freesound API v2，并通过 HTTP Header `Authorization: Token <key>` 传递密钥（绝不拼接进 URL、绝不写入缓存或打印到日志）。

## 缓存目录

搜索结果与音效元数据缓存（有效期 24 小时）存放在：

- **Windows**：`%LOCALAPPDATA%\studioc\sfx\`（若环境变量缺失则回退到 `~/AppData/Local/studioc/sfx/`）
- **macOS / Linux**：`~/.cache/studioc/sfx/`

可直接删除该目录清空缓存。

## 许可规则

- **CC0**（Creative Commons 0）：默认筛选，免署名可商用。
- **CC BY**（Attribution）：可商用但须署名。下载时会在终端打印标准署名格式 `"<名字>" by <作者> (freesound.org/s/<id>/), CC BY`，并记录在 `credits.json`。
- **CC BY-NC**（NonCommercial）：非商用许可，商业视频不可用。`get` 命令默认拒绝下载，仅在明确传入 `--allow-nc` 时允许下载供个人非商用用途。

## 致谢

这个 skill 的思路参考了 [vibe-motion/sound](https://github.com/vibe-motion/sound)：按下载量、评分人数和录音描述来挑 Freesound 的音效。Studio C 里的代码和说明是按自己的流程重写的（默认只用 CC0、下载时记出处、转 48k WAV 后登记进素材清单），不包含原仓库的文件。
