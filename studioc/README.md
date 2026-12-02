# Studio C (`studioc`) — 总包 Skill 本体

> 本目录是一个**完整可移植的 Agent Skill**：将其整体复制到任意支持 `SKILL.md` 的 Agent 技能目录（如 `~/.claude/skills/studioc`）即可使用，内部所有子模块、引擎与规范文档会一并随包运行。

## 快速导航

| 路径 | 职责 |
| :--- | :--- |
| [`SKILL.md`](SKILL.md) | **总包主入口**（Agent 唯一调度协议、9 条铁规矩、交互停顿点与升级策略） |
| [`engine/studioc.py`](engine/studioc.py) | 纯 Python 标准库调度引擎：建项目、收件、状态机、文件锁、格式校验、深度媒体检查、环境体检与配方管理 |
| [`registry.json`](registry.json) | 已接入子 Skill 注册表（归属模块、主/外接角色、适配器与环境依赖） |
| [`config.json`](config.json) | 项目根目录（`projects_root`）与用户已确认的各模块默认选择（`choices`） |
| [`modules/`](modules/) | `01-topic` 至 `08-publish` 八大标准工序目录（当前内置 10 个生产 Skill） |
| [`adapters/`](adapters/README.md) | 第三方 / 老 Skill 自动格式转换层 |
| [`recipes/`](recipes/README.md) | 沉淀的模块组合配方 |
| [`assets/progress.html`](assets/progress.html) | 项目本地实时进度页模板（读取同目录 `progress.js`） |
| [`references/`](references/) | 核心参考规范：[`spec.md`](references/spec.md) · [`modules.md`](references/modules.md) · [`intake.md`](references/intake.md) · [`shots-template.md`](references/shots-template.md) · [`review.md`](references/review.md) |
| [`CHANGELOG.md`](CHANGELOG.md) | 版本变更记录（当前 `v0.7.0`） |
| [`TODO.md`](TODO.md) | 进行中与计划事项 |

## 常用维护命令

```bash
# 查看当前总包版本
python engine/studioc.py version

# 体检基础工具与所有已注册 skill 的依赖（加 --fix 使用国内镜像自动安装）
python engine/studioc.py doctor
python engine/studioc.py doctor --fix

# 查看各模块已确认的默认 skill
python engine/studioc.py prefer

# 校验某个项目的 studio/1 契约完整性（加 --deep 检查成片响度、画幅与黑屏）
python engine/studioc.py check <项目目录> --deep
```

## 安全升级范围

升级到新版 Studio C 时，仅替换框架文件，**不触碰**用户个性化配置与已装资产：

- **替换**：`SKILL.md`、`CHANGELOG.md`、`engine/`、`references/`、`assets/`
- **保留**：`config.json`、`registry.json`、`env.json`、`modules/`、`adapters/`、`recipes/` 以及外部项目与 `_profiles/`
