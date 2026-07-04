# Quant Agent

一个面向 A 股日线数据的量化研究 Agent 骨架。它会不断生成因子/策略假设、避免重复实验、执行回测，并把每次尝试和较好策略的细节写入本地日志，方便长期自驱迭代。

## 目标

- 自动挖掘日线级别量化因子和策略组合。
- 记录每次实验思路、参数、指纹和结果，避免重复尝试完全相同的策略。
- 发现较好策略后，保存完整策略描述、总体回测指标和个股买卖点示例。
- 支持 checkpoint 和 supervisor 自动重启，降低长循环因为进程中断或 token/会话耗尽而停摆的风险。
- 支持多 Agent 协作：不同 Agent 可先在 `agents/suggestions/` 沉淀建议，再由 Review Agent 评估，由 Execution Agent 按优先级执行。

## 多 Agent 协作

项目新增 `agents/` 作为协作区，用来存放建议、评审和执行记录：

- `agents/suggestions/`: 不同 Agent 提出的原始建议。
- `agents/reviews/`: 整理/评估 Agent 的评审结论。
- `agents/execution/`: 被采纳建议的执行计划、改动摘要和验证结果。
- `agents/templates/`: 建议、评审、执行记录模板。

完整协作协议见 `docs/multi_agent_architecture.md`。核心原则是：建议先入池，评审后再执行；执行记录必须能回溯到建议和验证证据。

## 数据格式

把每只股票一个 CSV 放在 `data/daily/` 下，例如：

```csv
date,open,high,low,close,volume
2024-01-02,10.01,10.35,9.92,10.20,12345600
```

文件名会作为股票代码，例如 `600519.csv` 对应 `600519`。

## 快速开始

先生成一份演示数据：

```bash
python3 scripts/generate_sample_data.py
```

或者下载真实 A 股日线前复权数据：

```bash
python3 -m quant_agent.cli fetch --source both --start-date 20180101 --end-date 20260621 --limit 300
```

下载任务会写入：

- `data/fetch_manifest.jsonl`: 每只股票的成功、跳过、失败记录。
- `data/fetch_failures.jsonl`: 失败记录，方便后续重试。
- `data/daily/*.csv.meta.json`: 每个行情 CSV 的来源、复权口径和覆盖区间元数据。

再次执行同样命令时，已有 CSV 覆盖请求日期区间会自动跳过；如需强制重抓，加入 `--force`。

查看数据落库进度：

```bash
python3 -m quant_agent.cli data-status
```

如果只下载指定股票：

```bash
python3 -m quant_agent.cli fetch --source both --symbols 000001 600519 300750 --start-date 20180101 --end-date 20260621
```

如果用 Tushare 下载前复权数据，由于 `adj_factor` 可能存在较低频率限制，建议显式放慢：

```bash
python3 -m quant_agent.cli fetch --source tushare --adjust qfq --sleep-seconds 65 --limit 50
```

构建基础股票池：

```bash
python3 -m quant_agent.cli fetch-metadata --source both
python3 -m quant_agent.cli build-universe --min-trading-days 250 --as-of-date 2026-06-21
```

下载基准指数，例如沪深300：

```bash
python3 -m quant_agent.cli fetch-index --ts-code 000300.SH --start-date 20180101 --end-date 20260621
```

或者一次下载常用基准：沪深300、中证500、中证1000。

```bash
python3 -m quant_agent.cli fetch-benchmarks --start-date 20180101 --end-date 20260621
```

当前 Tushare `index_daily` 权限可能是 1 次/分钟，`fetch-benchmarks` 默认会放慢到 65 秒间隔。

使用股票池运行 Agent：

```bash
python3 -m quant_agent.cli run --iterations 50 --portfolio-size 10 --min-holdings 5 --max-turnover-rate 0.5 --min-trade-volume 100000 --volume-participation 0.1 --impact-rate 0.03 --universe-path data/universe.csv --rebalance-frequency weekly --benchmark-paths data/benchmarks/000300.SH.csv data/benchmarks/000905.SH.csv data/benchmarks/000852.SH.csv
```

运行 20 次实验：

```bash
python3 -m quant_agent.cli run --iterations 20 --portfolio-size 10 --rebalance-frequency weekly
```

查看较好策略：

```bash
python3 -m quant_agent.cli best
```

把当前最优策略按时间顺序切成 train/validation/test 三段复验：

```bash
python3 -m quant_agent.cli evaluate --portfolio-size 10
```

按滚动 train/validation/test 窗口复验历史候选，并用截面 rank 分数降低因子量纲影响：

