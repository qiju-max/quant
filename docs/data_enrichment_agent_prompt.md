# 数据补充 Agent 提示词

你在 `/Users/jorben/Documents/Quant` 项目中工作。目标是补充下一阶段量化因子需要的数据字段，并保证现有回测/策略搜索可以直接读取。

## 背景

当前项目已经能读取 `data/enriched/daily_qfq_ext/{symbol}.csv`，并通过 `quant_agent/data.py` 映射到 `DailyBar`。现有字段包括日线行情、成交额、换手、估值、ST、涨跌停、指数成员、ROE、利润率、成长、杠杆、现金流质量、资产周转等。

当前策略因子池已扩到 32 个搜索因子，但仍缺 3 类关键数据：

1. 市值/规模数据：用于小市值、大市值、流通市值、规模中性化。
2. 行业分类数据：用于行业内 rank、行业中性化、行业暴露审计。
3. Point-in-time 财报可得日期：用于确认财务字段不使用未来信息。

## 任务

请补充数据流水线，让每个 `data/enriched/daily_qfq_ext/{symbol}.csv` 至少新增以下字段：

- `total_mv`: 总市值，建议来自 Tushare `daily_basic.total_mv`。
- `circ_mv`: 流通市值，建议来自 Tushare `daily_basic.circ_mv`。
- `free_share` 或 `float_share`: 自由流通股本/流通股本，如数据源可得。
- `industry_l1`: 一级行业名称，优先申万一级。
- `industry_code_l1`: 一级行业代码。
- `financial_pub_date`: 当前交易日可使用的最新财报发布日期。
- `financial_report_date`: 当前交易日可使用的最新财报报告期。

如果 Tushare 权限不足，请优先复用项目已有的：

- `data/features/daily_basic/{symbol}.csv`
- `data/features/industry/industry_map.csv`
- `data/features/financial/{profit,growth,balance,cash_flow,operation}/{symbol}.csv`

## 实现要求

- 保持 point-in-time：某个交易日只能合并 `pubDate <= trade_date` 的财务记录。
- 行业字段可以是静态映射，但需要在 `.meta.json` 里说明来源和更新时间。
- 市值字段按交易日合并，不能只用最新值回填历史。
- 更新 `quant_agent/models.py` 的 `DailyBar`，加入新增字段。
- 更新 `quant_agent/data.py` 的 CSV 读取映射，兼容驼峰/下划线字段名。
- 如果新增生成脚本，放在 `scripts/` 或 `quant_agent/data_sources.py` 的既有数据流水线风格中。
- 增加或更新测试，覆盖至少一个 symbol 的字段读取和 point-in-time 财务发布日期逻辑。

## 验收

运行以下命令应通过：

```bash
python3 -m unittest tests.test_smoke
python3 -m unittest tests.test_backtest_constraints
```

并用一个本地样例文件验证：

```bash
python3 - <<'PY'
from pathlib import Path
from quant_agent.data import load_daily_csv

path = Path("data/enriched/daily_qfq_ext/000001.csv")
bars = load_daily_csv(path)
last = bars[-1]
print(last.date, last.amount, last.turnover, getattr(last, "total_mv", None), getattr(last, "circ_mv", None), getattr(last, "industry_l1", None), getattr(last, "financial_pub_date", None))
PY
```

输出中 `total_mv`、`circ_mv`、`industry_l1`、`financial_pub_date` 不应全为空。

## 完成后说明

请汇报：

- 新增了哪些字段。
- 字段来源分别是什么。
- 是否存在权限不足或覆盖率不足。
- 样例 symbol 的非空覆盖率。
- 是否确认财务字段按 point-in-time 合并。
