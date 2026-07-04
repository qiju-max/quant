# Strategy Report: 5fc735df207acbec

## Strategy

- Kind: `factor_combo`
- Thesis: 组合因子：按 1.4*momentum(102) + 0.51*value_pe(1) - min_score(0.037) 计算分数，选择分数靠前股票。
- Params: `{"factors": [{"name": "momentum", "weight": 1.4, "window": 102}, {"name": "value_pe", "weight": 0.51, "window": 1}], "min_score": 0.037}`

## Backtest Summary

- Period: 2021-06-21 to 2025-06-18
- Symbols: 319
- Portfolio size: 10
- Minimum holdings: 5
- Max turnover rate: 50.00%
- Minimum trade volume: 100000.0
- Rebalance frequency: weekly
- Annualized return: -19.59%
- Total return: -56.68%
- Max drawdown: -61.72%
- Sharpe: -0.686
- Win rate: 26.77%
- Trade count: 127
- Average turnover: 2.52%
- Average cash ratio: 11.42%
- Benchmark annualized return: 
- Excess annualized return: -12.73%
- Worst drawdown period: 2021-12-03 to 2025-04-08 (-61.72%)

## Data Assumptions

- No data sidecar metadata was available; verify adjustment and source assumptions before trusting production results.

## Trading Assumptions

- Commission rate: 0.03%
- Stamp tax rate: 0.05%
- Slippage rate: 0.05%
- Volume participation: 10.00%
- Impact rate: 3.00%
- Blocked buys: 4
- Blocked sells: 955
- Blocked liquidity trades: 0
- Suspended/missing holding days: 29
- Cash days: 148

## Benchmarks

| Benchmark | Total Return | Annualized | Excess Annualized |
| --- | ---: | ---: | ---: |
| 000300.SH | -23.88% | -6.86% | -12.73% |
| 000852.SH | -11.95% | -3.26% | -16.33% |
| 000905.SH | -14.33% | -3.95% | -15.64% |

## Calendar Returns

| Year | Return |
| --- | ---: |
| 2021 | -6.01% |
| 2022 | -20.28% |
| 2023 | -6.90% |
| 2024 | -21.49% |
| 2025 | -20.02% |

## Monthly Returns

| Month | Return |
| --- | ---: |
| 2021-06 | 0.00% |
| 2021-07 | 0.00% |
| 2021-08 | 0.00% |
| 2021-09 | 0.00% |
| 2021-10 | 0.00% |
| 2021-11 | 3.41% |
| 2021-12 | -9.65% |
| 2022-01 | -13.26% |
| 2022-02 | 5.11% |
| 2022-03 | 0.47% |
| 2022-04 | -6.50% |
| 2022-05 | 2.24% |
| 2022-06 | -1.58% |
| 2022-07 | -2.51% |
| 2022-08 | -6.44% |
| 2022-09 | -5.87% |
| 2022-10 | 0.05% |
| 2022-11 | 9.25% |
| 2022-12 | -7.49% |
| 2023-01 | 6.77% |
| 2023-02 | 2.62% |
| 2023-03 | -5.66% |
| 2023-04 | -3.27% |
| 2023-05 | -3.44% |
| 2023-06 | 1.77% |
| 2023-07 | -0.86% |
| 2023-08 | -4.26% |
| 2023-09 | -3.24% |
| 2023-10 | -3.88% |
| 2023-11 | 3.14% |
| 2023-12 | -3.41% |
| 2024-01 | -9.04% |
| 2024-02 | 9.15% |
| 2024-03 | 1.61% |
| 2024-04 | 5.37% |
| 2024-05 | -2.93% |
| 2024-06 | -8.29% |
| 2024-07 | -6.83% |
| 2024-08 | -9.97% |
| 2024-09 | 17.53% |
| 2024-10 | -2.83% |
| 2024-11 | -7.99% |
| 2024-12 | -14.12% |
| 2025-01 | -7.60% |
| 2025-02 | 2.64% |
| 2025-03 | -9.27% |
| 2025-04 | -8.90% |
| 2025-05 | -2.56% |
| 2025-06 | 2.02% |

## Example Trades

| Symbol | Entry Date | Entry Price | Exit Date | Exit Price | Return | Reason |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 000887 | 2021-11-29 | 19.5068 | 2021-12-13 | 20.4974 | 5.08% | rebalance_exit |
| 000519 | 2021-11-22 | 29.8966 | 2021-12-20 | 25.1603 | -15.84% | rebalance_exit |
| 000812 | 2021-12-20 | 12.0113 | 2021-12-27 | 9.8673 | -17.85% | rebalance_exit |
| 000829 | 2021-11-22 | 21.9513 | 2022-01-04 | 18.1448 | -17.34% | rebalance_exit |
| 000723 | 2021-11-29 | 13.2535 | 2022-01-10 | 15.9478 | 20.33% | rebalance_exit |
| 000519 | 2022-01-04 | 26.46 | 2022-01-10 | 22.4462 | -15.17% | rebalance_exit |
| 002015 | 2021-11-29 | 17.7245 | 2022-01-17 | 16.9757 | -4.22% | rebalance_exit |
| 000400 | 2021-11-29 | 26.762 | 2022-01-17 | 23.4954 | -12.21% | rebalance_exit |
| 000792 | 2021-11-22 | 28.0308 | 2022-01-17 | 30.1517 | 7.57% | rebalance_exit |
| 000681 | 2022-01-10 | 23.5996 | 2022-02-07 | 17.3219 | -26.60% | rebalance_exit |
| 000422 | 2021-11-22 | 23.7274 | 2022-02-07 | 15.5239 | -34.57% | rebalance_exit |
| 000887 | 2022-01-17 | 22.6731 | 2022-02-07 | 19.2193 | -15.23% | rebalance_exit |

## Notes

- This report is generated from local backtest artifacts.
- It is a research record, not investment advice.
