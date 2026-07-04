import tempfile
import unittest
from pathlib import Path

from quant_agent.trading.brokers import DryRunBroker
from quant_agent.trading.gateway import TradingGateway
from quant_agent.trading.models import ModelAccount, OrderRequest, OrderSide, RiskLimits


class TradingGatewayTest(unittest.TestCase):
    def test_preview_enforces_model_whitelist_and_cash(self):
        with tempfile.TemporaryDirectory() as tmp:
            gateway = TradingGateway(
                accounts={
                    "model_a": ModelAccount(
                        model_id="model_a",
                        cash=1000,
                        symbols=["SZ.000001"],
                        risk=RiskLimits(max_order_value=800),
                    )
                },
                broker=DryRunBroker(prices={"SZ.000001": 10, "SH.600519": 100}),
                state_path=Path(tmp) / "state.json",
            )
            blocked_symbol = gateway.preview_order(
                OrderRequest(model_id="model_a", symbol="SH.600519", side=OrderSide.BUY, quantity=1)
            )
            self.assertFalse(blocked_symbol.ok)
            self.assertIn("whitelist", " ".join(blocked_symbol.reasons))

            blocked_value = gateway.preview_order(
                OrderRequest(model_id="model_a", symbol="SZ.000001", side=OrderSide.BUY, quantity=90)
            )
            self.assertFalse(blocked_value.ok)
            self.assertIn("max_order_value", " ".join(blocked_value.reasons))

    def test_submit_updates_only_requesting_model_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            gateway = TradingGateway(
                accounts={
                    "model_a": ModelAccount(model_id="model_a", cash=1000, symbols=["SZ.000001"]),
                    "model_b": ModelAccount(model_id="model_b", cash=1000, symbols=["SZ.000001"]),
                },
                broker=DryRunBroker(prices={"SZ.000001": 10}),
                state_path=Path(tmp) / "state.json",
            )
            result = gateway.submit_order(
                OrderRequest(model_id="model_a", symbol="SZ.000001", side=OrderSide.BUY, quantity=10)
            )
            self.assertTrue(result["ok"])
            self.assertEqual(gateway.account("model_a")["positions"]["SZ.000001"]["quantity"], 10)
            self.assertEqual(gateway.account("model_b")["positions"], {})

    def test_sell_without_position_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            gateway = TradingGateway(
                accounts={"model_a": ModelAccount(model_id="model_a", cash=1000, symbols=["SZ.000001"])},
                broker=DryRunBroker(prices={"SZ.000001": 10}),
                state_path=Path(tmp) / "state.json",
            )
            preview = gateway.preview_order(
                OrderRequest(model_id="model_a", symbol="SZ.000001", side=OrderSide.SELL, quantity=1)
            )
            self.assertFalse(preview.ok)
            self.assertIn("virtual position", " ".join(preview.reasons))


if __name__ == "__main__":
    unittest.main()
