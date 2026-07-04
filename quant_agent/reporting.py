import json
from pathlib import Path
from typing import Optional

from .analytics import annual_returns, max_drawdown_period, monthly_returns
from .memory import ExperimentStore, read_jsonl


def write_strategy_report(
    experiment_dir: Path,
    fingerprint: Optional[str] = None,
    output_dir: Optional[Path] = None,
) -> Path:
    store = ExperimentStore(experiment_dir)
    result = _select_result(store, fingerprint)
    backtest_path = Path(result["backtest_path"])
    if not backtest_path.exists():
        backtest_path = experiment_dir / "backtests" / f"{result['fingerprint']}.json"
    if not backtest_path.exists():
        raise FileNotFoundError(f"Backtest detail not found for {result['fingerprint']}")

    detail = json.loads(backtest_path.read_text(encoding="utf-8"))
    output_dir = output_dir or experiment_dir / "reports"
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"{result['fingerprint']}.md"
    path.write_text(_render_report(result, detail), encoding="utf-8")
    return path


def _select_result(store: ExperimentStore, fingerprint: Optional[str]) -> dict:
    rows = list(read_jsonl(store.results_path))
    if not rows:
        raise ValueError(f"No result records found in {store.results_path}")
    if fingerprint:
        for row in rows:
            if row.get("fingerprint") == fingerprint:
                return row
        raise ValueError(f"Fingerprint not found: {fingerprint}")
    rows.sort(key=lambda row: (row.get("annualized_return", -999), row.get("sharpe", -999)), reverse=True)
    return rows[0]


