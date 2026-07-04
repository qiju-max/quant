# 多 Agent 协作架构

本项目的探索性强，后续不应只依赖单个 `QuantResearchAgent` 自动搜索策略。新的整体架构把项目拆成两条并行闭环：

1. 研究执行闭环：数据、因子、策略、回测、评估、模拟交易。
2. Agent 协作闭环：不同 Agent 提建议，整理 Agent 做归并和评估，执行 Agent 按优先级落地。

## 总体结构

```text
agents/
  README.md
  suggestions/        # 不同 Agent 的原始建议池
  reviews/            # 整理/评估 Agent 的评审结论
  execution/          # 被采纳建议的执行计划与结果记录
  templates/          # 建议、评审、执行记录模板

docs/
  multi_agent_architecture.md

quant_agent/
  data / features / strategy / backtest / evaluation / trading
```

`quant_agent/` 继续承载可运行代码；`agents/` 承载协作过程和决策记录。建议先沉淀在 `agents/suggestions/`，不要直接改代码，除非用户明确委派执行。

## Agent 角色

### 1. Research Agent

负责提出研究方向，例如：

- 新因子或因子组合。
- 新股票池构建方式。
- 新 OOS / stress / walk-forward 评估口径。
- 已有策略的风险归因或反证实验。

输出位置：`agents/suggestions/`

### 2. Data Agent

负责提出数据体系建议，例如：

- 原始行情、复权数据、财务、行业、市值数据的分层。
- 数据质量审计和缺失补齐方案。
- 点时数据、防未来函数、退市样本处理。

输出位置：`agents/suggestions/`

### 3. Portfolio Agent

负责提出组合和风控层建议，例如：

- 行业/市值中性化。
- 仓位权重、风险预算、最大暴露约束。
- 交易成本、流动性、冲击模型改造。

输出位置：`agents/suggestions/`

### 4. Trading Agent

负责提出模拟盘/执行层建议，例如：

- 目标持仓到订单的转换。
- Futu 模拟盘接入流程。
- 模型账户隔离、权限、风控白名单。

输出位置：`agents/suggestions/`

### 5. Review Agent

负责整理和评估建议，不直接写核心代码。它要把分散建议归并成可比较的候选项，并输出：

- 是否采纳。
- 影响范围。
- 预期收益。
- 风险和验证方式。
- 建议执行顺序。

输出位置：`agents/reviews/`

### 6. Execution Agent

只处理 Review Agent 已采纳或用户指定的建议。它要先写执行计划，再做代码/数据/文档修改，最后记录验证结果。

输出位置：`agents/execution/`

## 建议生命周期

```text
Draft
  -> Submitted
  -> Reviewed
  -> Accepted / Rejected / Deferred
  -> Planned
  -> Implemented
  -> Verified
  -> Closed
```

建议文件本身保留原始上下文，不在原文件上覆盖评审结论。评审结论和执行记录分别落到 `reviews/` 和 `execution/`，通过 `suggestion_id` 关联。

## 文件命名

建议使用稳定 ID，避免后续跨 Agent 引用失真：

```text
agents/suggestions/2026-07-05-research-agent-factor-store.md
agents/reviews/2026-07-05-review-factor-store.md
agents/execution/2026-07-05-exec-factor-store.md
```

建议 ID 格式：

```text
SUG-YYYYMMDD-短描述
```

示例：

```text
SUG-20260705-factor-store
```

## 和现有代码架构的关系

当前代码主链路是：

```text
DailyBar
  -> StrategySpec
  -> generate_scores
  -> run_backtest
  -> ExperimentStore
  -> evaluation / reports
```

多 Agent 协作层不替代这条链路，而是在它外面增加一个“想法治理层”：

```text
Suggestion
  -> Review
  -> ExecutionPlan
  -> Code/Data/Report Change
  -> Verification
```

后续重构建议优先从以下方向进入建议池，而不是直接改代码：

1. 数据模型拆分：把 `DailyBar` 拆成行情、特征、元数据、点时财务数据。
2. 因子层独立：把 `_compute_factor_score` 从 `strategy.py` 中拆到 feature/factor 层。
3. 组合构建层独立：把 Top N 等权选股升级成独立 portfolio construction。
4. 实验配置标准化：用统一 config 描述数据目录、股票池、成本、切分、评估参数。
5. 执行闭环标准化：把策略输出的目标持仓和交易网关订单生成解耦。

## 评审原则

Review Agent 评估建议时，优先看四类问题：

1. 是否解决当前瓶颈：例如评估口径不一致、因子过拟合、数据点时性不足。
2. 是否可验证：必须能定义回测、单测、数据审计或报告核对方式。
3. 是否低耦合：优先选择能独立落地、不会打断现有实验资产的改造。
4. 是否保留可追溯性：建议、评审、执行、验证都要能回到文件证据。

## 执行约束

- 原始建议不要改写成结论，避免丢失提出 Agent 的上下文。
- 执行前必须有 review 或用户明确指令。
- 涉及 `experiments/` 的历史产物时，默认只读不重写。
- 涉及 `data/` 的重数据时，默认通过脚本再生成，不直接提交大文件。
- 每次执行都要在 `agents/execution/` 留下结果记录，包括验证命令和结论。
