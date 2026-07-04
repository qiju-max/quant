#!/usr/bin/env python3
import argparse
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from quant_agent.data import load_daily_data
from quant_agent.strategy import generate_scores, make_strategy
from quant_agent.trading.gateway import _preview_to_dict, load_gateway_from_file, parse_order_request


def main() -> None:
    parser = argparse.ArgumentParser(description="Daily A-share simulated-account rebalance through the trading gateway.")
    parser.add_argument("--strategy-report", type=Path, default=Path("reports/strategies/f1d009afedc8a6f2.md"))
    parser.add_argument("--config-path", type=Path, default=Path("config/trading_gateway.json"))
    parser.add_argument("--data-dir", type=Path, default=Path("data/enriched/daily_qfq_ext"))
    parser.add_argument("--model-id", default="model_a")
    parser.add_argument("--portfolio-size", type=int, default=10)
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--allow-closed-market", action="store_true")
    parser.add_argument("--force", action="store_true", help="Ignore the per-day submit lock.")
    parser.add_argument("--lock-dir", type=Path, default=Path("data/trading_gateway/locks"))
    parser.add_argument("--output-dir", type=Path, default=Path("logs/trading_rebalance"))
    args = parser.parse_args()

    run_time = datetime.now().astimezone()
    trade_date = run_time.strftime("%Y-%m-%d")
    lock_path = args.lock_dir / f"{args.model_id}_{trade_date}.json"
    if args.submit and lock_path.exists() and not args.force:
        _finish(
            {
                "run_time": run_time.isoformat(),
                "trade_date": trade_date,
                "mode": "submit",
                "skipped": True,
                "skip_reason": f"submit lock already exists: {lock_path}",
            },
            args.output_dir,
            run_time,
        )
        return

    spec = _load_strategy(args.strategy_report)
    data = load_daily_data(args.data_dir)
    ranked = _rank_latest_targets(spec, data)
    targets = [_to_futu_symbol(symbol) for symbol, _score in ranked[: args.portfolio_size]]

    gateway = load_gateway_from_file(args.config_path)
    health = gateway.health()
    account = gateway.account(args.model_id)
    last_close = _latest_closes(args.data_dir, [symbol for symbol, _score in ranked[: args.portfolio_size]] + ["000001"])
    orders = _build_rebalance_orders(gateway, args.model_id, account, targets, last_close)

    market_open = _is_cn_market_open(health)
    result = {
        "run_time": run_time.isoformat(),
        "trade_date": trade_date,
        "strategy": {
            "fingerprint": spec.fingerprint,
            "thesis": spec.thesis,
            "report": str(args.strategy_report),
        },
        "data_last_date": max(bars[-1].date for bars in data.values()),
        "broker_health": health,
        "market_open": market_open,
        "mode": "submit" if args.submit else "preview",
        "targets": targets,
        "orders": [],
    }

    if args.submit and not market_open and not args.allow_closed_market:
        result["submit_blocked_reason"] = "CN market is not open according to Futu global_state."

    for order in orders:
        preview = gateway.preview_order(parse_order_request(order))
        row = {
            "order": order,
            "preview": _preview_to_dict(preview),
            "submitted": None,
        }
        if args.submit and preview.ok and (market_open or args.allow_closed_market):
            row["submitted"] = gateway.submit_order(parse_order_request(order))
        result["orders"].append(row)

    if _should_write_submit_lock(args.submit, result):
        args.lock_dir.mkdir(parents=True, exist_ok=True)
        lock_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result["submit_lock_path"] = str(lock_path)

    _finish(result, args.output_dir, run_time)


def _load_strategy(path: Path):
    text = path.read_text(encoding="utf-8")
    kind_match = re.search(r"- Kind: `(.*?)`", text)
    params_match = re.search(r"- Params: `(.*?)`", text)
    if not kind_match or not params_match:
        raise ValueError(f"Cannot parse strategy kind/params from {path}")
    return make_strategy(kind_match.group(1), json.loads(params_match.group(1)))


def _rank_latest_targets(spec, data) -> List[tuple]:
    rows = []
    for symbol, bars in data.items():
        scores = generate_scores(spec, bars)
        score = scores[-1] if scores else None
        latest = bars[-1]
        if score is None or latest.tradestatus == 0 or latest.is_st == 1:
            continue
        rows.append((symbol, float(score)))
    return sorted(rows, key=lambda item: item[1], reverse=True)


def _build_rebalance_orders(gateway, model_id: str, account: dict, targets: List[str], last_close: Dict[str, float]) -> List[dict]:
    orders = []
    positions = {symbol: int(pos.get("quantity", 0)) for symbol, pos in account["positions"].items()}
    for symbol, quantity in positions.items():
        if quantity > 0 and symbol not in targets:
            orders.append(_order(model_id, symbol, "sell", quantity, "daily rebalance: exit non-target holding"))

    cash = float(account["cash"])
    for order in orders:
        price = gateway.broker.latest_price(order["symbol"]) or last_close.get(order["symbol"], 0.0)
        cash += price * int(order["quantity"])

    per_slot_budget = cash / max(len(targets), 1)
    for symbol in targets:
        price = gateway.broker.latest_price(symbol) or last_close.get(symbol)
        if not price or price <= 0:
            continue
        desired_quantity = math.floor((per_slot_budget / price) / 100) * 100
        delta = desired_quantity - positions.get(symbol, 0)
        if delta >= 100:
            orders.append(_order(model_id, symbol, "buy", delta, "daily rebalance: enter target holding"))
        elif delta <= -100:
            orders.append(_order(model_id, symbol, "sell", abs(delta), "daily rebalance: trim target holding"))
    return orders


def _order(model_id: str, symbol: str, side: str, quantity: int, note: str) -> dict:
    return {"model_id": model_id, "symbol": symbol, "side": side, "quantity": quantity, "price": None, "note": note}


def _latest_closes(data_dir: Path, symbols: List[str]) -> Dict[str, float]:
    closes = {}
    for symbol in symbols:
        path = data_dir / f"{symbol}.csv"
        if not path.exists():
            continue
        lines = path.read_text(encoding="utf-8").strip().splitlines()
        if len(lines) < 2:
            continue
        header = lines[0].split(",")
        values = lines[-1].split(",")
        closes[_to_futu_symbol(symbol)] = float(values[header.index("close")])
    return closes


def _to_futu_symbol(symbol: str) -> str:
    plain = symbol.split(".")[0]
    return ("SH." if plain.startswith("6") else "SZ.") + plain


def _is_cn_market_open(health: dict) -> bool:
    data = str(health.get("broker", {}).get("data", ""))
    return "'market_sz': 'MORNING'" in data or "'market_sz': 'AFTERNOON'" in data or "'market_sh': 'MORNING'" in data or "'market_sh': 'AFTERNOON'" in data


def _should_write_submit_lock(submit: bool, result: dict) -> bool:
    if not submit or result.get("submit_blocked_reason"):
        return False
    if not result["orders"]:
        return True
    if any((row.get("submitted") or {}).get("ok") for row in result["orders"]):
        return True
    for row in result["orders"]:
        if not row["preview"]["ok"]:
            return False
        submitted = row.get("submitted")
        if submitted is None or not submitted.get("ok"):
            return False
    return True


def _finish(result: dict, output_dir: Path, run_time: datetime) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"rebalance_{run_time.strftime('%Y%m%d_%H%M%S')}.json"
    result["output_path"] = str(output_path)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
