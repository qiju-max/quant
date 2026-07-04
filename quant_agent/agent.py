import random
import time
from dataclasses import asdict
from pathlib import Path
from typing import Dict, List, Optional

from .backtest import run_backtest
from .data import load_daily_csv, load_daily_data, summarize_data_metadata
from .insights import write_research_insights
from .memory import ExperimentStore, read_jsonl
from .models import DailyBar
from .reporting import write_strategy_report
from .strategy import propose_strategy
from .universe import load_universe_symbols


class QuantResearchAgent:
    def __init__(
        self,
        data_dir: Path,
        experiment_dir: Path,
        seed: int = 20260621,
        annualized_threshold: float = 0.12,
        max_drawdown_floor: float = -0.35,
        portfolio_size: int = 10,
        min_holdings: int = 1,
        max_turnover_rate: float = 2.0,
        min_trade_volume: float = 0.0,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        universe_path: Optional[Path] = None,
        rebalance_frequency: str = "daily",
        commission_rate: float = 0.0003,
        stamp_tax_rate: float = 0.0005,
        slippage_rate: float = 0.0005,
        volume_participation: float = 0.0,
        impact_rate: float = 0.0,
        limit_up_threshold: float = 0.098,
        limit_down_threshold: float = 0.098,
        benchmark_path: Optional[Path] = None,
        benchmark_paths: Optional[List[Path]] = None,
        score_normalization: str = "none",
    ):
        self.data_dir = data_dir
        self.store = ExperimentStore(experiment_dir)
        self.rng = random.Random(seed + self.store.load_state().get("iteration", 0))
        self.annualized_threshold = annualized_threshold
        self.max_drawdown_floor = max_drawdown_floor
        self.portfolio_size = portfolio_size
        self.min_holdings = min_holdings
        self.max_turnover_rate = max_turnover_rate
        self.min_trade_volume = min_trade_volume
        self.start_date = start_date
        self.end_date = end_date
        self.universe_path = universe_path
        self.rebalance_frequency = rebalance_frequency
        self.commission_rate = commission_rate
        self.stamp_tax_rate = stamp_tax_rate
        self.slippage_rate = slippage_rate
        self.volume_participation = volume_participation
        self.impact_rate = impact_rate
        self.limit_up_threshold = limit_up_threshold
        self.limit_down_threshold = limit_down_threshold
        self.benchmark_path = benchmark_path
        self.benchmark_paths = benchmark_paths or []
        self.score_normalization = score_normalization
        symbols = load_universe_symbols(universe_path) if universe_path else None
        self.data: Dict[str, List[DailyBar]] = load_daily_data(data_dir, symbols=symbols)
        self.data_metadata = summarize_data_metadata(data_dir, symbols=symbols)
        self.benchmark = load_daily_csv(benchmark_path) if benchmark_path else None
        self.benchmarks = _load_benchmarks(self.benchmark_paths)

    def run(self, iterations: int) -> None:
        state = self.store.load_state()
        tried = set(state.get("tried_fingerprints", []))
        run_started_at = _timestamp()

        for _ in range(iterations):
            iteration = int(state.get("iteration", 0)) + 1
            self.store.write_heartbeat(
                {
                    "status": "running_iteration",
                    "started_at": run_started_at,
                    "updated_at": _timestamp(),
                    "iteration": iteration,
                    "requested_iterations": iterations,
                    "completed_in_this_run": iteration - int(state.get("iteration", 0)) - 1,
                }
            )
            history = list(read_jsonl(self.store.results_path))
            spec = propose_strategy(self.rng, tried, history=history)
            now = _timestamp()
            idea = {
                "iteration": iteration,
                "created_at": now,
                "fingerprint": spec.fingerprint,
                "kind": spec.kind,
                "params": spec.params,
                "thesis": spec.thesis,
            }
            self.store.record_idea(idea)

            result = run_backtest(
                spec,
                self.data,
                portfolio_size=self.portfolio_size,
                min_holdings=self.min_holdings,
                max_turnover_rate=self.max_turnover_rate,
                min_trade_volume=self.min_trade_volume,
                start_date=self.start_date,
                end_date=self.end_date,
                rebalance_frequency=self.rebalance_frequency,
                commission_rate=self.commission_rate,
                stamp_tax_rate=self.stamp_tax_rate,
                slippage_rate=self.slippage_rate,
                volume_participation=self.volume_participation,
                impact_rate=self.impact_rate,
                limit_up_threshold=self.limit_up_threshold,
                limit_down_threshold=self.limit_down_threshold,
                benchmark=self.benchmark,
                benchmarks=self.benchmarks,
                data_metadata=self.data_metadata,
                score_normalization=self.score_normalization,
            )
            record = result.to_dict()
            backtest_path = self.store.save_backtest(spec.fingerprint, record)

            summary = {
                "iteration": iteration,
                "created_at": now,
                "fingerprint": spec.fingerprint,
                "kind": spec.kind,
                "params": spec.params,
                "thesis": spec.thesis,
                "annualized_return": round(result.annualized_return, 6),
                "total_return": round(result.total_return, 6),
                "max_drawdown": round(result.max_drawdown, 6),
                "sharpe": round(result.sharpe, 6),
                "win_rate": round(result.win_rate, 6),
                "trade_count": result.trade_count,
                "portfolio_size": result.portfolio_size,
                "min_holdings": result.min_holdings,
                "max_turnover_rate": result.max_turnover_rate,
                "min_trade_volume": result.min_trade_volume,
                "average_turnover": round(result.average_turnover, 6),
                "average_cash_ratio": round(result.average_cash_ratio, 6),
                "rebalance_frequency": result.rebalance_frequency,
                "commission_rate": result.commission_rate,
                "stamp_tax_rate": result.stamp_tax_rate,
                "slippage_rate": result.slippage_rate,
                "volume_participation": result.volume_participation,
                "impact_rate": result.impact_rate,
                "score_normalization": result.score_normalization,
                "blocked_buys": result.blocked_buys,
                "blocked_sells": result.blocked_sells,
                "blocked_liquidity": result.blocked_liquidity,
                "suspended_days": result.suspended_days,
                "cash_days": result.cash_days,
                "benchmark_total_return": _round_optional(result.benchmark_total_return),
                "benchmark_annualized_return": _round_optional(result.benchmark_annualized_return),
                "excess_annualized_return": _round_optional(result.excess_annualized_return),
                "benchmarks": _round_benchmarks(result.benchmarks),
                "data_metadata": result.data_metadata,
                "backtest_path": str(backtest_path),
            }
            self.store.record_result(summary)

            if self._is_promising(result.annualized_return, result.max_drawdown, result.trade_count):
                self.store.record_best(
                    {
                        **summary,
                        "strategy_detail": asdict(spec),
                        "example_trades": [asdict(trade) for trade in result.examples],
                    }
                )
                write_strategy_report(self.store.root, spec.fingerprint)

            tried.add(spec.fingerprint)
            state["iteration"] = iteration
            state["tried_fingerprints"] = sorted(tried)
            state["last_result"] = summary
            self.store.save_state(state)
            self.store.write_heartbeat(
                {
                    "status": "iteration_complete",
                    "started_at": run_started_at,
                    "updated_at": _timestamp(),
                    "iteration": iteration,
                    "fingerprint": spec.fingerprint,
                    "annualized_return": round(result.annualized_return, 6),
                    "max_drawdown": round(result.max_drawdown, 6),
                }
            )

        write_research_insights(self.store.root)
        self.store.write_heartbeat(
            {
                "status": "run_complete",
                "started_at": run_started_at,
                "updated_at": _timestamp(),
                "iteration": self.store.load_state().get("iteration", 0),
                "requested_iterations": iterations,
            }
        )

    def best(self, limit: int = 5) -> List[dict]:
        rows = list(read_jsonl(self.store.results_path))
        rows.sort(key=lambda row: (row.get("annualized_return", -999), row.get("sharpe", -999)), reverse=True)
        return rows[:limit]

    def _is_promising(self, annualized_return: float, max_drawdown: float, trade_count: int) -> bool:
        return (
            annualized_return >= self.annualized_threshold
            and max_drawdown >= self.max_drawdown_floor
            and trade_count >= 5
        )


