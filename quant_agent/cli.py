import argparse
import json
from pathlib import Path
from typing import Optional

from .agent import QuantResearchAgent, supervise
from .config import get_config_value
from .data_audit import audit_data_store
from .data_sources import (
    build_enriched_daily_data,
    fetch_akshare_csindex_members,
    fetch_baostock_adjusted_daily,
    fetch_baostock_daily_ext,
    fetch_baostock_financials,
    fetch_baostock_index_members,
    fetch_baostock_industry,
    fetch_benchmark_indices,
    fetch_daily_data,
    fetch_delisted_stock_metadata,
    fetch_feature_data,
    fetch_index_data,
    fetch_stock_basic,
    generate_calculated_limits,
)
from .evaluation import evaluate_strategy, rank_oos_strategies, rank_stress_strategies, rank_walk_forward_strategies
from .insights import write_research_insights
from .memory import ExperimentStore, read_jsonl
from .reporting import write_strategy_report
from .trading.config import DEFAULT_CONFIG_PATH, write_default_config
from .trading.gateway import load_gateway_from_file, parse_order_request, _preview_to_dict
from .trading.stdio_server import serve as serve_trading_stdio
from .universe import build_universe, build_universe_with_delisted


DEFAULT_DATA_DIR = Path("data/daily")
DEFAULT_EXPERIMENT_DIR = Path("experiments")


def add_backtest_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--rebalance-frequency", choices=["daily", "weekly", "monthly"], default="daily")
    parser.add_argument("--commission-rate", type=float, default=0.0003)
    parser.add_argument("--stamp-tax-rate", type=float, default=0.0005)
    parser.add_argument("--slippage-rate", type=float, default=0.0005)
    parser.add_argument("--volume-participation", type=float, default=0.0)
    parser.add_argument("--impact-rate", type=float, default=0.0)
    parser.add_argument("--limit-up-threshold", type=float, default=0.098)
    parser.add_argument("--limit-down-threshold", type=float, default=0.098)
    parser.add_argument("--benchmark-path", type=Path)
    parser.add_argument("--benchmark-paths", nargs="*", type=Path)
    parser.add_argument("--min-holdings", type=int, default=1)
    parser.add_argument("--max-turnover-rate", type=float, default=2.0)
    parser.add_argument("--min-trade-volume", type=float, default=0.0)
    parser.add_argument("--score-normalization", choices=["none", "rank", "zscore"], default="none")


