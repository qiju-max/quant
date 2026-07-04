# Research Notes

- Total experiments: 6010
- Best fingerprint: `6a0f58a493ad15c2`
- Best annualized return: 27.33%
- Best max drawdown: -23.96%
- Best quality fingerprint: `6a0f58a493ad15c2`

## Strategy Family Summary

| Kind | Count | Avg Annualized | Best Annualized | Avg Sharpe | Avg Max Drawdown | Avg Turnover | Avg Cash | Avg Quality |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| rsi_reversion | 800 | 9.45% | 19.79% | 0.572 | -27.96% | 5.08% | 27.43% | -0.077 |
| factor_combo | 4342 | 7.68% | 27.33% | 0.456 | -26.91% | 3.99% | 18.36% | -0.081 |
| breakout | 191 | -6.47% | -0.22% | -0.273 | -42.11% | 3.79% | 49.56% | -0.549 |
| ma_cross | 372 | -9.10% | 2.54% | -0.161 | -57.07% | 4.53% | 11.17% | -0.588 |
| volume_momentum | 305 | -17.58% | 1.26% | -0.524 | -70.24% | 6.69% | 16.37% | -0.862 |

## Top Strategies

| Rank | Fingerprint | Kind | Annualized | Excess | Max Drawdown | Sharpe | Turnover | Cash | Quality |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | `6a0f58a493ad15c2` | factor_combo | 27.33% | 27.94% | -23.96% | 1.194 | 5.31% | 10.92% | 0.324 |
| 2 | `291352dc7f95fc38` | factor_combo | 27.26% | 27.88% | -23.96% | 1.193 | 5.33% | 10.92% | 0.323 |
| 3 | `e9c02d0a53ea71eb` | factor_combo | 27.24% | 27.86% | -23.96% | 1.191 | 5.31% | 10.92% | 0.322 |
| 4 | `a1edee4e746dbe51` | factor_combo | 27.18% | 27.79% | -23.96% | 1.190 | 5.33% | 10.92% | 0.321 |
| 5 | `ac7a219d62ec0507` | factor_combo | 27.00% | 27.62% | -23.96% | 1.181 | 5.26% | 10.51% | 0.319 |
| 6 | `03e376d451c22826` | factor_combo | 27.00% | 27.62% | -23.96% | 1.181 | 5.26% | 10.51% | 0.319 |
| 7 | `da7b2ed6b4031eda` | factor_combo | 27.04% | 27.66% | -23.96% | 1.181 | 5.31% | 10.90% | 0.319 |
| 8 | `96e155ebd8fcd699` | factor_combo | 26.92% | 27.53% | -23.96% | 1.178 | 5.26% | 10.51% | 0.318 |
| 9 | `470af25090a1dce3` | factor_combo | 26.92% | 27.53% | -23.96% | 1.178 | 5.26% | 10.51% | 0.318 |
| 10 | `6b24ee3a98a62e6e` | factor_combo | 26.92% | 27.53% | -23.96% | 1.178 | 5.26% | 10.51% | 0.318 |

## Weak Areas

- factor_combo: 767 weak experiments, avg annualized -4.68%.
- ma_cross: 371 weak experiments, avg annualized -9.13%.
- volume_momentum: 304 weak experiments, avg annualized -17.64%.
- breakout: 191 weak experiments, avg annualized -6.47%.
- rsi_reversion: 102 weak experiments, avg annualized 3.71%.

## Next Search Bias

- Explore local mutations around `rsi_reversion`; avg quality -0.077, best annualized 19.79%.
- Explore local mutations around `factor_combo`; avg quality -0.081, best annualized 27.33%.
- Explore local mutations around `breakout`; avg quality -0.549, best annualized -0.22%.
- Penalize sparse-signal variants; 938 experiments kept more than 50% average cash.
- Keep a random exploration sleeve to avoid overfitting to early winners.
