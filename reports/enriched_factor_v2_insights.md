# Research Notes

- Total experiments: 800
- Best fingerprint: `0426cc9876f55bdd`
- Best annualized return: 19.44%
- Best max drawdown: -28.04%
- Best quality fingerprint: `824e4499c7adb4bc`

## Strategy Family Summary

| Kind | Count | Avg Annualized | Best Annualized | Avg Sharpe | Avg Max Drawdown | Avg Turnover | Avg Cash | Avg Quality |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| rsi_reversion | 180 | 10.81% | 19.44% | 0.619 | -28.73% | 5.52% | 22.83% | -0.046 |
| factor_combo | 415 | 5.19% | 17.84% | 0.382 | -29.18% | 5.39% | 14.31% | -0.136 |
| breakout | 65 | -5.70% | -1.14% | -0.242 | -40.29% | 3.38% | 53.08% | -0.530 |
| ma_cross | 72 | -9.19% | -1.17% | -0.162 | -57.13% | 4.47% | 11.11% | -0.590 |
| volume_momentum | 68 | -16.65% | -2.61% | -0.490 | -69.20% | 6.61% | 16.86% | -0.839 |

## Top Strategies

| Rank | Fingerprint | Kind | Annualized | Excess | Max Drawdown | Sharpe | Turnover | Cash | Quality |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | `824e4499c7adb4bc` | rsi_reversion | 18.36% | 18.97% | -15.01% | 1.289 | 1.64% | 47.75% | 0.179 |
| 2 | `a701885f31627b88` | factor_combo | 15.38% | 15.99% | -17.97% | 0.774 | 2.40% | 4.31% | 0.169 |
| 3 | `3b6fd3c44ea9d730` | factor_combo | 14.80% | 15.41% | -17.89% | 0.908 | 6.98% | 11.05% | 0.146 |
| 4 | `1ee1d92a88e5e7be` | factor_combo | 14.66% | 15.28% | -17.89% | 0.902 | 6.98% | 11.16% | 0.143 |
| 5 | `3bed664ffc17cbeb` | factor_combo | 14.59% | 15.20% | -17.89% | 0.897 | 6.98% | 10.89% | 0.142 |
| 6 | `0426cc9876f55bdd` | rsi_reversion | 19.44% | 20.05% | -28.04% | 0.967 | 5.55% | 16.20% | 0.141 |
| 7 | `6a0fcbe73db90a5c` | factor_combo | 14.54% | 15.16% | -17.89% | 0.895 | 6.98% | 11.02% | 0.140 |
| 8 | `b2b737a00e67064b` | factor_combo | 14.63% | 15.24% | -18.47% | 0.902 | 6.90% | 10.55% | 0.140 |
| 9 | `401c53f992eafc2c` | factor_combo | 14.48% | 15.09% | -17.89% | 0.891 | 6.98% | 10.93% | 0.139 |
| 10 | `cbb2cbf9bf98640e` | rsi_reversion | 19.27% | 19.89% | -28.04% | 0.959 | 5.56% | 16.09% | 0.138 |

## Weak Areas

- factor_combo: 112 weak experiments, avg annualized -3.70%.
- ma_cross: 72 weak experiments, avg annualized -9.19%.
- volume_momentum: 68 weak experiments, avg annualized -16.65%.
- breakout: 65 weak experiments, avg annualized -5.70%.
- rsi_reversion: 16 weak experiments, avg annualized 4.87%.

## Next Search Bias

- Explore local mutations around `rsi_reversion`; avg quality -0.046, best annualized 19.44%.
- Explore local mutations around `factor_combo`; avg quality -0.136, best annualized 17.84%.
- Explore local mutations around `breakout`; avg quality -0.530, best annualized -1.14%.
- Penalize sparse-signal variants; 61 experiments kept more than 50% average cash.
- Keep a random exploration sleeve to avoid overfitting to early winners.
