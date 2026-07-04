# Strategy Report: bebf322c87b36cbf

## Strategy

- Kind: `factor_combo`
- Thesis: 组合因子：按 1.0*asset_turnover(1) + 1.23*value_pb(1) - min_score(0.181) 计算分数，选择分数靠前股票。
- Params: `{"factors": [{"name": "asset_turnover", "weight": 1.0, "window": 1}, {"name": "value_pb", "weight": 1.23, "window": 1}], "min_score": 0.181}`

## Backtest Summary

- Period: 2021-06-21 to 2026-06-18
- Symbols: 302
- Portfolio size: 10
- Minimum holdings: 5
- Max turnover rate: 50.00%
- Minimum trade volume: 100000.0
- Rebalance frequency: weekly
- Annualized return: 14.65%
- Total return: 92.77%
- Max drawdown: -24.05%
- Sharpe: 0.771
- Win rate: 62.50%
- Trade count: 40
- Average turnover: 0.58%
- Average cash ratio: 55.54%
- Benchmark annualized return: 
- Excess annualized return: 15.26%
- Worst drawdown period: 2026-03-02 to 2026-06-08 (-24.05%)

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
- Blocked sells: 22
- Blocked liquidity trades: 0
- Suspended/missing holding days: 26
- Cash days: 687

## Benchmarks

| Benchmark | Total Return | Annualized | Excess Annualized |
| --- | ---: | ---: | ---: |
| 000300.SH | -2.92% | -0.62% | 15.26% |
| 000852.SH | 25.87% | 4.91% | 9.74% |
| 000905.SH | 29.31% | 5.50% | 9.15% |

## Calendar Returns

| Year | Return |
| --- | ---: |
| 2021 | 0.00% |
| 2022 | 0.00% |
| 2023 | 0.00% |
| 2024 | 16.65% |
| 2025 | 54.25% |
| 2026 | 7.96% |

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
| 2024-03 | -1.50% |
| 2024-04 | 1.29% |
| 2024-05 | -1.01% |
| 2024-06 | -6.88% |
| 2024-07 | -5.14% |
| 2024-08 | -2.63% |
| 2024-09 | 30.98% |
| 2024-10 | 0.04% |
| 2024-11 | 4.44% |
| 2024-12 | -6.14% |
| 2025-01 | -1.38% |
| 2025-02 | 7.74% |
| 2025-03 | 3.54% |
| 2025-04 | -5.72% |
| 2025-05 | -2.41% |
| 2025-06 | 6.69% |
| 2025-07 | 0.86% |
| 2025-08 | 14.47% |
| 2025-09 | 1.66% |
| 2025-10 | -0.24% |
| 2025-11 | -1.79% |
| 2025-12 | 4.01% |
| 2026-01 | 20.59% |
| 2026-02 | 10.68% |
| 2026-03 | -16.57% |
| 2026-04 | 6.53% |
| 2026-05 | -13.04% |
| 2026-06 | 4.27% |

## Example Trades

| Symbol | Entry Date | Entry Price | Exit Date | Exit Price | Return | Reason |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 000750 | 2024-03-18 | 3.4223 | 2024-03-25 | 3.3255 | -2.83% | rebalance_exit |
| 300750 | 2024-03-25 | 173.5684 | 2024-04-01 | 180.9638 | 4.26% | rebalance_exit |
| 000063 | 2024-03-18 | 27.7955 | 2024-04-01 | 26.889 | -3.26% | rebalance_exit |
| 002080 | 2024-03-25 | 14.4084 | 2024-04-01 | 14.672 | 1.83% | rebalance_exit |
| 000795 | 2024-03-18 | 5.4357 | 2024-04-01 | 5.4881 | 0.96% | rebalance_exit |
| 002056 | 2024-03-18 | 13.6042 | 2024-04-01 | 13.1168 | -3.58% | rebalance_exit |
| 000810 | 2024-03-25 | 11.5225 | 2024-04-08 | 10.459 | -9.23% | rebalance_exit |
| 000521 | 2024-04-15 | 8.3137 | 2024-04-29 | 8.6329 | 3.84% | rebalance_exit |
| 000960 | 2024-04-15 | 15.9852 | 2024-04-29 | 16.1235 | 0.86% | rebalance_exit |
| 000898 | 2024-04-15 | 2.5128 | 2024-04-29 | 2.4361 | -3.05% | rebalance_exit |
| 000822 | 2024-03-25 | 6.5804 | 2024-04-29 | 6.7103 | 1.97% | rebalance_exit |
| 000927 | 2024-04-08 | 2.5723 | 2024-05-06 | 2.6145 | 1.64% | rebalance_exit |

## Notes

- This report is generated from local backtest artifacts.
- It is a research record, not investment advice.