def supervise(
    data_dir: Path,
    experiment_dir: Path,
    iterations_per_run: int,
    max_runs: int,
    sleep_seconds: float,
    portfolio_size: int,
    min_holdings: int = 1,
    max_turnover_rate: float = 2.0,
    min_trade_volume: float = 0.0,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    universe_path: Optional[Path] = None,
    rebalance_frequency: str = "daily",
    commission_rate: float = 0.0003,
    stamp_tax_rate: float = 0.0005,
    slippage_rate: float = 0.0005,
    volume_participation: float = 0.0,
    impact_rate: float = 0.0,
    limit_up_threshold: float = 0.098,
    limit_down_threshold: float = 0.098,
    benchmark_path: Optional[Path] = None,
    benchmark_paths: Optional[List[Path]] = None,
    score_normalization: str = "none",
) -> None:
    for run_id in range(1, max_runs + 1):
        store = ExperimentStore(experiment_dir)
        store.record_supervisor({"run_id": run_id, "created_at": _timestamp(), "status": "started"})
        try:
            agent = QuantResearchAgent(
                data_dir=data_dir,
                experiment_dir=experiment_dir,
                portfolio_size=portfolio_size,
                min_holdings=min_holdings,
                max_turnover_rate=max_turnover_rate,
                min_trade_volume=min_trade_volume,
                start_date=start_date,
                end_date=end_date,
                universe_path=universe_path,
                rebalance_frequency=rebalance_frequency,
                commission_rate=commission_rate,
                stamp_tax_rate=stamp_tax_rate,
                slippage_rate=slippage_rate,
                volume_participation=volume_participation,
                impact_rate=impact_rate,
                limit_up_threshold=limit_up_threshold,
                limit_down_threshold=limit_down_threshold,
                benchmark_path=benchmark_path,
                benchmark_paths=benchmark_paths,
                score_normalization=score_normalization,
            )
            agent.run(iterations_per_run)
            store.record_supervisor({"run_id": run_id, "created_at": _timestamp(), "status": "completed"})
        except Exception as exc:
            store.record_supervisor({"run_id": run_id, "created_at": _timestamp(), "status": "failed", "error": repr(exc)})
            store.append_jsonl(
                experiment_dir / "supervisor_errors.jsonl",
                {"run_id": run_id, "created_at": _timestamp(), "error": repr(exc)},
            )
        time.sleep(sleep_seconds)


def _timestamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _round_optional(value: Optional[float]) -> Optional[float]:
    return round(value, 6) if value is not None else None


def _load_benchmarks(paths: List[Path]) -> Dict[str, List[DailyBar]]:
    return {path.stem: load_daily_csv(path) for path in paths}


def _round_benchmarks(benchmarks: Dict[str, Dict[str, Optional[float]]]) -> Dict[str, Dict[str, Optional[float]]]:
    return {
        name: {key: _round_optional(value) for key, value in metrics.items()}
        for name, metrics in benchmarks.items()
    }
