import math
from typing import Dict, List, Optional, Set, Tuple

from .models import BacktestResult, DailyBar, StrategySpec, Trade
from .strategy import generate_scores


def run_backtest(
    spec: StrategySpec,
    data: Dict[str, List[DailyBar]],
    initial_cash: float = 1.0,
    portfolio_size: int = 10,
    min_holdings: int = 1,
    max_turnover_rate: float = 2.0,
    min_trade_volume: float = 0.0,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    rebalance_frequency: str = "daily",
    commission_rate: float = 0.0003,
    stamp_tax_rate: float = 0.0005,
    slippage_rate: float = 0.0005,
    volume_participation: float = 0.0,
    impact_rate: float = 0.0,
    limit_up_threshold: float = 0.098,
    limit_down_threshold: float = 0.098,
    benchmark: Optional[List[DailyBar]] = None,
    benchmarks: Optional[Dict[str, List[DailyBar]]] = None,
    data_metadata: Optional[Dict[str, object]] = None,
    score_normalization: str = "none",
    max_examples: int = 12,
) -> BacktestResult:
    if rebalance_frequency not in {"daily", "weekly", "monthly"}:
        raise ValueError("rebalance_frequency must be one of: daily, weekly, monthly")
    if score_normalization not in {"none", "rank", "zscore"}:
        raise ValueError("score_normalization must be one of: none, rank, zscore")
    if portfolio_size < 1:
        raise ValueError("portfolio_size must be >= 1")
    if min_holdings < 0 or min_holdings > portfolio_size:
        raise ValueError("min_holdings must be between 0 and portfolio_size")
    if max_turnover_rate < 0:
        raise ValueError("max_turnover_rate must be >= 0")
    if min_trade_volume < 0:
        raise ValueError("min_trade_volume must be >= 0")
    if volume_participation < 0 or impact_rate < 0:
        raise ValueError("volume_participation and impact_rate must be >= 0")
    filtered = _filter_data(data, start_date, end_date)
    if not filtered:
        raise ValueError("No data available for requested date range")

    bars_by_symbol_date = {symbol: {bar.date: bar for bar in bars} for symbol, bars in filtered.items()}
    scores_by_symbol_date = {}
    for symbol, bars in filtered.items():
        scores = generate_scores(spec, bars)
        scores_by_symbol_date[symbol] = {bar.date: score for bar, score in zip(bars, scores)}
    scores_by_symbol_date = _normalize_scores_by_date(scores_by_symbol_date, score_normalization)

    dates = sorted({bar.date for bars in filtered.values() for bar in bars})
    equity = initial_cash
    curve = []
    peak = initial_cash
    max_drawdown = 0.0
    daily_returns = []
    all_trades: List[Trade] = []
    open_trades: Dict[str, Tuple[str, float]] = {}
    previous_holdings: Set[str] = set()
    turnover_values: List[float] = []
    cash_ratio_values: List[float] = []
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

        if _is_rebalance_date(date, last_rebalance_date, rebalance_frequency):
            target = _select_symbols(scores_by_symbol_date, previous_date, portfolio_size)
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
            for symbol in desired_sells:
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
                    all_trades.append(
                        Trade(
                            symbol=symbol,
                            entry_date=entry_date,
                            entry_price=round(entry_price, 4),
                            exit_date=date,
                            exit_price=round(exit_price, 4),
                            return_pct=round(exit_price / entry_price - 1.0, 6),
                            reason="rebalance_exit",
                        )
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
                open_trades[symbol] = (date, today.open * (1.0 + buy_cost))
                available_slots -= 1
            last_rebalance_date = date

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
        gross_ret = sum(active_returns) / portfolio_size
        turnover = (len(buys) + len(sells)) / max(portfolio_size, 1)
        turnover_values.append(turnover)
        day_ret = gross_ret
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
            all_trades.append(
                Trade(
                    symbol=symbol,
                    entry_date=entry_date,
                    entry_price=round(entry_price, 4),
                    exit_date=last_date,
                    exit_price=round(exit_price, 4),
                    return_pct=round(exit_price / entry_price - 1.0, 6),
                    reason="end_of_test",
                )
            )

    total_return = equity / initial_cash - 1.0
    years = max(len(daily_returns) / 252.0, 1 / 252.0)
    annualized = (equity / initial_cash) ** (1.0 / years) - 1.0
    sharpe = _sharpe(daily_returns)
    closed_trades = [trade for trade in all_trades if trade.return_pct is not None]
    wins = [trade for trade in closed_trades if trade.return_pct and trade.return_pct > 0]
    win_rate = len(wins) / len(closed_trades) if closed_trades else 0.0
    benchmark_total, benchmark_annualized = _benchmark_returns(benchmark, dates[0], dates[-1]) if benchmark else (None, None)
    benchmark_map = _benchmark_map(benchmarks, dates[0], dates[-1]) if benchmarks else {}
    for metrics in benchmark_map.values():
        if metrics.get("annualized_return") is not None:
            metrics["excess_annualized_return"] = annualized - metrics["annualized_return"]
    if benchmark and "benchmark" not in benchmark_map:
        benchmark_map["benchmark"] = {
            "total_return": benchmark_total,
            "annualized_return": benchmark_annualized,
            "excess_annualized_return": annualized - benchmark_annualized if benchmark_annualized is not None else None,
        }
    excess_annualized = None
    if benchmark_map:
        first = next(iter(benchmark_map.values()))
        if first.get("annualized_return") is not None:
            excess_annualized = annualized - first["annualized_return"]
    elif benchmark_annualized is not None:
        excess_annualized = annualized - benchmark_annualized

    return BacktestResult(
        strategy=spec,
        start_date=dates[0],
        end_date=dates[-1],
        symbols=sorted(data),
        annualized_return=annualized,
        total_return=total_return,
        max_drawdown=max_drawdown,
        sharpe=sharpe,
        win_rate=win_rate,
        trade_count=len(closed_trades),
        portfolio_size=portfolio_size,
        min_holdings=min_holdings,
        max_turnover_rate=max_turnover_rate,
        min_trade_volume=min_trade_volume,
        average_turnover=sum(turnover_values) / len(turnover_values) if turnover_values else 0.0,
        average_cash_ratio=sum(cash_ratio_values) / len(cash_ratio_values) if cash_ratio_values else 0.0,
        rebalance_frequency=rebalance_frequency,
        commission_rate=commission_rate,
        stamp_tax_rate=stamp_tax_rate,
        slippage_rate=slippage_rate,
        volume_participation=volume_participation,
        impact_rate=impact_rate,
        score_normalization=score_normalization,
        blocked_buys=blocked_buys,
        blocked_sells=blocked_sells,
        blocked_liquidity=blocked_liquidity,
        suspended_days=suspended_days,
        cash_days=cash_days,
        benchmark_total_return=benchmark_total,
        benchmark_annualized_return=benchmark_annualized,
        excess_annualized_return=excess_annualized,
        benchmarks=benchmark_map,
        data_metadata=data_metadata or {},
        examples=closed_trades[:max_examples],
        equity_curve=curve,
    )


def _has_bars(
    bars_by_symbol_date: Dict[str, Dict[str, DailyBar]],
    symbol: str,
    previous_date: str,
    date: str,
) -> bool:
    return previous_date in bars_by_symbol_date.get(symbol, {}) and date in bars_by_symbol_date.get(symbol, {})


def _impact_cost(
    bar: DailyBar,
    portfolio_size: int,
    volume_participation: float,
    impact_rate: float,
) -> float:
    if volume_participation <= 0 or impact_rate <= 0 or bar.volume <= 0:
        return 0.0
    per_position_participation = volume_participation / max(portfolio_size, 1)
    return impact_rate * per_position_participation


def _filter_data(
    data: Dict[str, List[DailyBar]],
    start_date: Optional[str],
    end_date: Optional[str],
) -> Dict[str, List[DailyBar]]:
    filtered = {}
    for symbol, bars in data.items():
        subset = [
            bar
            for bar in bars
            if (start_date is None or bar.date >= start_date) and (end_date is None or bar.date <= end_date)
        ]
        if len(subset) >= 80:
            filtered[symbol] = subset
    return filtered


def _select_symbols(
    scores_by_symbol_date: Dict[str, Dict[str, Optional[float]]],
    date: str,
    portfolio_size: int,
) -> Set[str]:
    return set(_rank_symbols(scores_by_symbol_date, date)[:portfolio_size])


def _rank_symbols(
    scores_by_symbol_date: Dict[str, Dict[str, Optional[float]]],
    date: str,
) -> List[str]:
    scored = []
    for symbol, scores_by_date in scores_by_symbol_date.items():
        score = scores_by_date.get(date)
        if score is not None and score > 0:
            scored.append((score, symbol))
    scored.sort(reverse=True)
    return [symbol for _, symbol in scored]


def _normalize_scores_by_date(
    scores_by_symbol_date: Dict[str, Dict[str, Optional[float]]],
    method: str,
) -> Dict[str, Dict[str, Optional[float]]]:
    if method == "none":
        return scores_by_symbol_date

    normalized = {symbol: dict(scores) for symbol, scores in scores_by_symbol_date.items()}
    dates = sorted({date for scores in scores_by_symbol_date.values() for date in scores})
    for date in dates:
        scored = [
            (float(scores[date]), symbol)
            for symbol, scores in scores_by_symbol_date.items()
            if scores.get(date) is not None
        ]
        if len(scored) < 2:
            continue
        if method == "rank":
            scored.sort()
            denom = max(len(scored) - 1, 1)
            for rank, (_, symbol) in enumerate(scored):
                normalized[symbol][date] = rank / denom
        elif method == "zscore":
            values = [score for score, _ in scored]
            mean = sum(values) / len(values)
            variance = sum((value - mean) ** 2 for value in values) / len(values)
            std = math.sqrt(variance)
            for score, symbol in scored:
                normalized[symbol][date] = (score - mean) / std if std > 0 else 0.0
    return normalized


def _is_rebalance_date(date: str, last_rebalance_date: Optional[str], frequency: str) -> bool:
    if last_rebalance_date is None or frequency == "daily":
        return True
    if frequency == "weekly":
        return _year_week(date) != _year_week(last_rebalance_date)
    if frequency == "monthly":
        return date[:7] != last_rebalance_date[:7]
    return False


def _year_week(date: str) -> Tuple[int, int]:
    from datetime import date as date_type

    parsed = date_type.fromisoformat(date)
    year, week, _ = parsed.isocalendar()
    return year, week


def _is_limit_up(yesterday: DailyBar, today: DailyBar, threshold: float) -> bool:
    if today.limit_up is not None:
        return today.open >= today.limit_up
    return today.open >= yesterday.close * (1.0 + threshold)


def _is_limit_down(yesterday: DailyBar, today: DailyBar, threshold: float) -> bool:
    if today.limit_down is not None:
        return today.open <= today.limit_down
    return today.open <= yesterday.close * (1.0 - threshold)


def _is_tradable(bar: DailyBar) -> bool:
    return bar.tradestatus is None or bar.tradestatus == 1


def _is_st(bar: DailyBar) -> bool:
    return bar.is_st == 1


def _benchmark_returns(
    benchmark: List[DailyBar],
    start_date: str,
    end_date: str,
) -> Tuple[Optional[float], Optional[float]]:
    subset = [bar for bar in benchmark if start_date <= bar.date <= end_date]
    if len(subset) < 2 or subset[0].close <= 0:
        return None, None
    total = subset[-1].close / subset[0].close - 1.0
    years = max((len(subset) - 1) / 252.0, 1 / 252.0)
    annualized = (subset[-1].close / subset[0].close) ** (1.0 / years) - 1.0
    return total, annualized


def _benchmark_map(
    benchmarks: Dict[str, List[DailyBar]],
    start_date: str,
    end_date: str,
) -> Dict[str, Dict[str, Optional[float]]]:
    out = {}
    for name, bars in benchmarks.items():
        total, annualized = _benchmark_returns(bars, start_date, end_date)
        out[name] = {
            "total_return": total,
            "annualized_return": annualized,
            "excess_annualized_return": None,
        }
    return out


def _sharpe(returns: List[float]) -> float:
    if len(returns) < 2:
        return 0.0
    mean = sum(returns) / len(returns)
    variance = sum((value - mean) ** 2 for value in returns) / (len(returns) - 1)
    std = math.sqrt(variance)
    if std == 0:
        return 0.0
    return mean / std * math.sqrt(252.0)
