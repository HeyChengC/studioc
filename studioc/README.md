# Studio C (`studioc`)

整个文件夹就是一个完整的 skill：拷进任意支持 `SKILL.md` 的 Agent 的 skills 目录（比如 `~/.claude/skills/studioc`）就能用，子模块、引擎和文档都在里面。

## 目录

| 路径 | 干什么 |
| :--- | :--- |
| [`SKILL.md`](SKILL.md) | 总包入口：调度顺序、9 条铁规矩、什么时候问用户 |
| [`engine/studioc.py`](engine/studioc.py) | 调度和检查工具（只用 Python 标准库） |
| [`registry.json`](registry.json) | 接入了哪些 skill、归哪个模块、要什么环境 |
| [`config.json`](config.json) | 项目放在哪（`projects_root`）、确认过的默认 skill（`choices`） |
| [`modules/`](modules/) | `01-topic` 到 `08-publish` 八个模块（内置 10 个 skill） |
| [`adapters/`](adapters/README.md) | 老 skill 的格式转换 |
| [`recipes/`](recipes/README.md) | 存下来的配方 |
| [`assets/progress.html`](assets/progress.html) | 项目实时进度页模板 |
| [`references/`](references/) | [`spec.md`](references/spec.md) · [`modules.md`](references/modules.md) · [`intake.md`](references/intake.md) · [`shots-template.md`](references/shots-template.md) · [`review.md`](references/review.md) |
| [`CHANGELOG.md`](CHANGELOG.md) | 每一版改了什么（当前 `v0.7.0`） |
| [`TODO.md`](TODO.md) | 还没做的事 |

## 常用命令

```bash
python engine/studioc.py version
python engine/studioc.py doctor             # 查环境
python engine/studioc.py doctor --fix       # 走国内镜像自动装能装的
python engine/studioc.py prefer             # 看每个模块的默认 skill
python engine/studioc.py check <项目> --deep # 查文件格式和成片底线
```

## 更新

升级新版只换框架，不动你装的东西：

- **换掉**：`SKILL.md`、`CHANGELOG.md`、`engine/`、`references/`、`assets/`
- **不动**：`config.json`、`registry.json`、`env.json`、`modules/`、`adapters/`、`recipes/`，以及项目文件夹和 `_profiles/`
