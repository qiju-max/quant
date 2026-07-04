import json
from pathlib import Path
from typing import Dict

from .models import ModelAccount, RiskLimits


DEFAULT_CONFIG_PATH = Path("config/trading_gateway.json")


def default_config() -> dict:
    return {
        "broker": {
            "type": "futu",
            "host": "127.0.0.1",
            "port": 11111,
            "market": "CN",
            "dry_run": True,
        },
        "state_path": "data/trading_gateway/state.json",
        "models": {
            "model_a": {
                "cash": 100000,
                "symbols": ["SZ.000001", "SH.600519"],
                "risk": {
                    "max_order_value": 50000,
                    "max_daily_turnover": 200000,
                    "max_daily_orders": 20,
                    "allow_short": False,
                },
            }
        },
    }


def write_default_config(path: Path = DEFAULT_CONFIG_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(json.dumps(default_config(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_model_accounts(config: dict) -> Dict[str, ModelAccount]:
    accounts: Dict[str, ModelAccount] = {}
    for model_id, raw in config.get("models", {}).items():
        raw_risk = raw.get("risk", {})
        accounts[model_id] = ModelAccount(
            model_id=model_id,
            cash=float(raw.get("cash", 100_000.0)),
            symbols=list(raw.get("symbols", [])),
            risk=RiskLimits(
                max_order_value=float(raw_risk.get("max_order_value", 50_000.0)),
                max_daily_turnover=float(raw_risk.get("max_daily_turnover", 200_000.0)),
                max_daily_orders=int(raw_risk.get("max_daily_orders", 20)),
                allow_short=bool(raw_risk.get("allow_short", False)),
            ),
        )
    return accounts
