import unittest
from datetime import date, timedelta

from quant_agent.backtest import _normalize_scores_by_date, run_backtest
from quant_agent.analytics import annual_returns, max_drawdown_period, monthly_returns
from quant_agent.evaluation import _data_signature, _oos_score, _rolling_date_splits, _uses_excluded_factor
from quant_agent.models import DailyBar
from quant_agent.strategy import make_strategy, generate_scores, propose_strategy


class BacktestConstraintTest(unittest.TestCase):
    def test_limit_up_blocks_buy(self):
        data = {
            "000001": _bars(_series(90, 10.0, 0.01), _limit_up_opens(90, 10.0)),
            "000002": _bars(_series(90, 10.0, 0.001)),
        }
        spec = make_strategy("ma_cross", {"fast": 1, "slow": 2})
        result = run_backtest(spec, data, portfolio_size=1, limit_up_threshold=0.098)
        self.assertGreaterEqual(result.blocked_buys, 1)

    def test_weekly_rebalance_reduces_turnover(self):
        data = {
            "000001": _bars(_series(90, 10.0, 0.002)),
            "000002": _bars(_alternating_series(90, 10.0)),
        }
        spec = make_strategy("ma_cross", {"fast": 1, "slow": 2})
        daily = run_backtest(spec, data, portfolio_size=1, rebalance_frequency="daily")
        weekly = run_backtest(spec, data, portfolio_size=1, rebalance_frequency="weekly")
        self.assertLessEqual(weekly.average_turnover, daily.average_turnover)
        self.assertEqual(weekly.rebalance_frequency, "weekly")

    def test_factor_combo_scores_and_backtests(self):
        bars = _bars(_series(100, 10.0, 0.003))
        spec = make_strategy(
            "factor_combo",
            {
                "factors": [
                    {"name": "momentum", "window": 10, "weight": 1.0},
                    {"name": "low_volatility", "window": 20, "weight": 0.5},
                ],
                "min_score": -0.01,
            },
        )
        scores = generate_scores(spec, bars)
        self.assertEqual(len(scores), len(bars))
        self.assertTrue(any(score is not None for score in scores))
        result = run_backtest(spec, {"000001": bars, "000002": _bars(_series(100, 9.0, 0.001))}, portfolio_size=1)
        self.assertGreaterEqual(result.trade_count, 1)

    def test_score_normalization_rank_and_zscore(self):
        raw = {
            "000001": {"2024-01-02": 10.0},
            "000002": {"2024-01-02": 20.0},
            "000003": {"2024-01-02": 30.0},
        }
        ranked = _normalize_scores_by_date(raw, "rank")
        self.assertEqual(ranked["000001"]["2024-01-02"], 0.0)
        self.assertEqual(ranked["000002"]["2024-01-02"], 0.5)
        self.assertEqual(ranked["000003"]["2024-01-02"], 1.0)
        zscored = _normalize_scores_by_date(raw, "zscore")
        self.assertAlmostEqual(sum(zscored[s]["2024-01-02"] for s in zscored), 0.0)

    def test_backtest_records_score_normalization(self):
        data = {
            "000001": _bars(_series(100, 10.0, 0.002)),
            "000002": _bars(_series(100, 9.0, 0.001)),
        }
        spec = make_strategy("ma_cross", {"fast": 1, "slow": 2})
        result = run_backtest(spec, data, portfolio_size=1, score_normalization="rank")
        self.assertEqual(result.score_normalization, "rank")

    def test_missing_holding_day_is_retained_as_suspended(self):
        held = _bars(_series(100, 10.0, 0.002))
        missing_one_day = [bar for bar in held if bar.date != "2024-02-15"]
        data = {
            "000001": missing_one_day,
            "000002": _bars(_series(100, 9.0, 0.001)),
        }
        spec = make_strategy("ma_cross", {"fast": 1, "slow": 2})
        result = run_backtest(spec, data, portfolio_size=1, rebalance_frequency="weekly")
        self.assertGreaterEqual(result.suspended_days, 1)

    def test_multiple_benchmarks_are_reported(self):
        data = {
            "000001": _bars(_series(100, 10.0, 0.002)),
            "000002": _bars(_series(100, 9.0, 0.001)),
        }
        benchmarks = {
            "bench_a": _bars(_series(100, 100.0, 0.001)),
            "bench_b": _bars(_series(100, 100.0, -0.001)),
        }
        spec = make_strategy("ma_cross", {"fast": 1, "slow": 2})
        result = run_backtest(spec, data, portfolio_size=1, benchmarks=benchmarks)
        self.assertEqual(set(result.benchmarks), {"bench_a", "bench_b"})
        self.assertIsNotNone(result.benchmarks["bench_a"]["excess_annualized_return"])

    def test_cash_slots_reduce_return_when_not_fully_invested(self):
        data = {
            "000001": _bars(_series(100, 10.0, 0.004)),
            "000002": _bars(_series(100, 10.0, -0.002)),
        }
        spec = make_strategy("ma_cross", {"fast": 1, "slow": 2})
        concentrated = run_backtest(spec, data, portfolio_size=1)
        with_cash = run_backtest(spec, data, portfolio_size=2)
        self.assertGreater(concentrated.total_return, with_cash.total_return)
        self.assertGreater(with_cash.average_cash_ratio, 0.0)

    def test_max_turnover_limits_rebalance_trades(self):
        data = {
            "000001": _bars(_series(100, 10.0, 0.002)),
            "000002": _bars(_alternating_series(100, 10.0)),
            "000003": _bars(_series(100, 8.0, 0.001)),
        }
        spec = make_strategy("ma_cross", {"fast": 1, "slow": 2})
        unconstrained = run_backtest(spec, data, portfolio_size=2, max_turnover_rate=2.0)
        constrained = run_backtest(spec, data, portfolio_size=2, max_turnover_rate=0.5)
        self.assertLessEqual(constrained.average_turnover, unconstrained.average_turnover)

    def test_min_trade_volume_blocks_low_liquidity_trades(self):
        data = {
            "000001": _bars(_series(100, 10.0, 0.004), volumes=[10.0] * 100),
            "000002": _bars(_series(100, 9.0, 0.001), volumes=[1_000_000.0] * 100),
        }
        spec = make_strategy("ma_cross", {"fast": 1, "slow": 2})
        result = run_backtest(spec, data, portfolio_size=1, min_trade_volume=1000.0)
        self.assertGreater(result.blocked_liquidity, 0)

    def test_tradestatus_and_st_block_new_buys(self):
        bars = _bars(_series(100, 10.0, 0.003))
        blocked = [
            DailyBar(
                date=bar.date,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                volume=bar.volume,
                tradestatus=0 if i > 5 else 1,
                is_st=1 if i > 5 else 0,
            )
            for i, bar in enumerate(bars)
        ]
        data = {
            "000001": blocked,
            "000002": _bars(_series(100, 9.0, 0.001)),
        }
        spec = make_strategy("ma_cross", {"fast": 1, "slow": 2})
        result = run_backtest(spec, data, portfolio_size=1, rebalance_frequency="weekly")
        self.assertGreaterEqual(result.suspended_days, 1)

    def test_explicit_limit_prices_block_trades(self):
        data = {
            "000001": _bars(_series(100, 10.0, 0.004), limit_up=True),
            "000002": _bars(_series(100, 9.0, 0.001)),
        }
        spec = make_strategy("ma_cross", {"fast": 1, "slow": 2})
        result = run_backtest(spec, data, portfolio_size=1)
        self.assertGreaterEqual(result.blocked_buys, 1)

    def test_volume_impact_reduces_return(self):
        data = {
            "000001": _bars(_series(100, 10.0, 0.004)),
            "000002": _bars(_series(100, 9.0, 0.001)),
        }
        spec = make_strategy("ma_cross", {"fast": 1, "slow": 2})
        no_impact = run_backtest(spec, data, portfolio_size=1, volume_participation=0.0, impact_rate=0.0)
        with_impact = run_backtest(spec, data, portfolio_size=1, volume_participation=0.2, impact_rate=0.05)
        self.assertLess(with_impact.total_return, no_impact.total_return)

    def test_strategy_mutation_uses_quality_history(self):
        import random

        history = [
            {
                "kind": "rsi_reversion",
                "params": {"window": 10, "buy_below": 30, "sell_above": 65},
                "annualized_return": 0.5,
                "max_drawdown": -0.9,
                "sharpe": -1.0,
                "average_turnover": 0.9,
                "average_cash_ratio": 0.8,
                "trade_count": 50,
            },
            {
                "kind": "volume_momentum",
                "params": {"price_window": 20, "volume_window": 20, "min_price_roc": 0.05},
                "annualized_return": 0.2,
                "max_drawdown": -0.05,
                "sharpe": 2.0,
                "average_turnover": 0.05,
                "average_cash_ratio": 0.05,
                "trade_count": 50,
            },
        ]
        rng = random.Random(7)
        specs = [propose_strategy(rng, set(), history=history) for _ in range(20)]
        self.assertTrue(any(spec.kind == "volume_momentum" for spec in specs))

    def test_weighted_search_prefers_factor_combo(self):
        import random

        rng = random.Random(2026)
        specs = [propose_strategy(rng, set()) for _ in range(50)]
        factor_count = sum(1 for spec in specs if spec.kind == "factor_combo")
        self.assertGreaterEqual(factor_count, 20)

    def test_equity_curve_analytics(self):
        curve = [
            {"date": "2024-01-02", "equity": 1.0},
            {"date": "2024-01-31", "equity": 1.1},
            {"date": "2024-02-01", "equity": 1.05},
            {"date": "2024-02-29", "equity": 0.9},
            {"date": "2025-01-02", "equity": 1.2},
        ]
        self.assertAlmostEqual(monthly_returns(curve)["2024-01"], 0.1)
        self.assertAlmostEqual(annual_returns(curve)["2024"], -0.1)
        dd = max_drawdown_period(curve)
        self.assertEqual(dd["start_date"], "2024-01-31")
        self.assertEqual(dd["trough_date"], "2024-02-29")

    def test_oos_score_penalizes_negative_test_excess(self):
        validation = {
            "annualized_return": 0.2,
            "excess_annualized_return": 0.1,
            "max_drawdown": -0.1,
            "average_cash_ratio": 0.0,
            "sharpe": 1.0,
        }
        higher_absolute_negative_excess = {
            "annualized_return": 0.22,
            "excess_annualized_return": -0.1,
            "max_drawdown": -0.1,
            "average_cash_ratio": 0.0,
            "sharpe": 1.0,
        }
        lower_absolute_positive_excess = {
            "annualized_return": 0.18,
            "excess_annualized_return": 0.03,
            "max_drawdown": -0.1,
            "average_cash_ratio": 0.0,
            "sharpe": 1.0,
        }
        self.assertGreater(
            _oos_score(validation, lower_absolute_positive_excess),
            _oos_score(validation, higher_absolute_negative_excess),
        )

    def test_oos_score_rejects_negative_test_excess_even_with_strong_validation(self):
        strong_validation = {
            "annualized_return": 0.95,
            "excess_annualized_return": 0.85,
            "max_drawdown": -0.17,
            "average_cash_ratio": 0.02,
            "sharpe": 2.5,
        }
        negative_test_excess = {
            "annualized_return": 0.28,
            "excess_annualized_return": -0.02,
            "max_drawdown": -0.12,
            "average_cash_ratio": 0.01,
            "sharpe": 1.3,
        }
        modest_validation = {
            "annualized_return": 0.05,
            "excess_annualized_return": 0.02,
            "max_drawdown": -0.12,
            "average_cash_ratio": 0.05,
            "sharpe": 0.4,
        }
        positive_test_excess = {
            "annualized_return": 0.12,
            "excess_annualized_return": 0.02,
            "max_drawdown": -0.12,
            "average_cash_ratio": 0.05,
            "sharpe": 0.6,
        }
        self.assertGreater(
            _oos_score(modest_validation, positive_test_excess),
            _oos_score(strong_validation, negative_test_excess),
        )

    def test_data_signature_changes_when_enriched_fields_change(self):
        base = {
            "000001": [
                DailyBar(
                    date="2024-01-02",
                    open=10.0,
                    high=10.5,
                    low=9.8,
                    close=10.2,
                    volume=100000,
                    asset_turn_ratio=0.1,
                )
            ]
        }
        changed = {
            "000001": [
                DailyBar(
                    date="2024-01-02",
                    open=10.0,
                    high=10.5,
                    low=9.8,
                    close=10.2,
                    volume=100000,
                    asset_turn_ratio=0.2,
                )
            ]
        }
        self.assertEqual(_data_signature(base)["rows"], _data_signature(changed)["rows"])
        self.assertNotEqual(
            _data_signature(base)["content_hash"],
            _data_signature(changed)["content_hash"],
        )

    def test_uses_excluded_factor(self):
        row = {
            "kind": "factor_combo",
            "params": {"factors": [{"name": "index_zz500"}, {"name": "value_ps"}]},
        }
        self.assertTrue(_uses_excluded_factor(row, {"index_zz500"}))
        self.assertFalse(_uses_excluded_factor(row, {"index_hs300"}))

    def test_rolling_date_splits(self):
        data = {"000001": _bars(_series(1400, 10.0, 0.0001))}
        windows = _rolling_date_splits(data, train_days=756, validation_days=252, test_days=252, step_days=126)
        self.assertGreaterEqual(len(windows), 2)
        self.assertEqual(windows[0]["name"], "wf_1")
        self.assertLess(windows[0]["train_start"], windows[0]["validation_start"])
        self.assertLess(windows[0]["validation_start"], windows[0]["test_start"])


def _bars(closes, opens=None, volumes=None, limit_up=False):
    opens = opens or closes
    volumes = volumes or [1000000.0] * len(closes)
    bars = []
    current = date(2024, 1, 1)
    for i, close in enumerate(closes, start=1):
        open_ = opens[i - 1]
        bars.append(
            DailyBar(
                date=current.isoformat(),
                open=float(open_),
                high=float(max(open_, close) * 1.01),
                low=float(min(open_, close) * 0.99),
                close=float(close),
                volume=float(volumes[i - 1]),
                limit_up=float(open_) if limit_up else None,
            )
        )
        current += timedelta(days=1)
    return bars


def _series(length, start, step):
    return [round(start * (1.0 + step) ** i, 4) for i in range(length)]


def _alternating_series(length, start):
    values = []
    price = start
    for i in range(length):
        price *= 1.012 if i % 2 == 0 else 0.992
        values.append(round(price, 4))
    return values


def _limit_up_opens(length, start):
    closes = _series(length, start, 0.01)
    opens = list(closes)
    for i in range(2, min(length, 12)):
        opens[i] = round(closes[i - 1] * 1.1, 4)
    return opens


if __name__ == "__main__":
    unittest.main()
