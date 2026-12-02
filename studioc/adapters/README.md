# 格式转换层（`adapters/`）

当一个现有或第三方 Skill（特别是 `05-edit` 风格 Skill）的输入/输出文件结构与 Studio C 的 [`studio/1`](../references/spec.md) 契约不一致时，**无需修改原 Skill 代码**——由总包在此目录自动生成适配层。

## 文件约定

- `<skill名>.md`：记录该 Skill 归属模块、调用前格式转换、执行命令、调用后回写标准产物与检查命令。
- `<skill名>.py`（可选）：将纯机械的字段重命名、时间轴结构转换与文件拷贝沉淀为可复现的小脚本。

## 工作方式

1. 接入新 Skill 时，Studio C 按 [`references/intake.md`](../references/intake.md) 第 5 步比对契约，需要转换则生成 `adapters/<名>.md` 并在 `registry.json` 中登记 `adapter` 字段；
2. 每次执行该模块前先读转换说明，把标准文件转成原 Skill 需要的结构，跑完再回写标准产物并跑 `studioc.py check`；
3. 当原 Skill 升级导致契约检查失败时，Studio C 会自动重核并更新对应的转换文件。
