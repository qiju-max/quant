# Strategy Report: f1d009afedc8a6f2

## Strategy

- Kind: `factor_combo`
- Thesis: 组合因子：按 0.73*asset_turnover(1) + 0.89*value_pb(1) + 1.3*value_pe(1) - min_score(0.367) 计算分数，选择分数靠前股票。
- Params: `{"factors": [{"name": "asset_turnover", "weight": 0.73, "window": 1}, {"name": "value_pb", "weight": 0.89, "window": 1}, {"name": "value_pe", "weight": 1.3, "window": 1}], "min_score": 0.367}`

## Backtest Summary

- Period: 2021-06-21 to 2025-06-18
- Symbols: 302
- Portfolio size: 10
- Minimum holdings: 5
- Max turnover rate: 50.00%
- Minimum trade volume: 100000.0
- Rebalance frequency: weekly
- Annualized return: 2.12%
- Total return: 8.37%
- Max drawdown: -31.22%
- Sharpe: 0.206
- Win rate: 50.00%
- Trade count: 82
- Average turnover: 1.59%
- Average cash ratio: 0.27%
- Benchmark annualized return: 
- Excess annualized return: 8.98%
- Worst drawdown period: 2021-09-13 to 2022-04-26 (-31.22%)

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
- Blocked sells: 232
- Blocked liquidity trades: 0
- Suspended/missing holding days: 40
- Cash days: 10

## Benchmarks

| Benchmark | Total Return | Annualized | Excess Annualized |
| --- | ---: | ---: | ---: |
| 000300.SH | -23.88% | -6.86% | 8.98% |
| 000852.SH | -11.95% | -3.26% | 5.38% |
| 000905.SH | -14.33% | -3.95% | 6.07% |

## Calendar Returns

| Year | Return |
| --- | ---: |
| 2021 | -5.48% |
| 2022 | -12.63% |
| 2023 | -1.78% |
| 2024 | 14.48% |
| 2025 | 14.45% |

## Monthly Returns

| Month | Return |
| --- | ---: |
| 2021-06 | 2.01% |
| 2021-07 | -10.74% |
| 2021-08 | 5.27% |
| 2021-09 | -2.43% |
| 2021-10 | -9.19% |
| 2021-11 | 1.54% |
| 2021-12 | 2.87% |
| 2022-01 | -7.07% |
| 2022-02 | 0.58% |
| 2022-03 | -6.24% |
| 2022-04 | -9.91% |
| 2022-05 | 5.75% |
| 2022-06 | 4.03% |
| 2022-07 | -1.51% |
| 2022-08 | -1.68% |
| 2022-09 | -8.35% |
| 2022-10 | 1.68% |
| 2022-11 | 7.28% |
| 2022-12 | -6.41% |
| 2023-01 | 6.37% |
| 2023-02 | 4.64% |
| 2023-03 | -3.64% |
| 2023-04 | -4.67% |
| 2023-05 | -5.19% |
| 2023-06 | 2.15% |
| 2023-07 | 7.65% |
| 2023-08 | -3.77% |
| 2023-09 | -3.02% |
| 2023-10 | -6.05% |
| 2023-11 | -0.90% |
| 2023-12 | -2.29% |
| 2024-01 | -4.62% |
| 2024-02 | 12.95% |
| 2024-03 | -1.97% |
| 2024-04 | 3.92% |
| 2024-05 | -0.90% |
| 2024-06 | -9.41% |
| 2024-07 | -4.03% |
| 2024-08 | -2.30% |
| 2024-09 | 25.45% |
| 2024-10 | -7.53% |
| 2024-11 | 3.06% |
| 2024-12 | -5.38% |
| 2025-01 | 3.89% |
| 2025-02 | 8.16% |
| 2025-03 | 2.94% |
| 2025-04 | -5.22% |
| 2025-05 | -2.30% |
| 2025-06 | 2.89% |

## Example Trades

| Symbol | Entry Date | Entry Price | Exit Date | Exit Price | Return | Reason |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 000060 | 2021-06-28 | 4.2354 | 2021-07-12 | 4.5111 | 6.51% | rebalance_exit |
| 000402 | 2021-06-28 | 6.6616 | 2021-09-06 | 6.788 | 1.90% | rebalance_exit |
| 000006 | 2021-06-28 | 4.7805 | 2021-11-01 | 3.9778 | -16.79% | rebalance_exit |
| 000069 | 2021-06-22 | 7.4838 | 2021-11-08 | 5.8257 | -22.16% | rebalance_exit |
| 000065 | 2021-06-28 | 7.4427 | 2022-04-18 | 7.2543 | -2.53% | rebalance_exit |
| 000063 | 2022-04-18 | 21.0147 | 2022-04-25 | 20.958 | -0.27% | rebalance_exit |
| 000012 | 2022-04-25 | 5.4443 | 2022-06-20 | 6.3108 | 15.92% | rebalance_exit |
| 000425 | 2021-06-22 | 5.3421 | 2022-10-17 | 4.195 | -21.47% | rebalance_exit |
| 000402 | 2022-06-20 | 5.6637 | 2022-10-31 | 4.6723 | -17.50% | rebalance_exit |
| 000039 | 2021-06-22 | 10.1299 | 2022-10-31 | 6.4091 | -36.73% | rebalance_exit |
| 000063 | 2022-10-31 | 20.1928 | 2022-11-14 | 22.6486 | 12.16% | rebalance_exit |
| 000065 | 2022-10-31 | 7.4237 | 2023-02-13 | 9.9676 | 34.27% | rebalance_exit |

## Notes

- This report is generated from local backtest artifacts.
- It is a research record, not investment advice.
