# Suggestion: 组合优化层 — 让组合决策从"等权 Top N"升级到"风险预算驱动"

```yaml
suggestion_id: SUG-20260705-portfolio-optimization
status: submitted
agent: portfolio-agent
created_at: 2026-07-05
area: portfolio
priority_hint: medium
```

## Problem

当前 `quant_agent/backtest.py` 的组合构建方式是固定的"按因子分数选 Top N 股票等权持有"：

```python
# 现有逻辑（伪代码）
scores = generate_scores(spec, bars)  # 每个股票的因子分数
top_n = scores.nlargest(portfolio_size)  # 选分数最高的 N 只
weights = np.ones(portfolio_size) / portfolio_size  # 等权
```

这意味着：

- **所有持仓权重相等**：不考虑波动率、流动性、市值、行业相关性
- **完全忽略风险预算**：单只股票的 max position size 没有约束（市值暴露参见 `reports/neutralization/report.md` 显示 mega+large 占 57%）
- **没有相关性管理**：选出来的 10 只可能高度相关（同行业、同市值风格），实际分散度差
- **没有 rebalance 优化**：调仓频率固定，不考虑交易成本 / 信号稳定性

但要做组合优化，先要有"组合回测引擎"——这正是 SUG-20260705-strategy-ensemble 要做的。建议把这条建议放在组合引擎验证之后再启动。

## Suggestion

引入组合优化层（`quant_agent/portfolio_optimizer.py`），支持至少 4 种权重方案：

### 方案 1：等权（baseline）
- 已有逻辑，保持不变
- 作为对照基准

### 方案 2：Risk Parity
- 每个持仓贡献相等的组合波动率
- 求解 `w_i · (Σw)_i = const`，其中 Σ 是协方差矩阵
- 优点：不依赖收益预期估计；只依赖协方差（更稳定）

### 方案 3：Max Diversification
- 最大化 `w^T σ / sqrt(w^T Σ w)`（组合波动率倒数加权）
- 公式来自 Choueifaty & Coignard (2008)
- 优点：偏好低相关资产；对 A 股高相关环境尤其有用

### 方案 4：Black-Litterman 简化版
- 用历史均值作为 prior 收益预期
- 接受"研究观点"作为 view（如"未来 3 个月有色金属跑输"）
- 求解带 view 的 max-Sharpe 权重
- 优点：把研究判断量化进组合权重

### 实施步骤
1. **先做协方差矩阵估计**：用过去 60-120 日日收益；Ledoit-Wolf shrinkage 收缩（避免样本协方差奇异）
2. **再实现权重求解器**：cvxpy 或 scipy.optimize；Risk Parity 用循环坐标下降（CCP）
3. **回测集成**：在 `run_backtest` 后接一层 `apply_weights`；保持 weekly 调仓
4. **方案可切换**：CLI 参数 `--weight-scheme equal|risk_parity|max_div|black_litterman`

## Rationale

- **A 股环境特别需要组合优化**：股票间相关性在牛熊切换时大幅波动；等权组合在熊市里几乎不分散
- **配合中性化建议**：SUG-20260705-neutralize-existing-best 解决"选什么股"的问题；本建议解决"选出来的股怎么配权"的问题
- **依赖组合引擎**：需要 SUG-20260705-strategy-ensemble 先做出来（同一组合回测框架）
- **价值密度高**：研究观点能直接转化为权重调整，对实盘可解释性好

## Impact

- **Code**：
  - 新建 `quant_agent/portfolio_optimizer.py`：4 种权重方案 + 协方差估计
  - 修改 `quant_agent/backtest.py`：在选股后接 `apply_weights` 步骤
  - CLI 加 `--weight-scheme` 和 `--weight-views` 参数
- **Data**：依赖协方差矩阵估计；需要过去 N 日收益数据
- **Experiments**：新建 `experiments/portfolio_optimization_v1/`，对几个稳健 RSI 候选（如 `f3201b92b7`）跑 4 种权重对照
- **Reports**：产出 `reports/portfolio_optimization/`，包含 4 种权重的风险贡献分解 + 回测对比
- **Trading**：直接影响实盘；中性化 + 优化权重的组合才是可上实盘的候选

## Verification

1. **权重归一化**：所有方案 `sum(w) = 1`、所有权重 `>= 0`（除非显式允许做空）
2. **协方差矩阵正定性**：Ledoit-Wolf shrinkage 必须保证矩阵正定
3. **求解器收敛**：Risk Parity CCP 迭代 < 100 次；Black-Litterman 用 cvxpy 求解必须有最优解
4. **回测对比**：4 种权重在 `f3201b92b7` 上的年化 / Sharpe / MaxDD / Calmar 对比
5. **风险贡献分解**：每个持仓对组合波动的边际贡献（`MCR_i = (Σw)_i / sqrt(w^T Σ w)`）应当接近相等（Risk Parity 的判定标准）
6. **回归测试**：等权方案与现有行为完全一致

## Risks

- **协方差矩阵估计噪声**：60-120 日窗口在 A 股可能太短；建议加 sensitivity test（30/60/120/252 日窗口）
- **优化过拟合**：权重方案本身可能对样本内最优、样本外失效；建议用滚动窗口评估
- **Black-Litterman view 难量化**：研究观点用什么数字表达是开放问题；建议先用"研究观点 = 0 偏离"做 baseline，对照"加入 view"的差异
- **回测成本高**：Risk Parity 求解每个调仓日都要跑；252 个调仓日 × 求解时间 × N 个策略 ≈ 跑十几分钟到小时级
- **实盘执行偏差**：优化权重在实盘里因交易成本、流动性、订单时序会偏离理论权重；要在报告里标注 expected shortfall

## Related Evidence

- 当前组合构建：`quant_agent/backtest.py`（等权 Top N）
- 暴露问题驱动：`reports/neutralization/report.md`
- 组合建议位置：`docs/multi_agent_architecture.md` §重构建议 #3 "组合构建层独立"
- 已有协方差使用：`quant_agent/evaluation.py`（部分 benchmark 相关性计算）
- 依赖前置建议：SUG-20260705-strategy-ensemble（需要组合回测引擎）

## Notes for Reviewer

- 这是 P4 / 中期扩展，建议排在 SUG-20260705-strategy-ensemble 之后
- 第一版只做方案 1-3（等权 + Risk Parity + Max Div）；Black-Litterman 留到第二版，因为 view 量化是独立问题
- 实施 Agent 应注意：组合优化是数值计算密集型，必须加单元测试（权重归一化、协方差正定性）