import socket
from typing import Dict, Optional, Protocol

from .models import BrokerOrderResult, OrderRequest, OrderSide


class Broker(Protocol):
    def health(self) -> dict:
        ...

    def latest_price(self, symbol: str) -> Optional[float]:
        ...

    def submit_order(self, request: OrderRequest, price: float) -> BrokerOrderResult:
        ...


class DryRunBroker:
    def __init__(self, prices: Optional[Dict[str, float]] = None):
        self.prices = prices or {}

    def health(self) -> dict:
        return {"ok": True, "broker": "dry_run", "message": "local dry-run broker"}

    def latest_price(self, symbol: str) -> Optional[float]:
        return self.prices.get(symbol)

    def submit_order(self, request: OrderRequest, price: float) -> BrokerOrderResult:
        return BrokerOrderResult(
            ok=True,
            broker_order_id=f"dry-{request.model_id}-{request.symbol}-{request.side.value}",
            message="dry-run accepted; no broker order was sent",
        )


class FutuSimulateBroker:
    """Thin Futu OpenD adapter. All trade calls are hard-coded to TrdEnv.SIMULATE."""

    def __init__(self, host: str = "127.0.0.1", port: int = 11111, market: str = "CN"):
        self.host = host
        self.port = port
        self.market = market

    def health(self) -> dict:
        if not self._port_open():
            return {
                "ok": False,
                "broker": "futu",
                "error": f"Futu OpenD is not listening on {self.host}:{self.port}",
            }
        try:
            futu = self._futu()
            quote_ctx = futu.OpenQuoteContext(host=self.host, port=self.port)
            try:
                ret, data = quote_ctx.get_global_state()
                return {"ok": ret == futu.RET_OK, "broker": "futu", "ret": ret, "data": str(data)}
            finally:
                quote_ctx.close()
        except Exception as exc:
            return {"ok": False, "broker": "futu", "error": str(exc)}

    def _port_open(self) -> bool:
        try:
            with socket.create_connection((self.host, self.port), timeout=1.0):
                return True
        except OSError:
            return False

    def latest_price(self, symbol: str) -> Optional[float]:
        futu = self._futu()
        quote_ctx = futu.OpenQuoteContext(host=self.host, port=self.port)
        try:
            ret, data = quote_ctx.get_market_snapshot([symbol])
            if ret != futu.RET_OK or data is None or data.empty:
                return None
            for column in ("last_price", "cur_price", "nominal_price"):
                if column in data.columns:
                    value = data.iloc[0][column]
                    if value is not None and float(value) > 0:
                        return float(value)
            return None
        finally:
            quote_ctx.close()

    def submit_order(self, request: OrderRequest, price: float) -> BrokerOrderResult:
        futu = self._futu()
        trade_ctx = futu.OpenSecTradeContext(
            host=self.host,
            port=self.port,
            filter_trdmarket=self._trade_market(futu),
        )
        try:
            ret, data = trade_ctx.place_order(
                price=price,
                qty=request.quantity,
                code=request.symbol,
                trd_side=self._trade_side(futu, request.side),
                order_type=futu.OrderType.NORMAL,
                trd_env=futu.TrdEnv.SIMULATE,
            )
            ok = ret == futu.RET_OK
            order_id = None
            raw = None
            if hasattr(data, "to_dict"):
                raw = data.to_dict(orient="records")
                if raw and "order_id" in raw[0]:
                    order_id = str(raw[0]["order_id"])
            return BrokerOrderResult(ok=ok, broker_order_id=order_id, message=str(data), raw={"data": raw})
        finally:
            trade_ctx.close()

    def _futu(self):
        try:
            import futu
        except ImportError as exc:
            raise RuntimeError("futu-api is not installed. Run `python3 -m pip install futu-api`.") from exc
        return futu

    def _trade_market(self, futu):
        mapping = {
            "CN": futu.TrdMarket.CN,
            "HK": futu.TrdMarket.HK,
            "US": futu.TrdMarket.US,
        }
        return mapping.get(self.market.upper(), futu.TrdMarket.CN)

    def _trade_side(self, futu, side: OrderSide):
        if side == OrderSide.BUY:
            return futu.TrdSide.BUY
        return futu.TrdSide.SELL


def build_broker(config: dict) -> Broker:
    broker_config = config.get("broker", {})
    if broker_config.get("dry_run", True):
        return DryRunBroker(prices=broker_config.get("prices", {}))
    if broker_config.get("type", "futu") != "futu":
        raise ValueError(f"unsupported broker type: {broker_config.get('type')}")
    return FutuSimulateBroker(
        host=broker_config.get("host", "127.0.0.1"),
        port=int(broker_config.get("port", 11111)),
        market=broker_config.get("market", "CN"),
    )
