# Strategy Report: cb41ad2c1fc6e4b5

## Strategy

- Kind: `factor_combo`
- Thesis: 组合因子：按 0.1*breakout_strength(202) + 2.31*low_volatility(121) + 1.01*reversal(91) + 1.32*rsi_low(26) - min_score(0.017) 计算分数，选择分数靠前股票。
- Params: `{"factors": [{"name": "breakout_strength", "weight": 0.1, "window": 202}, {"name": "low_volatility", "weight": 2.31, "window": 121}, {"name": "reversal", "weight": 1.01, "window": 91}, {"name": "rsi_low", "weight": 1.32, "window": 26}], "min_score": 0.017}`

## Backtest Summary

- Period: 2021-06-21 to 2026-06-18
- Symbols: 302
- Portfolio size: 10
- Minimum holdings: 5
- Max turnover rate: 50.00%
- Minimum trade volume: 100000.0
- Rebalance frequency: weekly
- Annualized return: 20.89%
- Total return: 148.66%
- Max drawdown: -21.16%
- Sharpe: 1.329
- Win rate: 56.94%
- Trade count: 504
- Average turnover: 8.31%
- Average cash ratio: 46.36%
- Benchmark annualized return: 
- Excess annualized return: 21.51%
- Worst drawdown period: 2023-08-04 to 2024-02-05 (-21.16%)

## Data Assumptions

- Sources: tushare
- Adjustments: none
- Metadata coverage: 302 symbols, 2021-06-21 to 2026-06-18

## Trading Assumptions

- Commission rate: 0.03%
- Stamp tax rate: 0.05%
- Slippage rate: 0.05%
- Volume participation: 10.00%
- Impact rate: 3.00%
- Blocked buys: 1
- Blocked sells: 1
- Blocked liquidity trades: 175
- Suspended/missing holding days: 8
- Cash days: 1118

## Benchmarks

| Benchmark | Total Return | Annualized | Excess Annualized |
| --- | ---: | ---: | ---: |
| 000300.SH | -2.92% | -0.62% | 21.51% |
| 000852.SH | 25.87% | 4.91% | 15.98% |
| 000905.SH | 29.31% | 5.50% | 15.39% |

## Calendar Returns

| Year | Return |
| --- | ---: |
| 2021 | 0.00% |
| 2022 | 33.83% |
| 2023 | -3.03% |
| 2024 | 40.10% |
| 2025 | 26.33% |
| 2026 | 6.88% |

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
| 2022-04 | 2.26% |
| 2022-05 | 7.26% |
| 2022-06 | 3.96% |
| 2022-07 | 0.22% |
| 2022-08 | 1.32% |
| 2022-09 | -2.65% |
| 2022-10 | 5.92% |
| 2022-11 | 9.49% |
| 2022-12 | 0.03% |
| 2023-01 | 3.74% |
| 2023-02 | -0.11% |
| 2023-03 | -1.89% |
| 2023-04 | -6.97% |
| 2023-05 | -0.97% |
| 2023-06 | 6.31% |
| 2023-07 | 2.50% |
| 2023-08 | -1.62% |
| 2023-09 | -0.57% |
| 2023-10 | -4.57% |
| 2023-11 | -0.40% |
| 2023-12 | -0.49% |
| 2024-01 | -8.60% |
| 2024-02 | 14.09% |
| 2024-03 | 7.03% |
| 2024-04 | -4.33% |
| 2024-05 | 5.87% |
| 2024-06 | -16.33% |
| 2024-07 | 13.87% |
| 2024-08 | -3.45% |
| 2024-09 | 19.98% |
| 2024-10 | 5.63% |
| 2024-11 | 4.19% |
| 2024-12 | -0.26% |
| 2025-01 | 3.11% |
| 2025-02 | 3.92% |
| 2025-03 | 0.60% |
| 2025-04 | -1.34% |
| 2025-05 | 2.39% |
| 2025-06 | 3.44% |
| 2025-07 | 4.49% |
| 2025-08 | 4.04% |
| 2025-09 | -1.85% |
| 2025-10 | 0.04% |
| 2025-11 | -0.63% |
| 2025-12 | -0.93% |
| 2026-01 | 6.82% |
| 2026-02 | -0.02% |
| 2026-03 | -2.02% |
| 2026-04 | 6.11% |
| 2026-05 | -0.75% |
| 2026-06 | -2.61% |

## Example Trades

| Symbol | Entry Date | Entry Price | Exit Date | Exit Price | Return | Reason |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 000155 | 2022-04-25 | 15.0966 | 2022-05-05 | 16.6833 | 10.51% | rebalance_exit |
| 000831 | 2022-04-25 | 23.0253 | 2022-05-05 | 22.9133 | -0.49% | rebalance_exit |
| 000564 | 2022-04-25 | 1.0111 | 2022-05-05 | 1.1082 | 9.60% | rebalance_exit |
| 002074 | 2022-04-25 | 26.0286 | 2022-05-09 | 26.9967 | 3.72% | rebalance_exit |
| 002139 | 2022-05-05 | 7.9087 | 2022-05-16 | 9.1254 | 15.38% | rebalance_exit |
| 000012 | 2022-05-05 | 5.6362 | 2022-05-23 | 6.1801 | 9.65% | rebalance_exit |
| 000650 | 2022-05-16 | 6.2969 | 2022-05-23 | 6.0503 | -3.92% | rebalance_exit |
| 000537 | 2022-05-09 | 10.2913 | 2022-05-23 | 13.129 | 27.57% | rebalance_exit |
| 002157 | 2022-05-16 | 5.6362 | 2022-05-23 | 5.9405 | 5.40% | rebalance_exit |
| 002008 | 2022-04-25 | 28.7316 | 2022-05-23 | 29.8222 | 3.80% | rebalance_exit |
| 000589 | 2022-05-16 | 4.0244 | 2022-05-30 | 4.2132 | 4.69% | rebalance_exit |
| 000949 | 2022-05-09 | 3.4238 | 2022-05-30 | 3.6342 | 6.15% | rebalance_exit |

## Notes

- This report is generated from local backtest artifacts.
- It is a research record, not investment advice.
