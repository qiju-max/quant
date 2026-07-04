#!/usr/bin/env python3
from __future__ import annotations

import argparse
import html
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from quant_agent.backtest import (
    _benchmark_map,
    _filter_data,
    _has_bars,
    _impact_cost,
    _is_limit_down,
    _is_limit_up,
    _is_rebalance_date,
    _is_st,
    _is_tradable,
    _rank_symbols,
    _select_symbols,
    _sharpe,
    run_backtest,
)
from quant_agent.data import load_daily_csv, load_daily_data
from quant_agent.models import DailyBar, StrategySpec, Trade
from quant_agent.strategy import generate_scores
from quant_agent.universe import load_universe_symbols


def pct(value: Optional[float]) -> str:
    if value is None:
        return "-"
    return f"{value * 100:.2f}%"


def num(value: Optional[float], digits: int = 4) -> str:
    if value is None:
        return "-"
    return f"{value:.{digits}f}"


def esc(value: object) -> str:
    return html.escape(str(value))


def load_strategy(path: Path) -> StrategySpec:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return StrategySpec(
        kind=payload["kind"],
        params=payload["params"],
        thesis=payload["thesis"],
        fingerprint=payload["fingerprint"],
    )


def detailed_backtest(
    spec: StrategySpec,
    data: Dict[str, List[DailyBar]],
    start_date: str,
    end_date: str,
    portfolio_size: int,
    min_holdings: int,
    max_turnover_rate: float,
    min_trade_volume: float,
    rebalance_frequency: str,
    commission_rate: float,
    stamp_tax_rate: float,
    slippage_rate: float,
    volume_participation: float,
    impact_rate: float,
    limit_up_threshold: float,
    limit_down_threshold: float,
    benchmarks: Dict[str, List[DailyBar]],
) -> dict:
    filtered = _filter_data(data, start_date, end_date)
    bars_by_symbol_date = {symbol: {bar.date: bar for bar in bars} for symbol, bars in filtered.items()}
    scores_by_symbol_date = {}
    for symbol, bars in filtered.items():
        scores = generate_scores(spec, bars)
        scores_by_symbol_date[symbol] = {bar.date: score for bar, score in zip(bars, scores)}

    dates = sorted({bar.date for bars in filtered.values() for bar in bars})
    equity = 1.0
    peak = 1.0
    max_drawdown = 0.0
    daily_returns: List[float] = []
    curve = []
    all_trades: List[Trade] = []
    open_trades: Dict[str, Tuple[str, float]] = {}
    previous_holdings: Set[str] = set()
    turnover_values: List[float] = []
    cash_ratio_values: List[float] = []
    holding_snapshots = []
    transaction_events = []
    blocked_buys = 0
    blocked_sells = 0
    blocked_liquidity = 0
    suspended_days = 0
    cash_days = 0
    last_rebalance_date: Optional[str] = None
    buy_cost_base = commission_rate + slippage_rate
    sell_cost_base = commission_rate + stamp_tax_rate + slippage_rate

    for i in range(1, len(dates)):
        previous_date = dates[i - 1]
        date = dates[i]
        selected = set(previous_holdings)
        buys: Set[str] = set()
        sells: Set[str] = set()
        snapshot_target: List[str] = []

        if _is_rebalance_date(date, last_rebalance_date, rebalance_frequency):
            target = _select_symbols(scores_by_symbol_date, previous_date, portfolio_size)
            snapshot_target = sorted(target)
            target = {
                symbol
                for symbol in target
                if previous_date in bars_by_symbol_date[symbol] and date in bars_by_symbol_date[symbol]
            }
            if len(target) < min_holdings:
                target = set(selected)
            trade_budget = int(portfolio_size * max_turnover_rate)

            desired_sells = selected - target
            executed_sells = set()
            for symbol in sorted(desired_sells):
                if len(executed_sells) >= trade_budget:
                    break
                if not _has_bars(bars_by_symbol_date, symbol, previous_date, date):
                    suspended_days += 1
                    continue
                yesterday = bars_by_symbol_date[symbol][previous_date]
                today = bars_by_symbol_date[symbol][date]
                if not _is_tradable(today):
                    suspended_days += 1
                    continue
                if today.volume < min_trade_volume:
                    blocked_liquidity += 1
                    continue
                if _is_limit_down(yesterday, today, limit_down_threshold):
                    blocked_sells += 1
                    continue
                executed_sells.add(symbol)
                if symbol in open_trades:
                    entry_date, entry_price = open_trades.pop(symbol)
                    sell_cost = sell_cost_base + _impact_cost(today, portfolio_size, volume_participation, impact_rate)
                    exit_price = today.open * (1.0 - sell_cost)
                    trade = Trade(
                        symbol=symbol,
                        entry_date=entry_date,
                        entry_price=round(entry_price, 4),
                        exit_date=date,
                        exit_price=round(exit_price, 4),
                        return_pct=round(exit_price / entry_price - 1.0, 6),
                        reason="rebalance_exit",
                    )
                    all_trades.append(trade)
                    transaction_events.append(
                        {
                            "date": date,
                            "action": "SELL",
                            "symbol": symbol,
                            "price": round(exit_price, 4),
                            "source": "rebalance",
                            "linked_entry_date": entry_date,
                            "return_pct": trade.return_pct,
                        }
                    )
            selected -= executed_sells
            sells = executed_sells

            available_slots = max(portfolio_size - len(selected), 0)
            ranked_targets = _rank_symbols(scores_by_symbol_date, previous_date)
            for symbol in ranked_targets:
                if available_slots <= 0:
                    break
                if len(executed_sells) + len(buys) >= trade_budget:
                    break
                if symbol in selected or symbol not in target:
                    continue
                if not _has_bars(bars_by_symbol_date, symbol, previous_date, date):
                    continue
                yesterday = bars_by_symbol_date[symbol][previous_date]
                today = bars_by_symbol_date[symbol][date]
                if not _is_tradable(today) or _is_st(today):
                    suspended_days += 1
                    continue
                if today.volume < min_trade_volume:
                    blocked_liquidity += 1
                    continue
                if _is_limit_up(yesterday, today, limit_up_threshold):
                    blocked_buys += 1
                    continue
                selected.add(symbol)
                buys.add(symbol)
                buy_cost = buy_cost_base + _impact_cost(today, portfolio_size, volume_participation, impact_rate)
                entry_price = today.open * (1.0 + buy_cost)
                open_trades[symbol] = (date, entry_price)
                transaction_events.append(
                    {
                        "date": date,
                        "action": "BUY",
                        "symbol": symbol,
                        "price": round(entry_price, 4),
                        "source": "rebalance",
                        "linked_entry_date": "",
                        "return_pct": None,
                    }
                )
                available_slots -= 1
            last_rebalance_date = date

            holding_snapshots.append(
                {
                    "date": date,
                    "score_date": previous_date,
                    "target": snapshot_target,
                    "buys": sorted(buys),
                    "sells": sorted(sells),
                    "holdings": sorted(selected),
                    "holding_count": len(selected),
                    "cash_slots": max(portfolio_size - len(selected), 0),
                }
            )

        active_returns = []
        for symbol in selected:
            if not _has_bars(bars_by_symbol_date, symbol, previous_date, date):
                suspended_days += 1
                active_returns.append(0.0)
                continue
            today = bars_by_symbol_date[symbol][date]
            yesterday = bars_by_symbol_date[symbol][previous_date]
            if symbol in buys:
                buy_cost = buy_cost_base + _impact_cost(today, portfolio_size, volume_participation, impact_rate)
                active_returns.append(today.close / (today.open * (1.0 + buy_cost)) - 1.0)
            else:
                active_returns.append(today.close / yesterday.close - 1.0)

        for symbol in sells:
            if previous_date in bars_by_symbol_date[symbol] and date in bars_by_symbol_date[symbol]:
                today = bars_by_symbol_date[symbol][date]
                yesterday = bars_by_symbol_date[symbol][previous_date]
                sell_cost = sell_cost_base + _impact_cost(today, portfolio_size, volume_participation, impact_rate)
                active_returns.append(today.open * (1.0 - sell_cost) / yesterday.close - 1.0)

        invested_slots = min(len(selected) + len(sells), portfolio_size)
        cash_slots = max(portfolio_size - invested_slots, 0)
        if cash_slots > 0:
            cash_days += 1
        cash_ratio_values.append(cash_slots / portfolio_size)
        turnover_values.append((len(buys) + len(sells)) / max(portfolio_size, 1))
        day_ret = sum(active_returns) / portfolio_size
        equity *= 1.0 + day_ret
        peak = max(peak, equity)
        max_drawdown = min(max_drawdown, equity / peak - 1.0)
        daily_returns.append(day_ret)
        curve.append({"date": date, "equity": round(equity, 6)})
        previous_holdings = selected

    if dates:
        last_date = dates[-1]
        for symbol, (entry_date, entry_price) in list(open_trades.items()):
            last_bar = bars_by_symbol_date[symbol].get(last_date)
            if last_bar is None:
                continue
            sell_cost = sell_cost_base + _impact_cost(last_bar, portfolio_size, volume_participation, impact_rate)
            exit_price = last_bar.close * (1.0 - sell_cost)
            trade = Trade(
                symbol=symbol,
                entry_date=entry_date,
                entry_price=round(entry_price, 4),
                exit_date=last_date,
                exit_price=round(exit_price, 4),
                return_pct=round(exit_price / entry_price - 1.0, 6),
                reason="end_of_test",
            )
            all_trades.append(trade)
            transaction_events.append(
                {
                    "date": last_date,
                    "action": "SELL",
                    "symbol": symbol,
                    "price": round(exit_price, 4),
                    "source": "end_of_test",
                    "linked_entry_date": entry_date,
                    "return_pct": trade.return_pct,
                }
            )

    total_return = equity - 1.0
    years = max(len(daily_returns) / 252.0, 1 / 252.0)
    annualized = equity ** (1.0 / years) - 1.0
    closed_trades = [trade for trade in all_trades if trade.return_pct is not None]
    wins = [trade for trade in closed_trades if trade.return_pct and trade.return_pct > 0]
    benchmark_map = _benchmark_map(benchmarks, dates[0], dates[-1]) if benchmarks else {}
    for metrics in benchmark_map.values():
        if metrics.get("annualized_return") is not None:
            metrics["excess_annualized_return"] = annualized - metrics["annualized_return"]

    return {
        "metrics": {
            "start_date": dates[0],
            "end_date": dates[-1],
            "annualized_return": annualized,
            "total_return": total_return,
            "max_drawdown": max_drawdown,
            "sharpe": _sharpe(daily_returns),
            "win_rate": len(wins) / len(closed_trades) if closed_trades else 0.0,
            "trade_count": len(closed_trades),
            "average_turnover": sum(turnover_values) / len(turnover_values) if turnover_values else 0.0,
            "average_cash_ratio": sum(cash_ratio_values) / len(cash_ratio_values) if cash_ratio_values else 0.0,
            "blocked_buys": blocked_buys,
            "blocked_sells": blocked_sells,
            "blocked_liquidity": blocked_liquidity,
            "suspended_days": suspended_days,
            "cash_days": cash_days,
            "benchmarks": benchmark_map,
        },
        "trades": [asdict(trade) for trade in sorted(closed_trades, key=lambda t: (t.entry_date, t.symbol, t.exit_date or ""))],
        "events": sorted(
            transaction_events,
            key=lambda row: (row["date"], 0 if row["action"] == "SELL" else 1, row["symbol"]),
        ),
        "holdings": holding_snapshots,
        "equity_curve": curve,
    }


