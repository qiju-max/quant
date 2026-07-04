import json
from pathlib import Path
from typing import Dict, List, Optional

from .brokers import Broker, build_broker
from .config import load_config, parse_model_accounts
from .models import (
    BrokerOrderResult,
    ModelAccount,
    OrderPreview,
    OrderRequest,
    OrderSide,
    local_today_iso,
    utc_now_iso,
)


class TradingGateway:
    def __init__(self, accounts: Dict[str, ModelAccount], broker: Broker, state_path: Path):
        self.accounts = accounts
        self.broker = broker
        self.state_path = state_path
        self.state = self._load_state()
        self._ensure_accounts()

    def health(self) -> dict:
        broker_health = self.broker.health()
        return {
            "ok": bool(broker_health.get("ok")),
            "mode": "simulate-only",
            "models": sorted(self.accounts),
            "state_path": str(self.state_path),
            "broker": broker_health,
        }

    def list_models(self) -> dict:
        return {
            model_id: {
                "cash": account.cash,
                "symbols": account.symbols,
                "risk": account.risk.__dict__,
            }
            for model_id, account in sorted(self.accounts.items())
        }

    def account(self, model_id: str) -> dict:
        self._require_model(model_id)
        ledger = self.state["models"][model_id]
        return {
            "model_id": model_id,
            "cash": ledger["cash"],
            "positions": ledger["positions"],
            "daily": ledger["daily"],
        }

    def preview_order(self, request: OrderRequest) -> OrderPreview:
        account = self._require_model(request.model_id)
        reasons: List[str] = []
        if request.quantity <= 0:
            reasons.append("quantity must be positive")
        if account.symbols and request.symbol not in account.symbols:
            reasons.append(f"symbol {request.symbol} is not in the model whitelist")
        price = request.price or self.broker.latest_price(request.symbol)
        if price is None or price <= 0:
            reasons.append("price is required when latest broker price is unavailable")
            price = None
        value = float(request.quantity) * float(price or 0)
        if value > account.risk.max_order_value:
            reasons.append(f"order value {value:.2f} exceeds max_order_value {account.risk.max_order_value:.2f}")
        ledger = self.state["models"].get(request.model_id, {})
        daily = ledger.get("daily", {})
        if int(daily.get("orders", 0)) + 1 > account.risk.max_daily_orders:
            reasons.append("daily order count limit exceeded")
        if float(daily.get("turnover", 0.0)) + value > account.risk.max_daily_turnover:
            reasons.append("daily turnover limit exceeded")
        if request.side == OrderSide.BUY and value > float(ledger.get("cash", 0.0)):
            reasons.append("insufficient virtual cash")
        position_qty = int(ledger.get("positions", {}).get(request.symbol, {}).get("quantity", 0))
        if request.side == OrderSide.SELL and not account.risk.allow_short and request.quantity > position_qty:
            reasons.append("sell quantity exceeds virtual position")
        return OrderPreview(
            ok=not reasons,
            request=request,
            estimated_price=price,
            estimated_value=value,
            reasons=reasons,
        )

    def submit_order(self, request: OrderRequest) -> dict:
        preview = self.preview_order(request)
        if not preview.ok or preview.estimated_price is None:
            return {"ok": False, "preview": _preview_to_dict(preview), "broker": None}
        result = self.broker.submit_order(request, preview.estimated_price)
        if result.ok:
            self._apply_fill(request, preview.estimated_price, result)
            self._save_state()
        return {"ok": result.ok, "preview": _preview_to_dict(preview), "broker": result.__dict__}

    def _load_state(self) -> dict:
        if self.state_path.exists():
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        return {"models": {}, "orders": []}

    def _save_state(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(self.state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def _ensure_accounts(self) -> None:
        today = local_today_iso()
        for model_id, account in self.accounts.items():
            model_state = self.state["models"].setdefault(
                model_id,
                {"cash": account.cash, "positions": {}, "daily": {"date": today, "orders": 0, "turnover": 0.0}},
            )
            if model_state.get("daily", {}).get("date") != today:
                model_state["daily"] = {"date": today, "orders": 0, "turnover": 0.0}
        self._save_state()

    def _require_model(self, model_id: str) -> ModelAccount:
        if model_id not in self.accounts:
            raise KeyError(f"unknown model_id: {model_id}")
        return self.accounts[model_id]

    def _apply_fill(self, request: OrderRequest, price: float, result: BrokerOrderResult) -> None:
        model_state = self.state["models"][request.model_id]
        value = float(request.quantity) * price
        pos = model_state["positions"].setdefault(request.symbol, {"quantity": 0, "avg_cost": 0.0})
        if request.side == OrderSide.BUY:
            old_qty = int(pos["quantity"])
            new_qty = old_qty + request.quantity
            pos["avg_cost"] = ((old_qty * float(pos["avg_cost"])) + value) / new_qty
            pos["quantity"] = new_qty
            model_state["cash"] = float(model_state["cash"]) - value
        else:
            pos["quantity"] = int(pos["quantity"]) - request.quantity
            model_state["cash"] = float(model_state["cash"]) + value
            if int(pos["quantity"]) == 0:
                model_state["positions"].pop(request.symbol, None)
        model_state["daily"]["orders"] = int(model_state["daily"].get("orders", 0)) + 1
        model_state["daily"]["turnover"] = float(model_state["daily"].get("turnover", 0.0)) + value
        self.state["orders"].append(
            {
                "time": utc_now_iso(),
                "model_id": request.model_id,
                "symbol": request.symbol,
                "side": request.side.value,
                "quantity": request.quantity,
                "price": price,
                "value": value,
                "broker_order_id": result.broker_order_id,
                "note": request.note,
            }
        )


def load_gateway_from_file(path: Path) -> TradingGateway:
    config = load_config(path)
    return TradingGateway(
        accounts=parse_model_accounts(config),
        broker=build_broker(config),
        state_path=Path(config.get("state_path", "data/trading_gateway/state.json")),
    )


def parse_order_request(payload: dict) -> OrderRequest:
    return OrderRequest(
        model_id=payload["model_id"],
        symbol=payload["symbol"],
        side=OrderSide(payload["side"]),
        quantity=int(payload["quantity"]),
        price=float(payload["price"]) if payload.get("price") is not None else None,
        note=payload.get("note", ""),
    )


def _preview_to_dict(preview: OrderPreview) -> dict:
    return {
        "ok": preview.ok,
        "request": {
            "model_id": preview.request.model_id,
            "symbol": preview.request.symbol,
            "side": preview.request.side.value,
            "quantity": preview.request.quantity,
            "price": preview.request.price,
            "note": preview.request.note,
        },
        "estimated_price": preview.estimated_price,
        "estimated_value": preview.estimated_value,
        "reasons": preview.reasons,
    }
