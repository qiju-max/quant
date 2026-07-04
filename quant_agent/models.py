from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class DailyBar:
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    amount: Optional[float] = None
    turnover: Optional[float] = None
    tradestatus: Optional[int] = None
    pct_chg: Optional[float] = None
    pe_ttm: Optional[float] = None
    pb_mrq: Optional[float] = None
    ps_ttm: Optional[float] = None
    pcf_ncf_ttm: Optional[float] = None
    is_st: Optional[int] = None
    limit_up: Optional[float] = None
    limit_down: Optional[float] = None
    is_hs300: Optional[int] = None
    is_zz500: Optional[int] = None
    is_zz1000: Optional[int] = None
    roe_avg: Optional[float] = None
    np_margin: Optional[float] = None
    gp_margin: Optional[float] = None
    yoy_ni: Optional[float] = None
    liability_to_asset: Optional[float] = None
    cfo_to_np: Optional[float] = None
    asset_turn_ratio: Optional[float] = None
    total_mv: Optional[float] = None
    circ_mv: Optional[float] = None
    industry_l1: Optional[str] = None
    industry_code_l1: Optional[str] = None
    financial_pub_date: Optional[str] = None
    financial_report_date: Optional[str] = None


@dataclass(frozen=True)
class StrategySpec:
    kind: str
    params: Dict[str, Any]
    thesis: str
    fingerprint: str


@dataclass
class Trade:
    symbol: str
    entry_date: str
    entry_price: float
    exit_date: Optional[str]
    exit_price: Optional[float]
    return_pct: Optional[float]
    reason: str


@dataclass
class BacktestResult:
    strategy: StrategySpec
    start_date: str
    end_date: str
    symbols: List[str]
    annualized_return: float
    total_return: float
    max_drawdown: float
    sharpe: float
    win_rate: float
    trade_count: int
    portfolio_size: int
    min_holdings: int
    max_turnover_rate: float
    min_trade_volume: float
    average_turnover: float
    average_cash_ratio: float
    rebalance_frequency: str
    commission_rate: float
    stamp_tax_rate: float
    slippage_rate: float
    volume_participation: float
    impact_rate: float
    score_normalization: str
    blocked_buys: int
    blocked_sells: int
    blocked_liquidity: int
    suspended_days: int
    cash_days: int
    benchmark_total_return: Optional[float]
    benchmark_annualized_return: Optional[float]
    excess_annualized_return: Optional[float]
    benchmarks: Dict[str, Dict[str, Optional[float]]]
    data_metadata: Dict[str, object]
    examples: List[Trade]
    equity_curve: List[Dict[str, float]]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
