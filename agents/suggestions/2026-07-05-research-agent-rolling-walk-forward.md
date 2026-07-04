# Suggestion: 多周期滚动 Walk-Forward — 把单点 Sharpe 升级成分布，识别过拟合候选

```yaml
suggestion_id: SUG-20260705-rolling-walk-forward
status: submitted
agent: research-agent
created_at: 2026-07-05
area: evaluation
priority_hint: high
```

## Problem

当前 best 候选的稳健性论证基于"三套独立评估口径"（v2 / trainval / third_set），但每一套都是 single full-sample backtest（一次切分、跑全周期）。这意味着：

- **点估计的置信度未知**：`f3201b92b7` Sharpe 1.06，实际可能是 0.7–1.4
- **过拟合候选无法识破**：如果某策略只在 2023-06 ~ 2024-06 这一段表现好，下一次同类行情未必复现
- **报告里已有相关 warning**：`reports/walk_forward_third_check/report.md` 的 `4bf3a4c6e4`（v2 Sharpe 1.26 → trainval 0.94 → third 1.04）就是典型例子——v2 的高 Sharpe 没在 trainval 复现，third 才回归

## Suggestion

把 2021-06-21 ~ 2026-06-18 这 5 年切成 3-4 段滚动窗口（rolling walk-forward），每个 best 候选在每个窗口独立评估：

| Window | Train 区间 | Test 区间 |
| --- | --- | --- |
| W1 | 2021-06 ~ 2023-06 | 2023-06 ~ 2024-06 |
| W2 | 2022-06 ~ 2024-06 | 2024-06 ~ 2025-06 |
| W3 | 2023-06 ~ 2025-06 | 2025-06 ~ 2026-06 |
| W0 (可选) | 2020-06 ~ 2022-06 | 2022-06 ~ 2023-06 |

每个 best 候选 × 每个 window → 独立 Sharpe / 年化 / MaxDD。汇总成"指纹 × window"矩阵。

最终在 `reports/walk_forward_rolling/rolling_report.md` 标注每个策略的稳定性：
- **真稳健**：3+ 个 window Sharpe 都 ≥ 阈值（如 0.7）
- **疑似过拟合**：只有 1 个 window 显著高于均值
- **边缘**：2 个 window 达标但波动大

## Rationale

- **直接对应已识别瓶颈**：`reports/project_status_2026-07-05.md` §决策建议 #1 明确"做一次跨口径的稳健性复验"
- **零新数据**：复用现有 daily CSV 和 best 候选
- **现有能力已支持**：`quant_agent/evaluation.py` 已经有 `walk_forward` 和 `rank_walk_forward` 函数，但目前只跑单窗口；扩展成多窗口是参数化的事
- **可证伪**：每个候选有"窗口稳定性评分"，而不是只靠最终一个数字判断

## Impact

- **Code**：扩展 `quant_agent/evaluation.py`，新增多窗口 walk_forward 调度；CLI 加 `walk-forward-rolling` 子命令
- **Data**：不需新数据
- **Experiments**：在 `experiments/` 新建 `walk_forward_rolling_v1/`
- **Reports**：产出 `reports/walk_forward_rolling/` 目录，含 `sharpe_matrix.csv`、`rolling_report.md`
- **Trading**：暂无直接影响；筛选出"真稳健"候选作为后续实盘池

## Verification

1. **矩阵产出**：`sharpe_matrix.csv` 行=候选指纹，列=window，每格=该窗口的 Sharpe
2. **可视化**：热力图或散点图展示"指纹 × window"分布
3. **稳定性评分**：每个候选给出"通过窗口数 / 总窗口数 + Sharpe 标准差"
4. **关键结论必须包含**：
   - 哪些策略在所有窗口都稳健（推荐进实盘池）
   - 哪些策略在某些窗口 Sharpe 显著低于均值（危险期）
   - 哪些策略只在某个特定窗口好（基本可判过拟合）
5. **回归测试**：单窗口 walk_forward 行为不变；新加多窗口是叠加，不是修改
6. **运行时间**：估计 9 策略 × 4 window × 5 年 weekly 数据 ≈ 20-40 分钟

## Risks

- **窗口切分主观**：3 段 vs 4 段、起点选 2020 还是 2021 都会影响结论；要说明为什么选这套切法
- **数据起点限制**：本地数据 2021-06-21 起步，往前最多扩到 ~2021-01（如果 universe 允许）；W0 可能跑不了
- **策略参数固定不变**：每个窗口跑的是同一套参数，不做窗口内 re-fit——这是简化，不是完整的 walk-forward；但对本项目阶段已经够用
- **不是真正的 cross-validation**：每个 test window 是单次回测，不是 k-fold；要诚实标注这是"多窗口稳健性测试"而非"严格 CV"

## Related Evidence

- 当前缺口：`reports/project_status_2026-07-05.md` §待办 #1
- third_set 验证已做：`reports/walk_forward_third_check/`（但是 universe 切分，不是窗口切分）
- 单窗口 walk-forward 已实现：`quant_agent/evaluation.py`
- 候选指纹来源：`reports/walk_forward_third_check/summary.csv`（7 RSI）+ `reports/current_best_strategy_review_2026-06-29.md`（5 factor_combo）

## Notes for Reviewer

- 这是 P1，价值仅次于策略组合
- 可以和 SUG-20260705-strategy-ensemble 串行：先做滚动 WF 筛掉过拟合候选，再对剩下的做组合
- 不需要 Review Agent 做大规模预算审查；这是低成本高价值的数据再加工