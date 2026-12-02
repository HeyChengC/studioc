# 格式转换（`adapters/`）

接入老 skill 或第三方风格 skill 时，如果它的输入输出文件和 Studio C 的 [`studio/1`](../references/spec.md) 对不上，**不用改原 skill 的代码**——总包在这里自动写一份转换。

## 文件放什么

- `<skill名>.md`：写清它归哪个模块、调用前怎么转输入、怎么跑、调用后怎么转回标准文件、怎么跑 `check`。
- `<skill名>.py`（可选）：改字段名、转时间轴、拷文件这类机械动作可以顺手写成小脚本。

## 怎么用

1. 接入新 skill 时，总包按 [`references/intake.md`](../references/intake.md) 第 5 步对比格式，需要转换就生成 `adapters/<名>.md` 并记进 `registry.json`；
2. 每次跑这个 skill 前按转换整理输入，跑完转回标准文件再跑 `studioc.py check`；
3. 原 skill 升级后检查不过，总包会重核并更新对应的转换文件。
