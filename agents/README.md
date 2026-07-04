# Agent 协作区

这个目录用于承载多 Agent 对 Quant 项目的建议、评审和执行记录。它不替代 `quant_agent/` 的可运行代码，而是作为探索性工作的协作账本。

## 目录

- `suggestions/`：不同 Agent 提出的原始建议。
- `reviews/`：整理/评估 Agent 对建议的归并、取舍和优先级判断。
- `execution/`：已采纳建议的执行计划、改动摘要和验证结果。
- `templates/`：建议、评审、执行记录模板。

## 使用流程

1. 提建议的 Agent 在 `suggestions/` 新建文件，使用 `templates/suggestion.md`。
2. Review Agent 批量读取建议，在 `reviews/` 输出评审记录，使用 `templates/review.md`。
3. Execution Agent 只执行已采纳或用户指定的建议，在 `execution/` 记录计划和结果，使用 `templates/execution_record.md`。

## 状态

- `draft`：草稿。
- `submitted`：已提交，等待评审。
- `accepted`：采纳，等待执行。
- `rejected`：拒绝。
- `deferred`：暂缓。
- `planned`：已有执行计划。
- `implemented`：已完成改动。
- `verified`：已验证。
- `closed`：关闭。

## 最小要求

每条建议必须包含：

- `suggestion_id`
- 提出 Agent
- 目标问题
- 建议内容
- 影响范围
- 验证方式

每条执行记录必须包含：

- 关联的 `suggestion_id`
- 实际改动
- 验证命令或核对方式
- 剩余风险