def table(headers: List[str], rows: List[List[str]]) -> str:
    head = "".join(f"<th>{esc(header)}</th>" for header in headers)
    body = "\n".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<div class=\"table-wrap\"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def render_report(spec: StrategySpec, detail: dict, output_path: Path) -> None:
    m = detail["metrics"]
    benchmark_rows = []
    for name, values in m["benchmarks"].items():
        benchmark_rows.append(
            [
                esc(name),
                pct(values.get("total_return")),
                pct(values.get("annualized_return")),
                pct(values.get("excess_annualized_return")),
            ]
        )

    trade_rows = []
    for idx, trade in enumerate(detail["trades"], 1):
        trade_rows.append(
            [
                str(idx),
                esc(trade["symbol"]),
                esc(trade["entry_date"]),
                num(trade["entry_price"], 4),
                esc(trade["exit_date"]),
                num(trade["exit_price"], 4),
                pct(trade["return_pct"]),
                esc(trade["reason"]),
            ]
        )

    event_rows = []
    for idx, event in enumerate(detail["events"], 1):
        cls = "buy" if event["action"] == "BUY" else "sell"
        event_rows.append(
            [
                str(idx),
                esc(event["date"]),
                f"<span class=\"pill {cls}\">{esc(event['action'])}</span>",
                esc(event["symbol"]),
                num(event["price"], 4),
                esc(event["source"]),
                esc(event.get("linked_entry_date") or "-"),
                pct(event.get("return_pct")),
            ]
        )

    holding_rows = []
    for idx, snap in enumerate(detail["holdings"], 1):
        holding_rows.append(
            [
                str(idx),
                esc(snap["date"]),
                esc(snap["score_date"]),
                esc(", ".join(snap["buys"]) or "-"),
                esc(", ".join(snap["sells"]) or "-"),
                esc(", ".join(snap["holdings"]) or "-"),
                str(snap["holding_count"]),
                str(snap["cash_slots"]),
            ]
        )

    best_trade = max(detail["trades"], key=lambda row: row["return_pct"])
    worst_trade = min(detail["trades"], key=lambda row: row["return_pct"])
    html_text = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(spec.fingerprint)} 交易级复盘</title>
  <style>
    :root {{
      --bg: #f5f7fa; --panel: #fff; --ink: #16202c; --muted: #5c6875;
      --line: #dce2ea; --blue: #2454a6; --green: #13784d; --red: #aa3636;
      --soft: #f0f4f8;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; background: var(--bg); color: var(--ink); font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", Arial, sans-serif; line-height: 1.5; }}
    main {{ max-width: 1280px; margin: 0 auto; padding: 26px 20px 56px; }}
    h1 {{ margin: 0 0 8px; font-size: 28px; letter-spacing: 0; }}
    h2 {{ margin: 0 0 14px; font-size: 20px; letter-spacing: 0; }}
    h3 {{ margin: 18px 0 10px; font-size: 16px; }}
    code {{ background: var(--soft); border: 1px solid var(--line); border-radius: 4px; padding: 1px 5px; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
    .meta {{ color: var(--muted); font-size: 14px; }}
    .panel {{ background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 18px; margin: 16px 0; box-shadow: 0 1px 2px rgba(0,0,0,.04); }}
    .grid {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }}
    .metric {{ border: 1px solid var(--line); border-radius: 6px; padding: 12px; background: #fbfcfe; min-height: 88px; }}
    .metric .label {{ color: var(--muted); font-size: 13px; }}
    .metric .value {{ font-size: 23px; font-weight: 750; margin-top: 4px; }}
    .good {{ color: var(--green); }} .bad {{ color: var(--red); }} .accent {{ color: var(--blue); }}
    .table-wrap {{ overflow-x: auto; border: 1px solid var(--line); border-radius: 6px; }}
    table {{ width: 100%; min-width: 900px; border-collapse: collapse; background: #fff; }}
    th, td {{ padding: 9px 10px; border-bottom: 1px solid var(--line); text-align: right; white-space: nowrap; font-size: 13px; vertical-align: top; }}
    th {{ background: #eef2f7; color: #263241; font-weight: 700; }}
    td:nth-child(1), th:nth-child(1), td:nth-child(2), th:nth-child(2), td:nth-child(3), th:nth-child(3), td:nth-child(6), th:nth-child(6) {{ text-align: left; }}
    tr:last-child td {{ border-bottom: 0; }}
    .pill {{ display: inline-block; min-width: 44px; text-align: center; border-radius: 999px; padding: 2px 8px; font-weight: 700; font-size: 12px; }}
    .pill.buy {{ background: #e6f5ee; color: var(--green); }}
    .pill.sell {{ background: #faeaea; color: var(--red); }}
    .note {{ background: #eef4ff; border-left: 4px solid var(--blue); padding: 10px 12px; border-radius: 4px; margin: 10px 0; color: #213247; }}
    .toc a {{ display: inline-block; margin: 3px 10px 3px 0; color: var(--blue); text-decoration: none; }}
    @media (max-width: 900px) {{ .grid {{ grid-template-columns: 1fr 1fr; }} main {{ padding: 18px 12px 40px; }} }}
    @media (max-width: 560px) {{ .grid {{ grid-template-columns: 1fr; }} }}
  </style>
</head>
<body>
<main>
  <header>
    <h1>策略交易级复盘：<code>{esc(spec.fingerprint)}</code></h1>
    <div class="meta">区间：{esc(m["start_date"])} 至 {esc(m["end_date"])} · 当前本地数据实时重跑 · 周度调仓 · Top 10 等权</div>
  </header>

  <section class="panel">
    <h2>选定策略</h2>
    <p>我选这个策略：<code>{esc(spec.fingerprint)}</code>。它是前面 OOS 综合排名第一的策略，这里不再做多策略比较，只复盘它自己的交易细节。</p>
    <p>策略公式：<code>1.46 * asset_turnover(1) + 0.55 * turnover_low(1) - min_score(0.213)</code></p>
    <p>策略含义：优先选择资产周转效率较高、且换手相对较低的股票。</p>
    <div class="toc">
      <a href="#summary">结果指标</a>
      <a href="#events">逐个买入/卖出点</a>
      <a href="#trades">完整闭合交易</a>
      <a href="#holdings">每次调仓后持仓</a>
      <a href="#benchmarks">基准对比</a>
    </div>
  </section>

  <section class="panel" id="summary">
    <h2>数据结果</h2>
    <div class="grid">
      <div class="metric"><div class="label">年化收益</div><div class="value good">{pct(m["annualized_return"])}</div></div>
      <div class="metric"><div class="label">总收益</div><div class="value good">{pct(m["total_return"])}</div></div>
      <div class="metric"><div class="label">最大回撤</div><div class="value bad">{pct(m["max_drawdown"])}</div></div>
      <div class="metric"><div class="label">Sharpe</div><div class="value good">{num(m["sharpe"], 2)}</div></div>
      <div class="metric"><div class="label">胜率</div><div class="value">{pct(m["win_rate"])}</div></div>
      <div class="metric"><div class="label">闭合交易数</div><div class="value">{m["trade_count"]}</div></div>
      <div class="metric"><div class="label">平均换手</div><div class="value">{pct(m["average_turnover"])}</div></div>
      <div class="metric"><div class="label">平均现金</div><div class="value">{pct(m["average_cash_ratio"])}</div></div>
    </div>
    <div class="note">注意：这份交易明细是用当前本地数据重新跑出来的，所以指标以这里为准，不混用上一版旧缓存里的 48.61%。</div>
    <p>最好一笔：<code>{esc(best_trade["symbol"])}</code>，{esc(best_trade["entry_date"])} 买入，{esc(best_trade["exit_date"])} 卖出，收益 {pct(best_trade["return_pct"])}。</p>
    <p>最差一笔：<code>{esc(worst_trade["symbol"])}</code>，{esc(worst_trade["entry_date"])} 买入，{esc(worst_trade["exit_date"])} 卖出，收益 {pct(worst_trade["return_pct"])}。</p>
  </section>

  <section class="panel" id="events">
    <h2>逐个买入/卖出点</h2>
    <p class="meta">每一行是一笔交易动作；买入价/卖出价已包含回测设置中的佣金、印花税、滑点和冲击成本。</p>
    {table(["#", "日期", "动作", "股票", "成交价", "来源", "对应买入日", "该笔收益"], event_rows)}
  </section>

  <section class="panel" id="trades">
    <h2>完整闭合交易</h2>
    <p class="meta">每一行是一笔完整的买入到卖出。`end_of_test` 表示测试结束时强制按最后收盘价附近退出。</p>
    {table(["#", "股票", "买入日", "买入价", "卖出日", "卖出价", "收益", "退出原因"], trade_rows)}
  </section>

  <section class="panel" id="holdings">
    <h2>每次调仓后持仓情况</h2>
    <p class="meta">score_date 是用来打分的前一交易日；date 是实际调仓日。持仓为调仓执行后的组合。</p>
    {table(["#", "调仓日", "打分日", "买入", "卖出", "调仓后持仓", "持仓数", "现金槽位"], holding_rows)}
  </section>

  <section class="panel" id="benchmarks">
    <h2>基准对比</h2>
    {table(["基准", "总收益", "年化", "策略超额年化"], benchmark_rows)}
  </section>
</main>
</body>
</html>
"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html_text, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--strategy-json", type=Path, default=Path("reports/evaluations/8c248b7a8a6a527e_evaluation.json"))
    parser.add_argument("--data-dir", type=Path, default=Path("data/enriched/daily_qfq_ext"))
    parser.add_argument("--universe-path", type=Path, default=Path("data/universe_core.csv"))
    parser.add_argument("--start-date", default="2025-06-19")
    parser.add_argument("--end-date", default="2026-06-18")
    parser.add_argument("--output-path", type=Path, default=Path("reports/strategy_8c248_trade_detail_2026-06-29.html"))
    args = parser.parse_args()

    spec = load_strategy(args.strategy_json)
    data = load_daily_data(args.data_dir)
    allowed = set(load_universe_symbols(args.universe_path))
    data = {symbol: bars for symbol, bars in data.items() if symbol in allowed}
    benchmarks = {
        "000300.SH": load_daily_csv(Path("data/benchmarks/000300.SH.csv")),
        "000905.SH": load_daily_csv(Path("data/benchmarks/000905.SH.csv")),
        "000852.SH": load_daily_csv(Path("data/benchmarks/000852.SH.csv")),
    }
    detail = detailed_backtest(
        spec=spec,
        data=data,
        start_date=args.start_date,
        end_date=args.end_date,
        portfolio_size=10,
        min_holdings=5,
        max_turnover_rate=0.5,
        min_trade_volume=100000.0,
        rebalance_frequency="weekly",
        commission_rate=0.0003,
        stamp_tax_rate=0.0005,
        slippage_rate=0.0005,
        volume_participation=0.1,
        impact_rate=0.03,
        limit_up_threshold=0.098,
        limit_down_threshold=0.098,
        benchmarks=benchmarks,
    )
    render_report(spec, detail, args.output_path)
    print(json.dumps({
        "output_path": str(args.output_path),
        "metrics": detail["metrics"],
        "trades": len(detail["trades"]),
        "events": len(detail["events"]),
        "holding_snapshots": len(detail["holdings"]),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