def _render_report(result: dict, detail: dict) -> str:
    strategy = detail.get("strategy", {})
    examples = detail.get("examples", [])
    equity_curve = detail.get("equity_curve", [])
    annual = annual_returns(equity_curve)
    monthly = monthly_returns(equity_curve)
    drawdown_period = max_drawdown_period(equity_curve)
    lines = [
        f"# Strategy Report: {result['fingerprint']}",
        "",
        "## Strategy",
        "",
        f"- Kind: `{result.get('kind', strategy.get('kind', ''))}`",
        f"- Thesis: {result.get('thesis', strategy.get('thesis', ''))}",
        f"- Params: `{json.dumps(result.get('params', strategy.get('params', {})), ensure_ascii=False, sort_keys=True)}`",
        "",
        "## Backtest Summary",
        "",
        f"- Period: {detail.get('start_date')} to {detail.get('end_date')}",
        f"- Symbols: {len(detail.get('symbols', []))}",
        f"- Portfolio size: {detail.get('portfolio_size', result.get('portfolio_size'))}",
        f"- Minimum holdings: {detail.get('min_holdings', result.get('min_holdings', 1))}",
        f"- Max turnover rate: {_pct(detail.get('max_turnover_rate', result.get('max_turnover_rate', 2.0)))}",
        f"- Minimum trade volume: {detail.get('min_trade_volume', result.get('min_trade_volume', 0.0))}",
        f"- Rebalance frequency: {detail.get('rebalance_frequency', result.get('rebalance_frequency', 'daily'))}",
        f"- Annualized return: {_pct(detail.get('annualized_return', result.get('annualized_return')))}",
        f"- Total return: {_pct(detail.get('total_return', result.get('total_return')))}",
        f"- Max drawdown: {_pct(detail.get('max_drawdown', result.get('max_drawdown')))}",
        f"- Sharpe: {_num(detail.get('sharpe', result.get('sharpe')))}",
        f"- Win rate: {_pct(detail.get('win_rate', result.get('win_rate')))}",
        f"- Trade count: {detail.get('trade_count', result.get('trade_count'))}",
        f"- Average turnover: {_pct(detail.get('average_turnover', result.get('average_turnover')))}",
        f"- Average cash ratio: {_pct(detail.get('average_cash_ratio', result.get('average_cash_ratio')))}",
        f"- Benchmark annualized return: {_pct(detail.get('benchmark_annualized_return', result.get('benchmark_annualized_return')))}",
        f"- Excess annualized return: {_pct(detail.get('excess_annualized_return', result.get('excess_annualized_return')))}",
        f"- Worst drawdown period: {drawdown_period.get('start_date')} to {drawdown_period.get('trough_date')} ({_pct(drawdown_period.get('drawdown'))})",
        "",
        "## Data Assumptions",
        "",
    ]
    metadata = detail.get("data_metadata") or result.get("data_metadata") or {}
    if metadata.get("available"):
        lines.extend(
            [
                f"- Sources: {', '.join(metadata.get('sources', []))}",
                f"- Adjustments: {', '.join(metadata.get('adjustments', []))}",
                f"- Metadata coverage: {metadata.get('symbols_with_metadata')} symbols, {metadata.get('start_date')} to {metadata.get('end_date')}",
            ]
        )
    else:
        lines.append("- No data sidecar metadata was available; verify adjustment and source assumptions before trusting production results.")
    lines.extend(
        [
            "",
        "## Trading Assumptions",
        "",
        f"- Commission rate: {_pct(detail.get('commission_rate', result.get('commission_rate', 0.0003)))}",
        f"- Stamp tax rate: {_pct(detail.get('stamp_tax_rate', result.get('stamp_tax_rate', 0.0005)))}",
        f"- Slippage rate: {_pct(detail.get('slippage_rate', result.get('slippage_rate', 0.0005)))}",
        f"- Volume participation: {_pct(detail.get('volume_participation', result.get('volume_participation', 0.0)))}",
        f"- Impact rate: {_pct(detail.get('impact_rate', result.get('impact_rate', 0.0)))}",
        f"- Blocked buys: {detail.get('blocked_buys', result.get('blocked_buys', 0))}",
        f"- Blocked sells: {detail.get('blocked_sells', result.get('blocked_sells', 0))}",
        f"- Blocked liquidity trades: {detail.get('blocked_liquidity', result.get('blocked_liquidity', 0))}",
        f"- Suspended/missing holding days: {detail.get('suspended_days', result.get('suspended_days', 0))}",
        f"- Cash days: {detail.get('cash_days', result.get('cash_days', 0))}",
        "",
        "## Benchmarks",
        "",
        ]
    )
    benchmarks = detail.get("benchmarks") or result.get("benchmarks") or {}
    if benchmarks:
        lines.extend(
            [
                "| Benchmark | Total Return | Annualized | Excess Annualized |",
                "| --- | ---: | ---: | ---: |",
            ]
        )
        for name, metrics in benchmarks.items():
            lines.append(
                f"| {name} | {_pct(metrics.get('total_return'))} | {_pct(metrics.get('annualized_return'))} | {_pct(metrics.get('excess_annualized_return'))} |"
            )
    else:
        lines.append("No benchmark was configured for this backtest.")
    lines.extend(["", "## Calendar Returns", ""])
    if annual:
        lines.extend(["| Year | Return |", "| --- | ---: |"])
        for year, value in sorted(annual.items()):
            lines.append(f"| {year} | {_pct(value)} |")
    else:
        lines.append("Annual return breakdown is unavailable.")
    lines.extend(["", "## Monthly Returns", ""])
    if monthly:
        lines.extend(["| Month | Return |", "| --- | ---: |"])
        for month, value in sorted(monthly.items()):
            lines.append(f"| {month} | {_pct(value)} |")
    else:
        lines.append("Monthly return breakdown is unavailable.")
    lines.extend(
        [
            "",
        "## Example Trades",
        "",
        ]
    )
    if not examples:
        lines.append("No closed trades were captured in the example window.")
    else:
        lines.extend(
            [
                "| Symbol | Entry Date | Entry Price | Exit Date | Exit Price | Return | Reason |",
                "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
            ]
        )
        for trade in examples[:20]:
            lines.append(
                "| {symbol} | {entry_date} | {entry_price} | {exit_date} | {exit_price} | {return_pct} | {reason} |".format(
                    symbol=trade.get("symbol", ""),
                    entry_date=trade.get("entry_date", ""),
                    entry_price=trade.get("entry_price", ""),
                    exit_date=trade.get("exit_date", ""),
                    exit_price=trade.get("exit_price", ""),
                    return_pct=_pct(trade.get("return_pct")),
                    reason=trade.get("reason", ""),
                )
            )
    lines.extend(
        [
            "",
            "## Notes",
            "",
            "- This report is generated from local backtest artifacts.",
            "- It is a research record, not investment advice.",
        ]
    )
    return "\n".join(lines) + "\n"


def _pct(value) -> str:
    if value is None:
        return ""
    return f"{float(value) * 100:.2f}%"


def _num(value) -> str:
    if value is None:
        return ""
    return f"{float(value):.3f}"
