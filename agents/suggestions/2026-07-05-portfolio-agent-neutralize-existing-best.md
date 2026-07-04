# Suggestion: 中性化现有高收益 best 候选 — 在归因报告基础上做"治疗"而非只"诊断"

```yaml
suggestion_id: SUG-20260705-neutralize-existing-best
status: submitted
agent: portfolio-agent
created_at: 2026-07-05
area: portfolio
priority_hint: high
```

## Problem

`reports/neutralization/report.md` 已经把 2 个高收益 best 候选的暴露问题诊断清楚了：

- **`8c248b7a8a6a527e`** (asset_turnover + turnover_low, Test 48.6%)
  - 行业暴露 RED：有色金属占持仓 slot **42.69%**（universe 权重的 5.6 倍）
  - 仅覆盖 8 个申万一级行业，HHI 0.238 偏集中
  - 市值偏好 large+mega 合计 57%
  - **定性估计：30-60% 的 Test 年化来自"有色金属板块暴露 + 大盘周期风格"beta**

- **`cba7b0470d7dbcf9`** (asset_turnover + cashflow_value + value_pe, Test 42.9%)
  - 行业集中度较好（17 个行业），但仍有色金属 27.12%（universe 权的 3.6 倍）
  - mega+large 合计 52.5%，大盘偏好
  - 因子组合 IC 接近传统价值因子，增量信息有限
  - **定性估计：20-40% 的 Test 年化来自价值/红利因子的市场暴露**

但**只做了归因分析，没做"中性化版本"**。这两个候选的真假 alpha 比例未知，不能直接进实盘。

## Suggestion

按归因报告 §5 的方案改造两个策略，跑"中性化版本"回测：

### 改造 1：行业中性约束
- 选股时加硬约束：每个申万一级行业最多选 1-2 只（Top N = 10 时）
- 实现方式：在 `quant_agent/backtest.py` 的排序阶段后，加一个 `industry_cap` 过滤步骤
- 参数：每个行业的最大持仓数 `industry_max = 2`（或 1，更严格）

### 改造 2：市值五分位内 z-score
- 选股打分前，按当日 universe 的市值五分位（mini/small/mid/large/mega）做组内 z-score
- 实现方式：在 `generate_scores` 输出后、`run_backtest` 排序前，做截面分组标准化
- 数据依赖：需要 `data/features/daily_basic/{symbol}.csv` 的 `total_mv` 字段——已经在合并进 enriched（见 `b01f78a` commit）

### 改造 3：组合再平衡（可选）
- 在 Top N 选股时加一个最大换手率约束（已有 `max_turnover_rate` 参数），限制单次调仓换手

### 验证
对每个改造后的版本，输出：
- 改造前后年化 / Sharpe / MaxDD / Calmar 对比
- 暴露分析（重跑 `scripts/neutralization_analysis.py`，看 HHI、Entropy、行业占比变化）
- 因子贡献分解（如果可能：归因到"中性化移除的暴露收益" vs "保留的因子组合 alpha"）

## Rationale

- **直接对应已识别瓶颈**：`reports/project_status_2026-07-05.md` §待办 #2 明确"对 8c248 / cba7 做行业/市值中性化"
- **决定真伪**：改完之后如果年化降到 5% 以下，说明原策略 90% 都是 beta，没 alpha；如果还能保留 20%+，说明因子组合本身有真信号
- **为实盘铺路**：中性化版本才是可以上实盘的候选；原始版本只能作为对照基准
- **改造成本低**：归因报告已经做好分类、五分位阈值、行业映射；改造基本是参数化的事
- **可逆**：跑"原始版 vs 中性版"对照，不破坏原 best_strategies.jsonl

## Impact

- **Code**：
  - 修改 `quant_agent/backtest.py`：在选股阶段加 industry_cap 过滤 + 五分位内 z-score
  - 新增 `quant_agent/portfolio_constraints.py`（可选）：封装中性化逻辑
  - CLI 加 `--industry-cap` 和 `--market-cap-quintile-zscore` 参数
- **Data**：
  - 依赖 `data/features/daily_basic/` 的 `total_mv` 字段（已合并进 enriched）
  - 依赖 `data/features/industry/industry_map.csv`（申万一级映射）
- **Experiments**：
  - 新建 `experiments/enriched_factor_v2_neutralized/` 和 `experiments/enriched_factor_rebuild_trainval_v1_neutralized/`
  - 对 8c248 和 cba7 的 4 个版本（原版 / 行业中性 / 市值中性 / 双中性）分别跑回测
- **Reports**：产出 `reports/neutralization_v2/`，包含改造前后对比 + 暴露重分析
- **Trading**：暂无直接影响；中性化版本才是实盘候选

## Verification

1. **回测可重跑**：4 版本（原始 / 行业中性 / 市值中性 / 双中性）× 2 策略 = 8 次回测；脚本化
2. **关键指标**：
   - 改造前后年化下降幅度（理想：原始的 50-70% 保留 = 有 alpha；< 30% = 主要是 beta）
   - 行业 HHI 改善（目标 < 0.15）
   - mega+large 占比变化（目标降到 40-50% 接近 universe 自然分布）
3. **暴露重分析**：用 `scripts/neutralization_analysis.py` 对中性化版本再跑一次，确认暴露问题被解决
4. **回归测试**：`tests/test_backtest_constraints.py` 必须通过；不要破坏现有 best 候选的回测结果
5. **结论必须明确**：
   - 8c248 / cba7 是否还有真 alpha
   - 中性化版本是否值得做实盘候选
   - 如果不值得，原策略文档里要明确"仅作对照，不可实盘"

## Risks

- **过度中性化**：如果约束太严，可能把 alpha 也过滤掉；建议 4 版本对照（单独行业中性 / 单独市值中性 / 双中性）而不是直接上双中性
- **数据完备性**：`data/features/industry/` 和 `data/features/daily_basic/` 的覆盖率要确认；如果某些股票没行业映射或没市值数据，回测会自动跳过这些股票，要确认跳过比例可接受
- **回测成本**：8 次回测 × 5 年 weekly ≈ 30-60 分钟
- **误判**：中性化后收益下降也可能是因为"中性化约束改变了策略行为"而不是"原策略是 beta"；要保留原版作为对照
- **市值五分位的动态性**：五分位阈值应该按当日 universe 动态划分（已有逻辑），但要在不同市场状态下检验稳定性（如牛市 vs 熊市的五分位分布会变）

## Related Evidence

- 归因报告：`reports/neutralization/report.md`
- 缺失数据已补：`docs/data_enrichment_agent_prompt.md` 提到的 total_mv / industry_l1 已在 `b01f78a` commit 合并
- 待办条目：`reports/project_status_2026-07-05.md` §待办 #2
- 五分位阈值：归因报告 §策略 A 市值分布表（56/95/161/347 亿元）
- 行业映射：归因报告 §策略 A 行业分布表

## Notes for Reviewer

- 这是 P0（按价值密度），决策直接决定 8c248 / cba7 能不能进实盘讨论
- 实施 Agent 必须保留原版 best_strategies.jsonl 不变；新实验目录必须独立
- 如果用户对中性化版本感兴趣，扩展方向：再跑一次 SUG-20260705-rolling-walk-forward，看中性化版在不同窗口下是否仍稳健