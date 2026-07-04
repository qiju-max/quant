from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Optional


class OrderSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


@dataclass
class RiskLimits:
    max_order_value: float = 50_000.0
    max_daily_turnover: float = 200_000.0
    max_daily_orders: int = 20
    allow_short: bool = False


@dataclass
class ModelAccount:
    model_id: str
    cash: float = 100_000.0
    symbols: List[str] = field(default_factory=list)
    risk: RiskLimits = field(default_factory=RiskLimits)


@dataclass
class OrderRequest:
    model_id: str
    symbol: str
    side: OrderSide
    quantity: int
    price: Optional[float] = None
    note: str = ""


@dataclass
class OrderPreview:
    ok: bool
    request: OrderRequest
    estimated_price: Optional[float]
    estimated_value: float
    reasons: List[str] = field(default_factory=list)


@dataclass
class BrokerOrderResult:
    ok: bool
    broker_order_id: Optional[str] = None
    message: str = ""
    raw: Optional[dict] = None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def local_today_iso() -> str:
    return datetime.now().astimezone().date().isoformat()