def main() -> None:
    parser = argparse.ArgumentParser(description="Self-iterating daily-bar quant research agent")
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser("run", help="Run agent iterations")
    run_parser.add_argument("--iterations", type=int, default=10)
    run_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    run_parser.add_argument("--experiment-dir", type=Path, default=DEFAULT_EXPERIMENT_DIR)
    run_parser.add_argument("--annualized-threshold", type=float, default=0.12)
    run_parser.add_argument("--max-drawdown-floor", type=float, default=-0.35)
    run_parser.add_argument("--portfolio-size", type=int, default=10)
    run_parser.add_argument("--start-date")
    run_parser.add_argument("--end-date")
    run_parser.add_argument("--universe-path", type=Path)
    add_backtest_args(run_parser)

    best_parser = sub.add_parser("best", help="Show top strategies")
    best_parser.add_argument("--limit", type=int, default=5)
    best_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    best_parser.add_argument("--experiment-dir", type=Path, default=DEFAULT_EXPERIMENT_DIR)
    best_parser.add_argument("--portfolio-size", type=int, default=10)
    best_parser.add_argument("--universe-path", type=Path)

    sup_parser = sub.add_parser("supervise", help="Keep restarting agent runs")
    sup_parser.add_argument("--iterations-per-run", type=int, default=50)
    sup_parser.add_argument("--max-runs", type=int, default=100)
    sup_parser.add_argument("--sleep-seconds", type=float, default=2.0)
    sup_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    sup_parser.add_argument("--experiment-dir", type=Path, default=DEFAULT_EXPERIMENT_DIR)
    sup_parser.add_argument("--portfolio-size", type=int, default=10)
    sup_parser.add_argument("--start-date")
    sup_parser.add_argument("--end-date")
    sup_parser.add_argument("--universe-path", type=Path)
    add_backtest_args(sup_parser)

    eval_parser = sub.add_parser("evaluate", help="Evaluate a discovered strategy on train/validation/test splits")
    eval_parser.add_argument("--fingerprint")
    eval_parser.add_argument("--portfolio-size", type=int, default=10)
    eval_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    eval_parser.add_argument("--experiment-dir", type=Path, default=DEFAULT_EXPERIMENT_DIR)
    eval_parser.add_argument("--universe-path", type=Path)
    eval_parser.add_argument("--output-path", type=Path)
    add_backtest_args(eval_parser)

    rank_oos_parser = sub.add_parser("rank-oos", help="Rank discovered strategies by train/validation/test robustness")
    rank_oos_parser.add_argument("--limit", type=int, default=10)
    rank_oos_parser.add_argument("--candidate-pool", type=int, default=50)
    rank_oos_parser.add_argument("--portfolio-size", type=int, default=10)
    rank_oos_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    rank_oos_parser.add_argument("--experiment-dir", type=Path, default=DEFAULT_EXPERIMENT_DIR)
    rank_oos_parser.add_argument("--universe-path", type=Path)
    rank_oos_parser.add_argument("--output-path", type=Path)
    rank_oos_parser.add_argument("--exclude-factors", nargs="*", default=[])
    rank_oos_parser.add_argument("--include-fingerprints", nargs="*", default=[])
    rank_oos_parser.add_argument("--previous-rank-path", type=Path, help="Reuse a compatible saved rank-oos JSON and only evaluate new candidates")
    add_backtest_args(rank_oos_parser)

    stress_rank_parser = sub.add_parser("stress-rank", help="Rank OOS candidates with an explicit stress period")
    stress_rank_parser.add_argument("--stress-start-date", required=True)
    stress_rank_parser.add_argument("--stress-end-date", required=True)
    stress_rank_parser.add_argument("--limit", type=int, default=10)
    stress_rank_parser.add_argument("--candidate-pool", type=int, default=50)
    stress_rank_parser.add_argument("--portfolio-size", type=int, default=10)
    stress_rank_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    stress_rank_parser.add_argument("--experiment-dir", type=Path, default=DEFAULT_EXPERIMENT_DIR)
    stress_rank_parser.add_argument("--universe-path", type=Path)
    stress_rank_parser.add_argument("--output-path", type=Path)
    stress_rank_parser.add_argument("--exclude-factors", nargs="*", default=[])
    stress_rank_parser.add_argument("--include-fingerprints", nargs="*", default=[])
    stress_rank_parser.add_argument("--oos-rank-path", type=Path, help="Reuse a saved rank-oos JSON instead of recomputing OOS candidates")
    add_backtest_args(stress_rank_parser)

    walk_forward_parser = sub.add_parser("rank-walk-forward", help="Rank discovered strategies across rolling OOS windows")
    walk_forward_parser.add_argument("--limit", type=int, default=10)
    walk_forward_parser.add_argument("--candidate-pool", type=int, default=50)
    walk_forward_parser.add_argument("--portfolio-size", type=int, default=10)
    walk_forward_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    walk_forward_parser.add_argument("--experiment-dir", type=Path, default=DEFAULT_EXPERIMENT_DIR)
    walk_forward_parser.add_argument("--universe-path", type=Path)
    walk_forward_parser.add_argument("--output-path", type=Path)
    walk_forward_parser.add_argument("--exclude-factors", nargs="*", default=[])
    walk_forward_parser.add_argument("--include-fingerprints", nargs="*", default=[])
    walk_forward_parser.add_argument("--train-days", type=int, default=504)
    walk_forward_parser.add_argument("--validation-days", type=int, default=252)
    walk_forward_parser.add_argument("--test-days", type=int, default=252)
    walk_forward_parser.add_argument("--step-days", type=int, default=126)
    add_backtest_args(walk_forward_parser)

    report_parser = sub.add_parser("report", help="Write a markdown report for a discovered strategy")
    report_parser.add_argument("--fingerprint")
    report_parser.add_argument("--experiment-dir", type=Path, default=DEFAULT_EXPERIMENT_DIR)
    report_parser.add_argument("--output-dir", type=Path)

    insights_parser = sub.add_parser("insights", help="Write aggregate research notes from experiment results")
    insights_parser.add_argument("--experiment-dir", type=Path, default=DEFAULT_EXPERIMENT_DIR)
    insights_parser.add_argument("--output-path", type=Path)

    status_parser = sub.add_parser("status", help="Show current agent checkpoint and heartbeat")
    status_parser.add_argument("--experiment-dir", type=Path, default=DEFAULT_EXPERIMENT_DIR)

    trading_init_parser = sub.add_parser("trading-init-config", help="Write a simulated trading gateway config")
    trading_init_parser.add_argument("--config-path", type=Path, default=DEFAULT_CONFIG_PATH)

    trading_health_parser = sub.add_parser("trading-health", help="Check the simulated trading gateway")
    trading_health_parser.add_argument("--config-path", type=Path, default=DEFAULT_CONFIG_PATH)

    trading_account_parser = sub.add_parser("trading-account", help="Show one model's virtual account")
    trading_account_parser.add_argument("--config-path", type=Path, default=DEFAULT_CONFIG_PATH)
    trading_account_parser.add_argument("--model-id", required=True)

    trading_preview_parser = sub.add_parser("trading-preview", help="Preview a simulated order with gateway risk checks")
    _add_trading_order_args(trading_preview_parser)

    trading_submit_parser = sub.add_parser("trading-submit", help="Submit a simulated order through the gateway")
    _add_trading_order_args(trading_submit_parser)

    trading_stdio_parser = sub.add_parser("trading-gateway-stdio", help="Run the JSON-lines trading gateway server")
    trading_stdio_parser.add_argument("--config-path", type=Path, default=DEFAULT_CONFIG_PATH)

    data_status_parser = sub.add_parser("data-status", help="Audit local market data download progress")
    data_status_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    data_status_parser.add_argument("--benchmark-dir", type=Path, default=Path("data/benchmarks"))
    data_status_parser.add_argument("--manifest-path", type=Path, default=Path("data/fetch_manifest.jsonl"))
    data_status_parser.add_argument("--failures-path", type=Path, default=Path("data/fetch_failures.jsonl"))
    data_status_parser.add_argument("--stock-basic-path", type=Path, default=Path("data/stock_basic.csv"))
    data_status_parser.add_argument("--universe-path", type=Path, default=Path("data/universe.csv"))

    fetch_parser = sub.add_parser("fetch", help="Fetch A-share daily data from AkShare/Tushare")
    fetch_parser.add_argument("--source", choices=["akshare", "tushare", "both"], default="both")
    fetch_parser.add_argument("--output-dir", type=Path, default=DEFAULT_DATA_DIR)
    fetch_parser.add_argument("--start-date", default="20180101")
    fetch_parser.add_argument("--end-date", default="20260621")
    fetch_parser.add_argument("--adjust", choices=["", "qfq", "hfq"], default="")
    fetch_parser.add_argument("--limit", type=int, default=100)
    fetch_parser.add_argument("--symbols", nargs="*")
    fetch_parser.add_argument("--sleep-seconds", type=float, default=0.25)
    fetch_parser.add_argument("--tushare-token")
    fetch_parser.add_argument("--force", action="store_true")
    fetch_parser.add_argument("--min-rows", type=int, default=80)

    baostock_ext_parser = sub.add_parser(
        "fetch-baostock-daily-ext",
        help="Fetch free BaoStock valuation/turnover/ST/trading-status daily fields",
    )
    baostock_ext_parser.add_argument("--output-dir", type=Path, default=Path("data/features/baostock_daily_ext"))
    baostock_ext_parser.add_argument("--start-date", default="20210621")
    baostock_ext_parser.add_argument("--end-date", default="20260618")
    baostock_ext_parser.add_argument("--symbols", nargs="*")
    baostock_ext_parser.add_argument("--universe-path", type=Path, default=Path("data/universe_core.csv"))
    baostock_ext_parser.add_argument("--limit", type=int, default=0)
    baostock_ext_parser.add_argument("--sleep-seconds", type=float, default=0.05)
    baostock_ext_parser.add_argument("--force", action="store_true")
    baostock_ext_parser.add_argument("--min-rows", type=int, default=80)

    baostock_adjusted_parser = sub.add_parser(
        "fetch-baostock-adjusted",
        help="Fetch free BaoStock adjusted OHLCV daily bars",
    )
    baostock_adjusted_parser.add_argument("--output-dir", type=Path)
    baostock_adjusted_parser.add_argument("--start-date", default="20210621")
    baostock_adjusted_parser.add_argument("--end-date", default="20260618")
    baostock_adjusted_parser.add_argument("--adjust", choices=["qfq", "hfq", "none"], default="hfq")
    baostock_adjusted_parser.add_argument("--symbols", nargs="*")
    baostock_adjusted_parser.add_argument("--universe-path", type=Path, default=Path("data/universe_core.csv"))
    baostock_adjusted_parser.add_argument("--limit", type=int, default=0)
    baostock_adjusted_parser.add_argument("--sleep-seconds", type=float, default=0.05)
    baostock_adjusted_parser.add_argument("--force", action="store_true")
    baostock_adjusted_parser.add_argument("--min-rows", type=int, default=80)

    baostock_industry_parser = sub.add_parser(
        "fetch-baostock-industry",
        help="Fetch free BaoStock CSRC industry classification",
    )
    baostock_industry_parser.add_argument(
        "--output-path", type=Path, default=Path("data/features/industry/baostock_industry.csv")
    )
    baostock_industry_parser.add_argument("--symbols", nargs="*")
    baostock_industry_parser.add_argument("--universe-path", type=Path, default=Path("data/universe_core.csv"))

    baostock_index_parser = sub.add_parser(
        "fetch-baostock-index-members",
        help="Fetch free BaoStock index members for HS300/ZZ500/SZ50",
    )
    baostock_index_parser.add_argument("--output-dir", type=Path, default=Path("data/features/index_members"))

    csindex_parser = sub.add_parser(
        "fetch-akshare-csindex-members",
        help="Fetch free CSI index constituents and weights from AKShare/CSIndex",
    )
    csindex_parser.add_argument("--output-dir", type=Path, default=Path("data/features/index_members"))
    csindex_parser.add_argument("--symbols", nargs="*", default=["000852"])

    baostock_fin_parser = sub.add_parser(
        "fetch-baostock-financials",
        help="Fetch free BaoStock quarterly financial indicators",
    )
    baostock_fin_parser.add_argument("--output-dir", type=Path, default=Path("data/features/financial"))
    baostock_fin_parser.add_argument("--years", nargs="*", type=int, default=[2021, 2022, 2023, 2024, 2025, 2026])
    baostock_fin_parser.add_argument("--quarters", nargs="*", type=int, default=[1, 2, 3, 4])
    baostock_fin_parser.add_argument("--symbols", nargs="*")
    baostock_fin_parser.add_argument("--universe-path", type=Path, default=Path("data/universe_core.csv"))
    baostock_fin_parser.add_argument("--limit", type=int, default=0)
    baostock_fin_parser.add_argument("--sleep-seconds", type=float, default=0.02)
    baostock_fin_parser.add_argument("--force", action="store_true")

    limits_parser = sub.add_parser(
        "generate-limits",
        help="Generate approximate daily limit-up/down prices from local free fields",
    )
    limits_parser.add_argument("--daily-ext-dir", type=Path, default=Path("data/features/baostock_daily_ext"))
    limits_parser.add_argument("--stock-basic-path", type=Path, default=Path("data/stock_basic.csv"))
    limits_parser.add_argument("--output-dir", type=Path, default=Path("data/features/limits/calculated"))
    limits_parser.add_argument("--universe-path", type=Path, default=Path("data/universe_core.csv"))

    enriched_parser = sub.add_parser(
        "build-enriched-daily",
        help="Merge adjusted prices, daily extension fields, and limit prices into daily CSVs",
    )
    enriched_parser.add_argument("--price-dir", type=Path, default=Path("data/adjusted/daily_qfq"))
    enriched_parser.add_argument("--daily-ext-dir", type=Path, default=Path("data/features/baostock_daily_ext"))
    enriched_parser.add_argument("--limits-dir", type=Path, default=Path("data/features/limits/calculated"))
    enriched_parser.add_argument("--index-members-dir", type=Path, default=Path("data/features/index_members"))
    enriched_parser.add_argument("--financial-dir", type=Path, default=Path("data/features/financial"))
    enriched_parser.add_argument("--daily-basic-dir", type=Path, default=Path("data/features/daily_basic"))
    enriched_parser.add_argument("--industry-dir", type=Path, default=Path("data/features/industry"))
    enriched_parser.add_argument("--output-dir", type=Path, default=Path("data/enriched/daily_qfq_ext"))
    enriched_parser.add_argument("--universe-path", type=Path, default=Path("data/universe_core.csv"))

    meta_parser = sub.add_parser("fetch-metadata", help="Fetch A-share stock metadata")
    meta_parser.add_argument("--source", choices=["akshare", "tushare", "both"], default="both")
    meta_parser.add_argument("--output-path", type=Path, default=Path("data/stock_basic.csv"))
    meta_parser.add_argument("--tushare-token")

    index_parser = sub.add_parser("fetch-index", help="Fetch benchmark index daily data")
    index_parser.add_argument("--ts-code", default="000300.SH")
    index_parser.add_argument("--output-path", type=Path)
    index_parser.add_argument("--start-date", default="20180101")
    index_parser.add_argument("--end-date", default="20260621")
    index_parser.add_argument("--source", choices=["tushare"], default="tushare")
    index_parser.add_argument("--tushare-token")

    benchmarks_parser = sub.add_parser("fetch-benchmarks", help="Fetch common benchmark index daily data")
    benchmarks_parser.add_argument("--output-dir", type=Path, default=Path("data/benchmarks"))
    benchmarks_parser.add_argument("--start-date", default="20180101")
    benchmarks_parser.add_argument("--end-date", default="20260621")
    benchmarks_parser.add_argument("--ts-codes", nargs="*", default=["000300.SH", "000905.SH", "000852.SH"])
    benchmarks_parser.add_argument("--source", choices=["tushare"], default="tushare")
    benchmarks_parser.add_argument("--sleep-seconds", type=float, default=65.0)
    benchmarks_parser.add_argument("--tushare-token")

    universe_parser = sub.add_parser("build-universe", help="Build a filtered research universe from local daily data")
    universe_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    universe_parser.add_argument("--output-path", type=Path, default=Path("data/universe.csv"))
    universe_parser.add_argument("--metadata-path", type=Path, default=Path("data/stock_basic.csv"))
    universe_parser.add_argument("--rejected-path", type=Path)
    universe_parser.add_argument("--source", choices=["akshare", "tushare", "both"], default="both")
    universe_parser.add_argument("--min-trading-days", type=int, default=250)
    universe_parser.add_argument("--min-avg-volume", type=float, default=0.0)
    universe_parser.add_argument("--min-list-days", type=int, default=250)
    universe_parser.add_argument("--max-stale-days", type=int)
    universe_parser.add_argument("--as-of-date")
    universe_parser.add_argument("--include-st", action="store_true")
    universe_parser.add_argument("--include-bj", action="store_true")
    universe_parser.add_argument("--refresh-metadata", action="store_true")
    universe_parser.add_argument("--offline", action="store_true", help="Build from local daily bars without fetching metadata")
    universe_parser.add_argument("--tushare-token")

    # --- 退市股数据抓取 ---
    delisted_parser = sub.add_parser("fetch-delisted", help="Fetch data for delisted A-share stocks to eliminate survivorship bias")
    delisted_parser.add_argument("--years-back", type=int, default=5, help="How many years back to include (default: 5)")
    delisted_parser.add_argument("--start-date", default="20210621")
    delisted_parser.add_argument("--end-date", default="20260618")
    delisted_parser.add_argument("--output-metadata-path", type=Path, default=Path("data/delisted/delisted_stock_basic.csv"))
    delisted_parser.add_argument("--price-dir", type=Path, default=Path("data/delisted/adjusted/daily_qfq"))
    delisted_parser.add_argument("--daily-ext-dir", type=Path, default=Path("data/delisted/ext"))
    delisted_parser.add_argument("--financial-dir", type=Path, default=Path("data/delisted/financial"))
    delisted_parser.add_argument("--limits-dir", type=Path, default=Path("data/delisted/limits"))
    delisted_parser.add_argument("--enriched-dir", type=Path, default=Path("data/delisted/enriched/daily_qfq_ext"))
    delisted_parser.add_argument("--sleep-seconds", type=float, default=0.05)
    delisted_parser.add_argument("--tushare-token")
    delisted_parser.add_argument("--skip-fetch", action="store_true", help="Skip daily/financial data fetch, only build enriched")
    delisted_parser.add_argument("--force", action="store_true")

    combined_universe_parser = sub.add_parser("build-universe-with-delisted", help="Build universe including both current and delisted stocks")
    combined_universe_parser.add_argument("--live-data-dir", type=Path, default=Path("data/enriched/daily_qfq_ext"))
    combined_universe_parser.add_argument("--delisted-data-dir", type=Path, default=Path("data/delisted/enriched/daily_qfq_ext"))
    combined_universe_parser.add_argument("--live-metadata-path", type=Path, default=Path("data/stock_basic.csv"))
    combined_universe_parser.add_argument("--delisted-metadata-path", type=Path, default=Path("data/delisted/delisted_stock_basic.csv"))
    combined_universe_parser.add_argument("--output-path", type=Path, default=Path("data/universe_with_delisted.csv"))
    combined_universe_parser.add_argument("--rejected-path", type=Path)
    combined_universe_parser.add_argument("--min-trading-days", type=int, default=250)
    combined_universe_parser.add_argument("--min-avg-volume", type=float, default=0.0)
    combined_universe_parser.add_argument("--exclude-st", action="store_true", default=True)
    combined_universe_parser.add_argument("--exclude-bj", action="store_true", default=True)

    # --- 扩展特征数据抓取 (P0) ---
    _add_feature_fetch_parser(
        sub, "fetch-daily-basic", "daily_basic",
        "抓取 Tushare daily_basic: pe_ttm/pb/ps/dv_ratio/total_mv/circ_mv 等估值和股本数据",
    )
    _add_feature_fetch_parser(
        sub, "fetch-adj-factor", "adj_factor",
        "抓取 Tushare adj_factor: 复权因子",
    )
    _add_feature_fetch_parser(
        sub, "fetch-price-ext", "daily_price_ext",
        "抓取扩展日线数据: pre_close/change/pct_chg/amount",
    )

    args = parser.parse_args()
    token = getattr(args, "tushare_token", None) or get_config_value("TUSHARE_TOKEN")
    if args.command == "run":
        agent = QuantResearchAgent(
            data_dir=args.data_dir,
            experiment_dir=args.experiment_dir,
            annualized_threshold=args.annualized_threshold,
            max_drawdown_floor=args.max_drawdown_floor,
            portfolio_size=args.portfolio_size,
            min_holdings=args.min_holdings,
            max_turnover_rate=args.max_turnover_rate,
            min_trade_volume=args.min_trade_volume,
            start_date=args.start_date,
            end_date=args.end_date,
            universe_path=args.universe_path,
            rebalance_frequency=args.rebalance_frequency,
            commission_rate=args.commission_rate,
            stamp_tax_rate=args.stamp_tax_rate,
            slippage_rate=args.slippage_rate,
            volume_participation=args.volume_participation,
            impact_rate=args.impact_rate,
            limit_up_threshold=args.limit_up_threshold,
            limit_down_threshold=args.limit_down_threshold,
            benchmark_path=args.benchmark_path,
            benchmark_paths=args.benchmark_paths,
            score_normalization=args.score_normalization,
        )
        agent.run(args.iterations)
        print(f"completed {args.iterations} iterations; state={args.experiment_dir / 'state.json'}")
    elif args.command == "best":
        agent = QuantResearchAgent(
            data_dir=args.data_dir,
            experiment_dir=args.experiment_dir,
            portfolio_size=args.portfolio_size,
            universe_path=args.universe_path,
        )
        print(json.dumps(agent.best(args.limit), ensure_ascii=False, indent=2))
    elif args.command == "supervise":
        supervise(
            data_dir=args.data_dir,
            experiment_dir=args.experiment_dir,
            iterations_per_run=args.iterations_per_run,
            max_runs=args.max_runs,
            sleep_seconds=args.sleep_seconds,
            portfolio_size=args.portfolio_size,
            min_holdings=args.min_holdings,
            max_turnover_rate=args.max_turnover_rate,
            min_trade_volume=args.min_trade_volume,
            start_date=args.start_date,
            end_date=args.end_date,
            universe_path=args.universe_path,
            rebalance_frequency=args.rebalance_frequency,
            commission_rate=args.commission_rate,
            stamp_tax_rate=args.stamp_tax_rate,
            slippage_rate=args.slippage_rate,
            volume_participation=args.volume_participation,
            impact_rate=args.impact_rate,
            limit_up_threshold=args.limit_up_threshold,
            limit_down_threshold=args.limit_down_threshold,
            benchmark_path=args.benchmark_path,
            benchmark_paths=args.benchmark_paths,
            score_normalization=args.score_normalization,
        )
    elif args.command == "evaluate":
        _emit_json(
            evaluate_strategy(
                data_dir=args.data_dir,
                experiment_dir=args.experiment_dir,
                fingerprint=args.fingerprint,
                portfolio_size=args.portfolio_size,
                min_holdings=args.min_holdings,
                max_turnover_rate=args.max_turnover_rate,
                min_trade_volume=args.min_trade_volume,
                universe_path=args.universe_path,
                rebalance_frequency=args.rebalance_frequency,
                commission_rate=args.commission_rate,
                stamp_tax_rate=args.stamp_tax_rate,
                slippage_rate=args.slippage_rate,
                volume_participation=args.volume_participation,
                impact_rate=args.impact_rate,
                limit_up_threshold=args.limit_up_threshold,
                limit_down_threshold=args.limit_down_threshold,
                benchmark_path=args.benchmark_path,
                benchmark_paths=args.benchmark_paths,
                score_normalization=args.score_normalization,
            ),
            args.output_path,
        )
    elif args.command == "rank-oos":
        _emit_json(
            rank_oos_strategies(
                data_dir=args.data_dir,
                experiment_dir=args.experiment_dir,
                limit=args.limit,
                candidate_pool=args.candidate_pool,
                portfolio_size=args.portfolio_size,
                min_holdings=args.min_holdings,
                max_turnover_rate=args.max_turnover_rate,
                min_trade_volume=args.min_trade_volume,
                universe_path=args.universe_path,
                rebalance_frequency=args.rebalance_frequency,
                commission_rate=args.commission_rate,
                stamp_tax_rate=args.stamp_tax_rate,
                slippage_rate=args.slippage_rate,
                volume_participation=args.volume_participation,
                impact_rate=args.impact_rate,
                limit_up_threshold=args.limit_up_threshold,
                limit_down_threshold=args.limit_down_threshold,
                benchmark_path=args.benchmark_path,
                benchmark_paths=args.benchmark_paths,
                exclude_factors=args.exclude_factors,
                include_fingerprints=args.include_fingerprints,
                score_normalization=args.score_normalization,
                previous_rank_path=args.previous_rank_path,
            ),
            args.output_path,
        )
    elif args.command == "stress-rank":
        _emit_json(
            rank_stress_strategies(
                data_dir=args.data_dir,
                experiment_dir=args.experiment_dir,
                stress_start_date=args.stress_start_date,
                stress_end_date=args.stress_end_date,
                limit=args.limit,
                candidate_pool=args.candidate_pool,
                portfolio_size=args.portfolio_size,
                min_holdings=args.min_holdings,
                max_turnover_rate=args.max_turnover_rate,
                min_trade_volume=args.min_trade_volume,
                universe_path=args.universe_path,
                rebalance_frequency=args.rebalance_frequency,
                commission_rate=args.commission_rate,
                stamp_tax_rate=args.stamp_tax_rate,
                slippage_rate=args.slippage_rate,
                volume_participation=args.volume_participation,
                impact_rate=args.impact_rate,
                limit_up_threshold=args.limit_up_threshold,
                limit_down_threshold=args.limit_down_threshold,
                benchmark_path=args.benchmark_path,
                benchmark_paths=args.benchmark_paths,
                exclude_factors=args.exclude_factors,
                include_fingerprints=args.include_fingerprints,
                score_normalization=args.score_normalization,
                oos_rank_path=args.oos_rank_path,
            ),
            args.output_path,
        )
    elif args.command == "rank-walk-forward":
        _emit_json(
            rank_walk_forward_strategies(
                data_dir=args.data_dir,
                experiment_dir=args.experiment_dir,
                limit=args.limit,
                candidate_pool=args.candidate_pool,
                portfolio_size=args.portfolio_size,
                min_holdings=args.min_holdings,
                max_turnover_rate=args.max_turnover_rate,
                min_trade_volume=args.min_trade_volume,
                universe_path=args.universe_path,
                rebalance_frequency=args.rebalance_frequency,
                commission_rate=args.commission_rate,
                stamp_tax_rate=args.stamp_tax_rate,
                slippage_rate=args.slippage_rate,
                volume_participation=args.volume_participation,
                impact_rate=args.impact_rate,
                limit_up_threshold=args.limit_up_threshold,
                limit_down_threshold=args.limit_down_threshold,
                benchmark_path=args.benchmark_path,
                benchmark_paths=args.benchmark_paths,
                exclude_factors=args.exclude_factors,
                include_fingerprints=args.include_fingerprints,
                score_normalization=args.score_normalization,
                train_days=args.train_days,
                validation_days=args.validation_days,
                test_days=args.test_days,
                step_days=args.step_days,
            ),
            args.output_path,
        )
    elif args.command == "report":
        path = write_strategy_report(
            experiment_dir=args.experiment_dir,
            fingerprint=args.fingerprint,
            output_dir=args.output_dir,
        )
        print(json.dumps({"report_path": str(path)}, ensure_ascii=False, indent=2))
    elif args.command == "insights":
        path = write_research_insights(
            experiment_dir=args.experiment_dir,
            output_path=args.output_path,
        )
        print(json.dumps({"insights_path": str(path)}, ensure_ascii=False, indent=2))
    elif args.command == "status":
        print(json.dumps(_status(args.experiment_dir), ensure_ascii=False, indent=2))
    elif args.command == "trading-init-config":
        path = write_default_config(args.config_path)
        print(json.dumps({"config_path": str(path)}, ensure_ascii=False, indent=2))
    elif args.command == "trading-health":
        gateway = load_gateway_from_file(args.config_path)
        print(json.dumps(gateway.health(), ensure_ascii=False, indent=2))
    elif args.command == "trading-account":
        gateway = load_gateway_from_file(args.config_path)
        print(json.dumps(gateway.account(args.model_id), ensure_ascii=False, indent=2))
    elif args.command == "trading-preview":
        gateway = load_gateway_from_file(args.config_path)
        print(json.dumps(_preview_to_dict(gateway.preview_order(_order_request_from_args(args))), ensure_ascii=False, indent=2))
    elif args.command == "trading-submit":
        gateway = load_gateway_from_file(args.config_path)
        print(json.dumps(gateway.submit_order(_order_request_from_args(args)), ensure_ascii=False, indent=2))
    elif args.command == "trading-gateway-stdio":
        serve_trading_stdio(args.config_path)
    elif args.command == "data-status":
        print(
            json.dumps(
                audit_data_store(
                    data_dir=args.data_dir,
                    benchmark_dir=args.benchmark_dir,
                    manifest_path=args.manifest_path,
                    failures_path=args.failures_path,
                    stock_basic_path=args.stock_basic_path,
                    universe_path=args.universe_path,
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.command == "fetch":
        summary = fetch_daily_data(
            source=args.source,
            output_dir=args.output_dir,
            start_date=args.start_date,
            end_date=args.end_date,
            adjust=args.adjust,
            limit=args.limit,
            symbols=args.symbols,
            sleep_seconds=args.sleep_seconds,
            tushare_token=args.tushare_token,
            force=args.force,
            min_rows=args.min_rows,
        )
        print(json.dumps(summary.__dict__, ensure_ascii=False, indent=2))
    elif args.command == "fetch-baostock-daily-ext":
        summary = fetch_baostock_daily_ext(
            output_dir=args.output_dir,
            start_date=args.start_date,
            end_date=args.end_date,
            symbols=args.symbols,
            universe_path=args.universe_path,
            limit=args.limit,
            sleep_seconds=args.sleep_seconds,
            force=args.force,
            min_rows=args.min_rows,
        )
        print(json.dumps(summary.__dict__, ensure_ascii=False, indent=2))
    elif args.command == "fetch-baostock-adjusted":
        output_dir = args.output_dir or Path("data/adjusted") / f"daily_{args.adjust}"
        summary = fetch_baostock_adjusted_daily(
            output_dir=output_dir,
            start_date=args.start_date,
            end_date=args.end_date,
            adjust=args.adjust,
            symbols=args.symbols,
            universe_path=args.universe_path,
            limit=args.limit,
            sleep_seconds=args.sleep_seconds,
            force=args.force,
            min_rows=args.min_rows,
        )
        print(json.dumps(summary.__dict__, ensure_ascii=False, indent=2))
    elif args.command == "fetch-baostock-industry":
        print(
            json.dumps(
                fetch_baostock_industry(
                    output_path=args.output_path,
                    universe_path=args.universe_path,
                    symbols=args.symbols,
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.command == "fetch-baostock-index-members":
        print(
            json.dumps(
                fetch_baostock_index_members(output_dir=args.output_dir),
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.command == "fetch-akshare-csindex-members":
        print(
            json.dumps(
                fetch_akshare_csindex_members(output_dir=args.output_dir, symbols=args.symbols),
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.command == "fetch-baostock-financials":
        print(
            json.dumps(
                fetch_baostock_financials(
                    output_dir=args.output_dir,
                    years=args.years,
                    quarters=args.quarters,
                    symbols=args.symbols,
                    universe_path=args.universe_path,
                    limit=args.limit,
                    sleep_seconds=args.sleep_seconds,
                    force=args.force,
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.command == "generate-limits":
        print(
            json.dumps(
                generate_calculated_limits(
                    daily_ext_dir=args.daily_ext_dir,
                    stock_basic_path=args.stock_basic_path,
                    output_dir=args.output_dir,
                    universe_path=args.universe_path,
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.command == "build-enriched-daily":
        print(
            json.dumps(
                build_enriched_daily_data(
                    price_dir=args.price_dir,
                    daily_ext_dir=args.daily_ext_dir,
                    limits_dir=args.limits_dir,
                    output_dir=args.output_dir,
                    universe_path=args.universe_path,
                    index_members_dir=args.index_members_dir,
                    financial_dir=args.financial_dir,
                    daily_basic_dir=args.daily_basic_dir,
                    industry_dir=args.industry_dir,
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.command == "fetch-metadata":
        print(
            json.dumps(
                fetch_stock_basic(
                    source=args.source,
                    output_path=args.output_path,
                    tushare_token=args.tushare_token,
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.command == "fetch-index":
        output_path = args.output_path or Path("data/benchmarks") / f"{args.ts_code}.csv"
        print(
            json.dumps(
                fetch_index_data(
                    ts_code=args.ts_code,
                    output_path=output_path,
                    start_date=args.start_date,
                    end_date=args.end_date,
                    source=args.source,
                    tushare_token=args.tushare_token,
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.command == "fetch-benchmarks":
        print(
            json.dumps(
                fetch_benchmark_indices(
                    output_dir=args.output_dir,
                    start_date=args.start_date,
                    end_date=args.end_date,
                    ts_codes=args.ts_codes,
                    source=args.source,
                    tushare_token=args.tushare_token,
                    sleep_seconds=args.sleep_seconds,
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.command in ("fetch-daily-basic", "fetch-adj-factor", "fetch-limits", "fetch-price-ext"):
        _handle_feature_fetch(args, token)
    elif args.command == "build-universe":
        summary = build_universe(
            data_dir=args.data_dir,
            output_path=args.output_path,
            metadata_path=args.metadata_path,
            rejected_path=args.rejected_path,
            source=args.source,
            min_trading_days=args.min_trading_days,
            min_avg_volume=args.min_avg_volume,
            min_list_days=args.min_list_days,
            max_stale_days=args.max_stale_days,
            as_of_date=args.as_of_date,
            exclude_st=not args.include_st,
            exclude_bj=not args.include_bj,
            refresh_metadata=args.refresh_metadata,
            offline=args.offline,
            tushare_token=args.tushare_token,
        )
        print(json.dumps(summary.__dict__, ensure_ascii=False, indent=2))
    elif args.command == "fetch-delisted":
        print("=== Step 1/6: Discovering delisted stocks ===", flush=True)
        meta_result = fetch_delisted_stock_metadata(
            output_path=args.output_metadata_path,
            years_back=args.years_back,
            tushare_token=args.tushare_token,
        )
        print(json.dumps(meta_result, ensure_ascii=False, indent=2))
        if meta_result.get("rows", 0) == 0:
            print("No delisted stocks found. Exiting.")
            return

        if args.skip_fetch:
            print("--skip-fetch set; stopping after metadata discovery.")
            return

        # Load symbols from delisted metadata
        delisted_symbols = []
        with open(args.output_metadata_path, newline="", encoding="utf-8") as f:
            import csv as _csv
            for row in _csv.DictReader(f):
                delisted_symbols.append(row["symbol"])

        print(f"\n=== Step 2/6: Fetching adjusted daily data for {len(delisted_symbols)} delisted stocks ===", flush=True)
        daily_result = fetch_baostock_adjusted_daily(
            symbols=delisted_symbols,
            output_dir=args.price_dir,
            start_date=args.start_date,
            end_date=args.end_date,
            sleep_seconds=args.sleep_seconds,
            force=args.force,
        )
        print(json.dumps(daily_result, ensure_ascii=False, indent=2))

        print(f"\n=== Step 3/6: Fetching daily ext data (PE/PB/PS/tradestatus) ===", flush=True)
        ext_result = fetch_baostock_daily_ext(
            symbols=delisted_symbols,
            output_dir=args.daily_ext_dir,
            start_date=args.start_date,
            end_date=args.end_date,
            sleep_seconds=args.sleep_seconds,
            force=args.force,
        )
        print(json.dumps(ext_result, ensure_ascii=False, indent=2))

        print(f"\n=== Step 4/6: Fetching quarterly financial data ===", flush=True)
        fin_result = fetch_baostock_financials(
            symbols=delisted_symbols,
            output_dir=args.financial_dir,
            sleep_seconds=args.sleep_seconds,
            force=args.force,
        )
        print(json.dumps(fin_result, ensure_ascii=False, indent=2))

        print(f"\n=== Step 5/6: Generating calculated limit prices ===", flush=True)
        limits_result = generate_calculated_limits(
            daily_ext_dir=args.daily_ext_dir,
            output_dir=args.limits_dir,
            stock_basic_path=args.output_metadata_path,
        )
        print(json.dumps(limits_result, ensure_ascii=False, indent=2))

        print(f"\n=== Step 6/6: Building enriched daily data ===", flush=True)
        enriched_result = build_enriched_daily_data(
            price_dir=args.price_dir,
            daily_ext_dir=args.daily_ext_dir,
            limits_dir=args.limits_dir,
            output_dir=args.enriched_dir,
            financial_dir=args.financial_dir,
        )
        print(json.dumps(enriched_result, ensure_ascii=False, indent=2))
        print("\nDelisted stock data pipeline complete.", flush=True)
        summary = build_universe_with_delisted(
            live_data_dir=args.live_data_dir,
            delisted_data_dir=args.delisted_data_dir,
            live_metadata_path=args.live_metadata_path,
            delisted_metadata_path=args.delisted_metadata_path,
            output_path=args.output_path,
            rejected_path=args.rejected_path,
            min_trading_days=args.min_trading_days,
            min_avg_volume=args.min_avg_volume,
            exclude_st=args.exclude_st,
            exclude_bj=args.exclude_bj,
        )
        print(json.dumps(summary.__dict__, ensure_ascii=False, indent=2))


def _add_feature_fetch_parser(
    subparsers, command: str, feature_name: str, help_text: str
) -> None:
    """注册扩展特征数据抓取子命令（按日期批量拉取模式）。"""
    p = subparsers.add_parser(command, help=help_text)
    p.add_argument("--symbols", nargs="*", help="指定股票代码（过滤范围，不指定则拉取全部 A 股）")
    p.add_argument("--universe-path", type=Path, help="股票池 CSV 路径 (default: data/universe_core.csv)")
    p.add_argument("--start-date", default="20210621")
    p.add_argument("--end-date", default="20260618")
    p.add_argument("--output-dir", type=Path)
    p.add_argument("--sleep-seconds", type=float, help="请求间隔秒数（覆盖默认值）")
    p.add_argument("--tushare-token")
    p.add_argument("--force", action="store_true", help="强制重新抓取（忽略日期 checkpoint）")
    p.add_argument("--limit", type=int, default=0, help="限制目标股票数量")
    p.add_argument("--max-dates", type=int, default=0, help="最多抓取天数（0=全部），用于小批量测试")
    p.set_defaults(feature_name=feature_name)


def _add_trading_order_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config-path", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--model-id", required=True)
    parser.add_argument("--symbol", required=True, help="Futu symbol, e.g. SZ.000001 or SH.600519")
    parser.add_argument("--side", choices=["buy", "sell"], required=True)
    parser.add_argument("--quantity", type=int, required=True)
    parser.add_argument("--price", type=float)
    parser.add_argument("--note", default="")


def _order_request_from_args(args) -> object:
    return parse_order_request(
        {
            "model_id": args.model_id,
            "symbol": args.symbol,
            "side": args.side,
            "quantity": args.quantity,
            "price": args.price,
            "note": args.note,
        }
    )


def _handle_feature_fetch(args, token: str) -> None:
    result = fetch_feature_data(
        feature_name=args.feature_name,
        output_dir=args.output_dir,
        start_date=args.start_date,
        end_date=args.end_date,
        symbols=args.symbols,
        universe_path=args.universe_path,
        limit=args.limit,
        sleep_seconds=args.sleep_seconds,
        tushare_token=token,
        force=args.force,
        max_dates=args.max_dates,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _status(experiment_dir: Path) -> dict:
    store = ExperimentStore(experiment_dir)
    state = store.load_state()
    heartbeat = {}
    if store.heartbeat_path.exists():
        heartbeat = json.loads(store.heartbeat_path.read_text(encoding="utf-8"))
    results = list(read_jsonl(store.results_path))
    supervisor = list(read_jsonl(store.supervisor_path))
    return {
        "experiment_dir": str(experiment_dir),
        "iteration": state.get("iteration", 0),
        "tried_count": len(state.get("tried_fingerprints", [])),
        "heartbeat": heartbeat,
        "last_result": state.get("last_result"),
        "result_count": len(results),
        "last_supervisor_event": supervisor[-1] if supervisor else None,
    }


def _emit_json(payload: object, output_path: Optional[Path] = None) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if output_path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(text + "\n", encoding="utf-8")
        print(json.dumps({"output_path": str(output_path)}, ensure_ascii=False, indent=2))
        return
    print(text)


if __name__ == "__main__":
    main()
