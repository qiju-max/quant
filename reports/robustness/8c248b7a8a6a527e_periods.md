# Period Robustness: 8c248b7a8a6a527e

- Thesis: 组合因子：按 1.46*asset_turnover(1) + 0.55*turnover_low(1) - min_score(0.213) 计算分数，选择分数靠前股票。
- Params: `{"factors": [{"name": "asset_turnover", "weight": 1.46, "window": 1}, {"name": "turnover_low", "weight": 0.55, "window": 1}], "min_score": 0.213}`

| Period | Start | End | Ann. | Total | Excess | Max DD | Sharpe | Trades | Cash |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 2021-06-21 | 2026-06-18 | 15.10% | 96.43% | 15.71% | -21.29% | 0.82 | 97 | 55.36% |
| pre_financial_sparse | 2021-06-21 | 2024-03-08 | 0.00% | 0.00% | 12.92% | 0.00% | 0.00 | 0 | 100.00% |
| financial_available_2024 | 2024-03-11 | 2024-12-31 | 22.48% | 17.27% | 10.06% | -21.29% | 0.82 | 34 | 4.95% |
| calendar_2025 | 2025-01-02 | 2025-12-31 | 76.29% | 72.36% | 54.13% | -20.39% | 2.41 | 52 | 0.21% |
| calendar_2026_ytd | 2026-01-05 | 2026-06-18 | -5.77% | -2.51% | -17.19% | -20.31% | -0.01 | 28 | 1.85% |
| validation_like | 2024-06-19 | 2025-06-18 | 50.05% | 47.41% | 39.76% | -20.39% | 1.47 | 35 | 0.41% |
| test_like | 2025-06-19 | 2026-06-18 | 48.61% | 46.29% | 18.68% | -20.31% | 1.56 | 56 | 0.21% |

## Readout

- The strategy is mostly inactive before the financial fields become available, so full-period headline metrics understate the live factor regime.
- The strongest period is 2025; 2026 YTD should be watched because it is positive/negative depending on market regime and drawdown behavior.
- Use this report together with high-cost and monthly-rebalance robustness before treating this as a candidate strategy.
