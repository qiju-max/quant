from typing import Dict, List, Optional


def annual_returns(equity_curve: List[dict]) -> Dict[str, float]:
    return _period_returns(equity_curve, period_len=4)


def monthly_returns(equity_curve: List[dict]) -> Dict[str, float]:
    return _period_returns(equity_curve, period_len=7)


def max_drawdown_period(equity_curve: List[dict]) -> Dict[str, Optional[float]]:
    if not equity_curve:
        return {"start_date": None, "trough_date": None, "drawdown": None}
    peak_equity = float(equity_curve[0]["equity"])
    peak_date = equity_curve[0]["date"]
    worst = 0.0
    worst_start = peak_date
    worst_trough = peak_date
    for point in equity_curve:
        equity = float(point["equity"])
        if equity > peak_equity:
            peak_equity = equity
            peak_date = point["date"]
        if peak_equity <= 0:
            continue
        drawdown = equity / peak_equity - 1.0
        if drawdown < worst:
            worst = drawdown
            worst_start = peak_date
            worst_trough = point["date"]
    return {"start_date": worst_start, "trough_date": worst_trough, "drawdown": worst}


def _period_returns(equity_curve: List[dict], period_len: int) -> Dict[str, float]:
    periods: Dict[str, List[float]] = {}
    for point in equity_curve:
        date = point["date"]
        period = date[:period_len]
        periods.setdefault(period, []).append(float(point["equity"]))
    out = {}
    for period, values in periods.items():
        if len(values) < 2 or values[0] == 0:
            continue
        out[period] = values[-1] / values[0] - 1.0
    return out
