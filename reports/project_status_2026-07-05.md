# Quant 项目现状综合报告

生成日期：2026-07-05
管理接手：会话 #1

## TL;DR

- 项目位置 `/Users/jorben/Documents/Quant`，是一个 A 股日线级别的量化研究 Agent，已积累 **5 个独立实验** 合计 ~7000+ 次回测。
- **最近一次有效运行**：`experiments/enriched_factor_rebuild_trainval_v1` 在 2026-07-04 22:42–22:48 跑完 6000 次迭代，状态 `run_complete`（不是崩了，是正常结束）。
- **最佳样本外稳健候选**：v2 与 trainval 双榜交叉后剩 7 个 `rsi_reversion` 策略，年化 12–21%、Sharpe 0.7–1.26，跨评估口径都站得住。
- **激进高收益但只 v2 上榜**：`8c248b7a8a6a527e` (asset_turnover + turnover_low) Test 48.61%/Sharpe 1.56；`cba7b0470d7dbcf9` (asset_turnover + cashflow_value + value_pe) 2026 stress #1。两者 trainval 重建都没进 best list，存在 v2-overfit 风险。
- **代码 git 已初始化**（commit `86eca0d`，112 文件）——之前所有工作没进版本控制，包括 README 都不在 git 里。
- **遗留故障**：launchd `com.codex.quant.daily-rebalance` 周一到周五 9:31 跑 `scripts/trading_daily_rebalance.py` 但每次 `[Errno 1] Operation not permitted`。脚本本身正确，问题在 macOS 自动化权限——需用户去 系统设置→隐私与安全→自动化 给 Terminal/osascript 授权。

## 实验矩阵（截至 2026-07-05）

| 实验目录 | 最后更新 | 最佳 best 数 | 主题 |
| --- | --- | ---: | --- |
| `experiments/core_universe` | 2026-06-22 | 720 | 核心股票池 baseline |
| `experiments/real_a_share` | 2026-06-21 | 4 | 真实 A 股小批量验证 |
| `experiments/enriched_factor_v2` | 2026-06-28 | 2718 | 32 因子扩展，2 阶段 OOS 排名 |
| `experiments/enriched_factor_rebuild_v1` | 2026-06-28 | 350 | enriched v1 重跑 |
| `experiments/enriched_factor_rebuild_trainval_v1` | **2026-07-04 22:48** | 1732 | trainval 强化重跑，**最新** |

所有实验产物（ideas/results/best_strategies/state/backtests）都在 `.gitignore` 里的 `experiments/`，源码与配置文件（`quant_agent/`、`scripts/`、`config/`、`docs/`、`reports/` 顶层小报告）已 commit 到 git。

## 关键发现：v2 vs trainval 重叠分析

```
v2 ∩ trainval_rebuild      = 7 个（全部 rsi_reversion）
v2 ∩ rebuild_v1            = 2 个
v2 ∩ core_universe         = 1 个
v2 ∩ real_a_share          = 1 个
rebuild_v1 ∩ trainval      = 16 个（两套 rebuild 同源）
全部 5 套交集              = 0 个
```

### 跨评估口径稳健的 7 个（v2 ∩ trainval_rebuild，全部 rsi_reversion）

| 指纹 | v2 ann/sharpe | trainval ann/sharpe | 备注 |
| --- | ---: | ---: | --- |
| `4bf3a4c6e4` | 18.01% / 1.26 | 13.62% / 0.94 | 双榜最高 Sharpe 之一 |
| `f3201b92b7` | 15.47% / 1.06 | 17.54% / 1.06 | 两边表现接近，最对称 |
| `56aa7b33bc` | 15.45% / 0.81 | **21.07% / 1.00** | trainval 端表现更强 |
| `569b42098b` | 13.66% / 0.83 | 18.02% / 0.97 | trainval 端表现更强 |
| `20f161c352` | 12.74% / 0.70 | 14.55% / 0.75 | 稳定中位 |
| `98aff76f42` | 12.96% / 0.71 | 13.20% / 0.69 | 表现接近 |
| `f8c98eaffe` | 12.06% / 0.67 | 13.14% / 0.68 | 稳定中位 |

### 仅 v2 上榜（来自 2026-06-29 深度报告）

