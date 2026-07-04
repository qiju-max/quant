# Suggestion: f3201b92b7 可部署策略文档 — 把最稳候选固化成正式产品规格

```yaml
suggestion_id: SUG-20260705-deployment-doc
status: submitted
agent: docs-agent
created_at: 2026-07-05
area: docs
priority_hint: low
```

## Problem

项目最有"成品感"的候选——`f3201b92b7`（RSI 19/18/80）——目前只活在 `experiments/enriched_factor_rebuild_v1/best_strategies.jsonl` 和 `experiments/enriched_factor_rebuild_trainval_v1/best_strategies.jsonl` 的几行 JSON 里：

- 三套评估口径下 Sharpe 都 ≥ 1.06
- 7 个稳健 RSI 里最干净的"零偏差"案例之一
- 已经在 `reports/walk_forward_third_check/report.md` §6 被列为"最值得部署"

但**没有任何正式文档描述这个策略**：
- 没有策略规格说明（参数定义、调仓规则、买卖触发）
- 没有部署指南（如何复现回测、如何在实盘执行）
- 没有风险说明（已知失败条件、参数敏感性、监控指标）
- README 里也没提这个 best 候选

如果有人（用户自己 / 同事 / 未来某个 Agent）想基于这个策略做点什么，要从三份 JSONL + 一份报告里拼凑信息——这不可持续。

## Suggestion

新建 `docs/strategies/f3201b92b7-deployment.md`，作为这个策略的正式规格文档。建议结构：

### 1. 策略概述（1 段）
- 策略名 / 指纹 / 类型
- 核心逻辑（一句话）
- 历史表现摘要（年化 / Sharpe / MaxDD）

### 2. 参数定义
```yaml
strategy:
  kind: rsi_reversion
  params:
    window: 19        # RSI 计算窗口
    buy_below: 18.0   # RSI 跌破此值时买入信号
    sell_above: 80.0  # RSI 涨破此值时卖出信号（待 confirm）
```

### 3. 调仓与执行规则
- 调仓频率：weekly（每周一开盘）
- 持仓上限：Top 10
- 最小持仓数：5（已有 min_holdings 参数）
- 单只权重：等权
- 触发条件：因子分数 → RSI → 排序 → 选 Top N

### 4. 成本与约束
- 佣金率：0.0003
- 印花税率：0.0005（卖出）
- 滑点率：0.0005
- 涨跌停处理：买入遇涨停跳过；卖出遇跌停跳过
- 最小成交量：当前 `min_trade_volume=100000`（待确认）

### 5. 回测表现
- 三套口径对比表（v2 / trainval / third_set）
- 5 个子周期切片
- 已知 best 候选持仓示例（前 10 大权重股）

### 6. 风险与监控
- 已知失败条件：连续多周 RSI 不破 18 → 无信号；连续多周 RSI 不破 80 → 长期满仓
- 参数敏感性：window ±3 / buy_below ±3 / sell_above ±5 的回测对比
- 监控指标：周度 RSI 分布、调仓次数、平均持仓周期

### 7. 部署检查清单
- [ ] 数据就绪：`data/enriched/daily_qfq_ext/` 完整
- [ ] Universe 就绪：`data/universe.csv` 过滤完毕
- [ ] 调仓脚本可重跑：`python3 -m quant_agent.cli run --iterations 1 --portfolio-size 10 ...`
- [ ] trading gateway 配置确认（dry-run / 模拟盘 / 实盘）
- [ ] 监控脚本就绪（待补充）

## Rationale

- **把"研究产物"产品化**：best 候选从 JSONL 升级为正式规格，可读性、可交接性都大幅提升
- **决策可追溯**：未来如果决定实盘，文档就是部署依据；如果决定不做，文档也是"评估过但放弃"的证据
- **零代码改动**：纯文档工作，不动 `quant_agent/` 任何模块
- **可复用模板**：这份文档结构可以作为其他 best 候选的模板（如 `98aff76f42` `569b42098b`）
- **低风险高价值**：半天能写完；写错了也只是文档问题，不影响代码

## Impact

- **Code**：无
- **Data**：无
- **Experiments**：无（引用现有 best_strategies.jsonl 的数据）
- **Reports**：无（新建独立的策略文档，不在 reports/ 下）
- **Trading**：暂无直接影响；为后续实盘 / 模拟盘部署铺路

## Verification

1. **文档完整性**：包含上述 7 节，每节有实际内容（不能只是占位）
2. **数据准确性**：所有数字必须从 `best_strategies.jsonl` 或 `walk_forward_third_check/summary.csv` 来，不能编造
3. **参数与回测一致**：文档里的参数必须能在 `quant_agent/cli.py` 复现同一份回测
4. **可读性**：非技术读者（如未来某个 Agent 或同事）能看懂策略逻辑而不需要看代码
5. **链接正确**：所有引用的报告路径、命令、JSONL 行号都真实存在

## Risks

- **文档过时**：随着项目演进，best 候选可能变化；建议加"文档生成日期"和"对应数据 snapshot 日期"，并在 README 链接
- **过度承诺**：文档要诚实标注"这是历史回测表现，不代表未来实盘收益"
- **参数不确定性**：buy_below / sell_above 的具体数值在不同实验目录可能略有差异；要确认以哪份 JSONL 为准
- **如果用户决定不实盘**：文档可能变成"永远不会被用"的资料；但作为评估记录仍有价值，建议保留

## Related Evidence

- 策略来源：`experiments/enriched_factor_rebuild_v1/best_strategies.jsonl`、`experiments/enriched_factor_rebuild_trainval_v1/best_strategies.jsonl`
- 三套口径表现：`reports/walk_forward_third_check/summary.csv`、`reports/walk_forward_third_check/report.md` §3 + §6
- 单策略详解：`experiments/enriched_factor_rebuild_trainval_v1/backtests/f3201b92b7*.json`（如存在）
- 报告里明确推荐：`reports/walk_forward_third_check/report.md` §6 部署建议
- README 现状：`README.md` 没提这个 best 候选

## Notes for Reviewer

- 这是 P3 / 低风险低复杂度工作，半天能完成
- 不需要 Review Agent 做预算审查；除非用户明确表示"先不做文档"，否则建议直接派 Execution Agent
- 实施 Agent 不需要写代码；只读 `best_strategies.jsonl` + 现有报告，输出 markdown
- 写完后建议在 README 加一个 "Featured Strategies" 小节链接到这份文档