# Suggestion: 策略组合 Ensemble — 把现有 best 候选加权组合验证是否比单策略更稳

```yaml
suggestion_id: SUG-20260705-strategy-ensemble
status: submitted
agent: research-agent
created_at: 2026-07-05
area: strategy
priority_hint: high
```

## Problem

项目已经积累 5 套实验、7000+ 次回测，单策略层面能找到的"边际更优"已经很有限：

- v2 / trainval / third_set 三套评估口径下，7 个 `rsi_reversion` 策略全部稳健（Sharpe 0.67–1.26）
- 2 个高收益 `factor_combo`（8c248 / cba7）收益漂亮但暴露问题严重，归因报告显示 30–60% 的年化来自行业/风格 beta
- 再开 supervisor 跑 6000 次迭代，边际收益已明显递减（见 `experiments/enriched_factor_rebuild_trainval_v1/research_notes.md` 的 family summary）

但**单策略 → 组合**这一层还没做过。从文献与实盘经验看，多策略组合几乎总是能改善 Sharpe / Calmar / MaxDD，尤其是当候选策略相关性低、暴露分散时。

## Suggestion

用现有 best 候选做策略组合实验，至少包含 3 种组合方式：

1. **等权组合**：每个策略资金均分。
2. **倒数波动率加权**：低波动率策略给高权重（`w_i ∝ 1/σ_i`）。
3. **Risk Parity**：通过优化求解每个策略权重 `w_i`，使每个策略对组合波动率的边际贡献相等（`w_i · ∂σ/∂w_i = const`）。

回测范围：2021-2026，weekly 调仓，参数与 v2 一致（portfolio_size=10, min_holdings=5, costs 0.0003/0.0005/0.0005, impact 0.03）。

输入候选集：
- 7 个稳健 RSI（v2 ∩ trainval ∩ third_set 交集，fingerprint 见 `reports/walk_forward_third_check/summary.csv`）
- 2 个高收益 factor_combo（`8c248b7a8a6a527e`、`cba7b0470d7dbcf9`），作为对照

## Rationale

- **价值密度最高**：复用现有 best_strategies.jsonl，0 新数据、0 新搜索，1 天能跑出结果
- **Ensemble 几乎不会输**：单策略最差情况是组合退化为其中一只，Sharpe / MDD 通常优于均值
- **能验证已有 best 的稳健性**：如果组合 Sharpe 显著高于所有单策略，说明现有候选确实是"独立 alpha"；如果组合不如最好单策略，说明候选之间相关性太高、没有真正的分散价值
- **为后续组合优化铺路**：先有组合回测引擎，才能谈 Markowitz / Black-Litterman

## Impact

- **Code**：新建 `quant_agent/ensemble.py`，实现 3 种权重方案 + 组合回测；CLI 加 `ensemble` 子命令；可能要把 `quant_agent/cli.py`（当前 951 行）拆 `cli/` 子包
- **Data**：不需新数据
- **Experiments**：在 `experiments/` 下新建目录 `ensemble_v1/`，复用 `ExperimentStore` 记录 ideas / results / best
- **Reports**：产出 `reports/ensemble/ensemble_report.md`，包含单策略 vs 组合对比表 + 子周期切片
- **Trading**：暂无直接影响；为后续实盘组合铺路

## Verification

1. **回测可重跑**：脚本化，新数据进来后能复现
2. **单元测试**：组合权重归一化（`sum(w) = 1`）、Risk Parity 收敛性
3. **对比报告必须包含**：
   - 每个组合方案的年化 / Sharpe / MaxDD / Calmar
   - 组合 vs 最好单策略的 Sharpe 提升幅度
   - 五个子周期（2021/2022/2023/2024/2025-26）的切片表现
   - 组合相关性矩阵（看候选策略之间的真实分散度）
4. **回归测试**：`python3 -m unittest tests.test_smoke tests.test_backtest_constraints` 必须通过
5. **结论可证伪**：必须明确给出"组合是否值得做"、"哪类策略适合放一起"——而不是只给数据

## Risks

- **回测开销**：9 个策略 × 5 年日线 × weekly 调仓，回测一次大约几十秒到几分钟；3 种组合 × 多周期切片可能跑十几分钟级别
- **过拟合组合权重**：Risk Parity 权重本身可能在样本内最优、样本外失效；建议用同一周期数据做样本内拟合，再用不同窗口验证
- **相关性被低估**：现有 best 都是从同一搜索过程挑出来的，候选之间的相关性可能比表面上高；要在报告里说明这点
- **组合 ≠ 实盘**：组合回测假设所有子策略的资金同时分配；实盘里资金调度、订单时序、信号冲突都会拖累表现——这点要在报告里诚实标注

## Related Evidence

- 现状：`reports/project_status_2026-07-05.md` §关键发现、§决策建议
- 稳健 RSI 列表：`reports/walk_forward_third_check/summary.csv`
- 高收益候选归因：`reports/neutralization/report.md`（8c248 / cba7 暴露分析）
- 搜索饱和证据：`experiments/enriched_factor_rebuild_trainval_v1/research_notes.md` family summary
- 现有评估能力：`quant_agent/evaluation.py` 的 walk_forward / rank_walk_forward

## Notes for Reviewer

- 这是 P0，建议 Execution Agent 优先处理
- 不需要新数据、新搜索，纯粹是"已有产物的二次利用"
- 如果 Review Agent 想砍预算，至少保留等权 + Risk Parity 两种；倒数波动率加权可以延后