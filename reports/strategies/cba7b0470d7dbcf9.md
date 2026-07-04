# Strategy Report: cba7b0470d7dbcf9

## Strategy

- Kind: `factor_combo`
- Thesis: 组合因子：按 1.39*asset_turnover(1) + 1.66*cashflow_value(1) + 1.66*value_pe(1) - min_score(0.441) 计算分数，选择分数靠前股票。
- Params: `{"factors": [{"name": "asset_turnover", "weight": 1.39, "window": 1}, {"name": "cashflow_value", "weight": 1.66, "window": 1}, {"name": "value_pe", "weight": 1.66, "window": 1}], "min_score": 0.441}`

## Backtest Summary

- Period: 2021-06-21 to 2026-06-18
- Symbols: 302
- Portfolio size: 10
- Minimum holdings: 5
- Max turnover rate: 50.00%
- Minimum trade volume: 100000.0
- Rebalance frequency: weekly
- Annualized return: 14.30%
- Total return: 90.01%
- Max drawdown: -18.72%
- Sharpe: 0.887
- Win rate: 59.26%
- Trade count: 81
- Average turnover: 1.26%
- Average cash ratio: 56.26%
- Benchmark annualized return: 
- Excess annualized return: 14.92%
- Worst drawdown period: 2024-05-20 to 2024-08-20 (-18.72%)

## Data Assumptions

- Sources: local_merge
- Adjustments: 
- Metadata coverage: 302 symbols, 2021-06-21 to 2026-06-18

## Trading Assumptions

- Commission rate: 0.03%
- Stamp tax rate: 0.05%
- Slippage rate: 0.05%
- Volume participation: 10.00%
- Impact rate: 3.00%
- Blocked buys: 0
- Blocked sells: 70
- Blocked liquidity trades: 0
- Suspended/missing holding days: 14
- Cash days: 709

## Benchmarks

| Benchmark | Total Return | Annualized | Excess Annualized |
| --- | ---: | ---: | ---: |
| 000300.SH | -2.92% | -0.62% | 14.92% |
| 000852.SH | 25.87% | 4.91% | 9.40% |
| 000905.SH | 29.31% | 5.50% | 8.80% |

## Calendar Returns

| Year | Return |
| --- | ---: |
| 2021 | 0.00% |
| 2022 | 0.00% |
| 2023 | 0.00% |
| 2024 | 22.06% |
| 2025 | 47.57% |
| 2026 | 6.68% |

## Monthly Returns

| Month | Return |
| --- | ---: |
| 2021-06 | 0.00% |
| 2021-07 | 0.00% |
| 2021-08 | 0.00% |
| 2021-09 | 0.00% |
| 2021-10 | 0.00% |
| 2021-11 | 0.00% |
| 2021-12 | 0.00% |
| 2022-01 | 0.00% |
| 2022-02 | 0.00% |
| 2022-03 | 0.00% |
| 2022-04 | 0.00% |
| 2022-05 | 0.00% |
| 2022-06 | 0.00% |
| 2022-07 | 0.00% |
| 2022-08 | 0.00% |
| 2022-09 | 0.00% |
| 2022-10 | 0.00% |
| 2022-11 | 0.00% |
| 2022-12 | 0.00% |
| 2023-01 | 0.00% |
| 2023-02 | 0.00% |
| 2023-03 | 0.00% |
| 2023-04 | 0.00% |
| 2023-05 | 0.00% |
| 2023-06 | 0.00% |
| 2023-07 | 0.00% |
| 2023-08 | 0.00% |
| 2023-09 | 0.00% |
| 2023-10 | 0.00% |
| 2023-11 | 0.00% |
| 2023-12 | 0.00% |
| 2024-01 | 0.00% |
| 2024-02 | 0.00% |
| 2024-03 | 0.00% |
| 2024-04 | 4.84% |
| 2024-05 | -1.70% |
| 2024-06 | -6.47% |
| 2024-07 | -2.96% |
| 2024-08 | -1.67% |
| 2024-09 | 24.48% |
| 2024-10 | -6.29% |
| 2024-11 | 12.06% |
| 2024-12 | -4.84% |
| 2025-01 | 5.27% |
| 2025-02 | 5.49% |
| 2025-03 | 2.65% |
| 2025-04 | -1.33% |
| 2025-05 | -2.78% |
| 2025-06 | 1.86% |
| 2025-07 | 6.97% |
| 2025-08 | 7.61% |
| 2025-09 | 6.19% |
| 2025-10 | -3.25% |
| 2025-11 | 0.04% |
| 2025-12 | 2.48% |
| 2026-01 | 9.67% |
| 2026-02 | 11.74% |
| 2026-03 | -7.71% |
| 2026-04 | -0.36% |
| 2026-05 | -5.16% |
| 2026-06 | -1.72% |

## Example Trades

| Symbol | Entry Date | Entry Price | Exit Date | Exit Price | Return | Reason |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 000612 | 2024-04-08 | 7.217 | 2024-04-15 | 7.3941 | 2.45% | rebalance_exit |
| 000927 | 2024-04-08 | 2.5723 | 2024-04-22 | 2.585 | 0.49% | rebalance_exit |
| 000528 | 2024-04-08 | 8.0881 | 2024-04-22 | 9.9886 | 23.50% | rebalance_exit |
| 300750 | 2024-04-08 | 184.8671 | 2024-04-22 | 179.8444 | -2.72% | rebalance_exit |
| 002056 | 2024-04-01 | 13.1522 | 2024-04-29 | 12.6029 | -4.18% | rebalance_exit |
| 000625 | 2024-04-22 | 15.9826 | 2024-05-06 | 13.9743 | -12.57% | rebalance_exit |
| 000878 | 2024-04-01 | 12.7042 | 2024-05-06 | 13.0662 | 2.85% | rebalance_exit |
| 002154 | 2024-04-15 | 5.4053 | 2024-06-17 | 5.5169 | 2.06% | rebalance_exit |
| 002103 | 2024-06-17 | 5.2157 | 2024-08-26 | 5.0319 | -3.52% | rebalance_exit |
| 000927 | 2024-05-06 | 2.6216 | 2024-09-02 | 2.388 | -8.91% | rebalance_exit |
| 002091 | 2024-04-29 | 6.49 | 2024-09-09 | 5.9518 | -8.29% | rebalance_exit |
| 000521 | 2024-04-08 | 8.3693 | 2024-10-28 | 8.5628 | 2.31% | rebalance_exit |

## Notes

- This report is generated from local backtest artifacts.
- It is a research record, not investment advice.