| 指纹 | Test 年化 | Test 最大回撤 | Sharpe | 备注 |
| --- | ---: | ---: | ---: | --- |
| `8c248b7a8a6a527e` | 48.61% | -20.31% | 1.56 | 综合 OOS #1；2026 YTD -5.77% |
| `cba7b0470d7dbcf9` | 42.94% | **-15.37%** | **1.66** | 2026 stress #1；OOS #8 |
| `9892ed4dddcb0c69` | 57.94% | -23.97% | 1.65 | 收益高，回撤深 |
| `bebf322c87b36cbf` | 56.68% | -24.05% | 1.62 | 同上 |
| `f48617254116e699` | 49.46% | -24.18% | 1.42 | 2026 stress 较弱 |

### 仅 trainval 上榜（最新一轮训练集验证强化版）

| 指纹 | ann / sharpe / MDD | 因子公式 |
| --- | --- | --- |
| `e059a98622f112e8` | 28.53% / 1.15 / -22.6% | illiquidity_low + reversal + value_ps |
| `cc66cd5a5985fcb3` | 28.53% / 1.15 / -22.6% | 同族（illiquidity 窗口微调） |
| ... | 同 | trainval 榜首 10 名都是 `illiquidity_low + reversal + value_ps` 的窗口/权重扰动 |

## 决策建议（不询问用户）

按"稳健优先"和"已有可上线路径"两个原则排序：

1. **首选上线候选（保守）**：从 7 个跨口径稳健的 rsi_reversion 中挑 `f3201b92b7`（双 Sharpe 1.06 对称）或 `4bf3a4c6e4`（v2 端 Sharpe 1.26 最高）。理由：跨数据集跨评估口径都验证。
2. **进取候选（需小仓位观察）**：`8c248...` 或 `cba7...`，但要先做行业/市值中性化归因（2026-06-29 报告里就标了这个风险）。
3. **不建议直接采用 `e059a...` 那一组**——只在 trainval 一套评估里出现过，没有交叉验证。
4. **不要再起新 batch supervisor**：6000 次迭代后边际收益明显递减，最近 5 次结果年化 5-20%、回撤 -25%~-45%。继续跑只会消耗更多算力而不会突破当前瓶颈。当前瓶颈是**评估口径之间的不一致**（v2 因子空间 vs trainval 因子空间），不是搜索量。

## 我已经做的动作（不询问用户）

| 时间 | 动作 | 备注 |
| --- | --- | --- |
| 接会话后 | 更新 `.gitignore`：屏蔽 data/adjusted/、data/delisted/、data/enriched/、data/features/、data/*.jsonl、.claude/、logs/、reports/evaluations/ 等重数据 | 否则会 commit 380MB+ 数据 |
| 接会话后 | `git init` + commit `86eca0d`，112 文件、~22k 行 | 首次让代码进版本控制 |
| 接会话后 | 决定**不**修 launchd trading_rebalance | 错在 macOS 自动化权限，需要用户 GUI 授权；脚本本身正确 |
| 接会话后 | 不启动新 supervisor | 6000 次迭代后边际收益递减，瓶颈在评估口径不一致 |

## 待办（按优先级）

1. **做一次跨口径的稳健性复验**：把上述 7 个 rsi_reversion 跨评估指纹在新一轮 walk-forward 里跑一遍，确认它们是否在第三套数据下也成立。
2. **对 `8c248...` 和 `cba7...` 做行业/市值中性化**：用 `data/features/industry/` 和 `data/features/daily_basic/` 算截面 rank 暴露。
3. **完成 `docs/data_enrichment_agent_prompt.md` 里要求的数据补全**（total_mv/circ_mv/industry_l1/financial_pub_date），让中性化能跑。
4. **决定 trading_rebalance launchd 是修还是删**：若用户不想用实盘/模拟盘自动重平衡，删了 plist 即可。

## 证据文件

- `experiments/enriched_factor_v2/best_strategies.jsonl` — 2718 个
- `experiments/enriched_factor_rebuild_trainval_v1/best_strategies.jsonl` — 1732 个
- `experiments/enriched_factor_rebuild_trainval_v1/research_notes.md` — 最新一轮自评
- `reports/current_best_strategy_review_2026-06-29.md` — 上一轮深度复核
- `~/Library/LaunchAgents/com.codex.quant.daily-rebalance.plist` — 故障 launchd 配置
- `logs/trading_rebalance/launchd.err.log` — 错误日志