```bash
python3 -m quant_agent.cli rank-walk-forward --data-dir data/enriched/daily_qfq_ext --experiment-dir experiments/enriched_factor_rebuild_trainval_v1 --candidate-pool 50 --limit 10 --portfolio-size 10 --rebalance-frequency weekly --score-normalization rank
```

当前本地数据大约覆盖 2021-06-21 到 2026-06-18，默认滚动窗口是 504/252/252 个交易日。等数据扩展到 2018 或更早后，可以把 `--train-days` 提高到 756 或更长。

生成当前最优策略报告：

```bash
python3 -m quant_agent.cli report
```

生成累计实验洞察：

```bash
python3 -m quant_agent.cli insights
```

查看长跑状态和心跳：

```bash
python3 -m quant_agent.cli status
```

启用自动重启 supervisor：

```bash
python3 -m quant_agent.cli supervise --iterations-per-run 50 --max-runs 100 --portfolio-size 10
```

## 产物

- `experiments/ideas.jsonl`: 每次尝试的思路、参数和去重指纹。
- `experiments/results.jsonl`: 每次回测指标。
- `experiments/best_strategies.jsonl`: 达到阈值的策略详情。
- `experiments/state.json`: Agent checkpoint，包含已尝试指纹和当前迭代计数。
- `experiments/heartbeat.json`: 当前/最近一次运行心跳。
- `experiments/supervisor_runs.jsonl`: supervisor 每批启动、完成、失败记录。
- `experiments/backtests/*.json`: 每个策略的详细回测，包含整体收益和个股买卖点示例。
- `experiments/reports/*.md`: promising 策略的 Markdown 报告。
- `experiments/research_notes.md`: 按策略族汇总的实验洞察和下一步搜索偏好。
- `data/universe.csv`: 基础过滤后的研究股票池。
- `data/universe.rejected.jsonl`: 被过滤股票及原因。

## 当前版本边界

这一版专注日线级别、长仓、单策略规则组合的自动探索，回测方式是基于上一交易日因子分数选 Top N 股票等权持有。当前已支持每日/每周/每月调仓、佣金/印花税/滑点拆分、涨停买不进、跌停卖不出、缺失行情持仓保留、现金仓位计入收益、基础成交量流动性约束、成交量参与率冲击成本，以及最小持仓数/最大换手率组合风控。Agent 的历史变异搜索已使用 quality score，而不是单纯追逐年化收益。真实 A 股生产使用前，还需要继续强化复权一致性、行业/市值中性化和更细的成交量冲击模型。

## 数据源

- AkShare: 使用 `stock_zh_a_hist(..., period="daily", adjust=...)` 下载日线。
- Tushare: 使用本地 `.env` 中的 `TUSHARE_TOKEN`；不复权走 `pro.daily()`，前复权/后复权走 `ts.pro_bar(..., adj=...)`。
- `--source both` 会优先尝试 Tushare，单票失败后回退 AkShare。

## 模拟仓网关

项目内置一个模型隔离的模拟仓网关，用于把大模型调用和券商模拟盘隔开。默认配置是 dry-run，不会向券商发送订单；接富途时需要本机已启动并登录 Futu OpenD。

初始化配置：

```bash
python3 -m quant_agent.cli trading-init-config
```

仓库只提交 `config/trading_gateway.example.json` 作为 dry-run 示例。真实的 `config/trading_gateway.json` 会被 `.gitignore` 排除；如果需要连接本机券商或模拟盘，请先复制示例配置到本地再修改：

```bash
cp config/trading_gateway.example.json config/trading_gateway.json
```

检查网关状态：

```bash
python3 -m quant_agent.cli trading-health
```

预览订单，只做白名单、资金、单笔金额、日内订单数和日内成交额检查：

```bash
python3 -m quant_agent.cli trading-preview --model-id model_a --symbol SZ.000001 --side buy --quantity 100 --price 10
```

提交订单：

```bash
python3 -m quant_agent.cli trading-submit --model-id model_a --symbol SZ.000001 --side buy --quantity 100 --price 10
```

要真正接入富途模拟盘，安装可选依赖后，只在本地未提交的 `config/trading_gateway.json` 里配置券商连接信息。代码层面所有富途下单都固定使用 `TrdEnv.SIMULATE`，模型只能看到网关维护的虚拟组合，不能直接访问底层券商账户。

```bash
python3 -m pip install '.[trading]'
```

JSON-lines 网关模式：

```bash
python3 -m quant_agent.cli trading-gateway-stdio
```

请求示例：

```json
{"id":"1","method":"preview_order","params":{"model_id":"model_a","symbol":"SZ.000001","side":"buy","quantity":100,"price":10}}
```
