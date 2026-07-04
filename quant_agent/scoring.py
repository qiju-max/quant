def quality_score(row: dict) -> float:
    annualized = float(row.get("annualized_return") or 0.0)
    excess = float(row.get("excess_annualized_return") or 0.0)
    drawdown = abs(float(row.get("max_drawdown") or 0.0))
    turnover = float(row.get("average_turnover") or 0.0)
    cash = float(row.get("average_cash_ratio") or 0.0)
    sharpe = float(row.get("sharpe") or 0.0)
    trade_count = int(row.get("trade_count") or 0)
    trade_penalty = 0.2 if trade_count < 5 else 0.0
    return annualized + 0.5 * excess + 0.1 * sharpe - 0.7 * drawdown - 0.25 * turnover - 0.25 * cash - trade_penalty
