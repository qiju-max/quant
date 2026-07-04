import hashlib
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .backtest import run_backtest
from .data import load_daily_csv, load_daily_data
from .memory import ExperimentStore, read_jsonl
from .models import StrategySpec
from .scoring import quality_score
from .universe import load_universe_symbols


_DATA_SIGNATURE_CACHE: Dict[int, dict] = {}
_SERIES_SIGNATURE_CACHE: Dict[int, dict] = {}


def evaluate_strategy(
    data_dir: Path,
    experiment_dir: Path,
    fingerprint: Optional[str] = None,
    portfolio_size: int = 10,
    min_holdings: int = 1,
    max_turnover_rate: float = 2.0,
    min_trade_volume: float = 0.0,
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
    universe_path: Optional[Path] = None,
    score_normalization: str = "none",
) -> Dict[str, object]:
    store = ExperimentStore(experiment_dir)
    rows = list(read_jsonl(store.results_path))
    if not rows:
        raise ValueError(f"No result records found in {store.results_path}")
    rows.sort(key=lambda row: (row.get("annualized_return", -999), row.get("sharpe", -999)), reverse=True)
    selected = _find_strategy(rows, fingerprint)
    spec = StrategySpec(
        kind=selected["kind"],
        params=selected["params"],
        thesis=selected["thesis"],
        fingerprint=selected["fingerprint"],
    )
    data = load_daily_data(data_dir)
    if universe_path:
        allowed = set(load_universe_symbols(universe_path))
        data = {symbol: bars for symbol, bars in data.items() if symbol in allowed}
    benchmark = load_daily_csv(benchmark_path) if benchmark_path else None
    benchmarks = {path.stem: load_daily_csv(path) for path in (benchmark_paths or [])}
    splits = _date_splits(data)
    cache_dir = _evaluation_cache_dir(store)
    return {
        "fingerprint": spec.fingerprint,
        "kind": spec.kind,
        "params": spec.params,
        "thesis": spec.thesis,
        "portfolio_size": portfolio_size,
        "min_holdings": min_holdings,
        "max_turnover_rate": max_turnover_rate,
        "min_trade_volume": min_trade_volume,
        "rebalance_frequency": rebalance_frequency,
        "score_normalization": score_normalization,
        "splits": _summarize_strategy_splits(
            spec,
            data,
            splits,
            portfolio_size,
            min_holdings,
            max_turnover_rate,
            min_trade_volume,
            rebalance_frequency,
            commission_rate,
            stamp_tax_rate,
            slippage_rate,
            volume_participation,
            impact_rate,
            limit_up_threshold,
            limit_down_threshold,
            benchmark,
            benchmarks,
            score_normalization,
            cache_dir,
        ),
    }


def rank_oos_strategies(
    data_dir: Path,
    experiment_dir: Path,
    limit: int = 10,
    candidate_pool: int = 50,
    portfolio_size: int = 10,
    min_holdings: int = 1,
    max_turnover_rate: float = 2.0,
    min_trade_volume: float = 0.0,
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
    universe_path: Optional[Path] = None,
    exclude_factors: Optional[List[str]] = None,
    include_fingerprints: Optional[List[str]] = None,
    score_normalization: str = "none",
    previous_rank_path: Optional[Path] = None,
) -> Dict[str, object]:
    """Rank historical candidates by split robustness instead of full-sample return."""
    store = ExperimentStore(experiment_dir)
    rows = list(read_jsonl(store.results_path))
    if not rows:
        raise ValueError(f"No result records found in {store.results_path}")

    excluded = set(exclude_factors or [])
    rows_by_fingerprint = {
        row.get("fingerprint"): row for row in rows if row.get("fingerprint")
    }
    candidate_rows = [
        row for row in sorted(rows, key=quality_score, reverse=True)
        if not _uses_excluded_factor(row, excluded)
    ][:candidate_pool]
    included = []
    missing_included = []
    seen = {row.get("fingerprint") for row in candidate_rows}
    for fingerprint in include_fingerprints or []:
        row = rows_by_fingerprint.get(fingerprint)
        if row is None:
            missing_included.append(fingerprint)
            continue
        if _uses_excluded_factor(row, excluded):
            missing_included.append(fingerprint)
            continue
        if fingerprint not in seen:
            candidate_rows.append(row)
            seen.add(fingerprint)
        included.append(fingerprint)
    data = load_daily_data(data_dir)
    if universe_path:
        allowed = set(load_universe_symbols(universe_path))
        data = {symbol: bars for symbol, bars in data.items() if symbol in allowed}
    benchmark = load_daily_csv(benchmark_path) if benchmark_path else None
    benchmarks = {path.stem: load_daily_csv(path) for path in (benchmark_paths or [])}
    splits = _date_splits(data)
    cache_dir = _evaluation_cache_dir(store)
    evaluation_config = _evaluation_config(
        data,
        benchmark,
        benchmarks,
        splits,
        portfolio_size,
        min_holdings,
        max_turnover_rate,
        min_trade_volume,
        rebalance_frequency,
        commission_rate,
        stamp_tax_rate,
        slippage_rate,
        volume_participation,
        impact_rate,
        limit_up_threshold,
        limit_down_threshold,
        score_normalization,
    )
    previous_by_fingerprint = {}
    if previous_rank_path:
        previous_rank = json.loads(previous_rank_path.read_text(encoding="utf-8"))
        if previous_rank.get("evaluation_config") == evaluation_config:
            previous_rows = previous_rank.get("ranked_all") or previous_rank.get("ranked") or []
            previous_by_fingerprint = {
                row.get("fingerprint"): row for row in previous_rows if row.get("fingerprint")
            }

    ranked = []
    for row in candidate_rows:
        previous_row = previous_by_fingerprint.get(row.get("fingerprint"))
        if previous_row is not None:
            ranked.append(previous_row)
            continue
        spec = StrategySpec(
            kind=row["kind"],
            params=row["params"],
            thesis=row["thesis"],
            fingerprint=row["fingerprint"],
        )
        split_summaries = _summarize_strategy_splits(
            spec,
            data,
            splits,
            portfolio_size,
            min_holdings,
            max_turnover_rate,
            min_trade_volume,
            rebalance_frequency,
            commission_rate,
            stamp_tax_rate,
            slippage_rate,
            volume_participation,
            impact_rate,
            limit_up_threshold,
            limit_down_threshold,
            benchmark,
            benchmarks,
            score_normalization,
            cache_dir,
        )
        split_by_name = {split["name"]: split for split in split_summaries}
        validation = split_by_name["validation"]
        test = split_by_name["test"]
        train = split_by_name["train"]
        score = _oos_score(validation, test)
        ranked.append(
            {
                "fingerprint": spec.fingerprint,
                "kind": spec.kind,
                "params": spec.params,
                "thesis": spec.thesis,
                "oos_score": round(score, 6),
                "full_sample_quality": round(quality_score(row), 6),
                "full_sample_annualized_return": row.get("annualized_return"),
                "train": _compact_split(train),
                "validation": _compact_split(validation),
                "test": _compact_split(test),
            }
        )

    ranked.sort(key=lambda row: row["oos_score"], reverse=True)
    return {
        "candidate_pool": len(candidate_rows),
        "limit": limit,
        "excluded_factors": sorted(excluded),
        "included_fingerprints": included,
        "missing_included_fingerprints": missing_included,
        "previous_rank_path": str(previous_rank_path) if previous_rank_path else None,
        "reused_previous_count": len(previous_by_fingerprint),
        "evaluation_config": evaluation_config,
        "ranked_all": ranked,
        "ranked": ranked[:limit],
    }


def rank_stress_strategies(
    data_dir: Path,
    experiment_dir: Path,
    stress_start_date: str,
    stress_end_date: str,
    limit: int = 10,
    candidate_pool: int = 50,
    portfolio_size: int = 10,
    min_holdings: int = 1,
    max_turnover_rate: float = 2.0,
    min_trade_volume: float = 0.0,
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
    universe_path: Optional[Path] = None,
    exclude_factors: Optional[List[str]] = None,
    include_fingerprints: Optional[List[str]] = None,
    score_normalization: str = "none",
    oos_rank_path: Optional[Path] = None,
) -> Dict[str, object]:
    """Rank OOS candidates again with an explicit stress period lens."""
    if oos_rank_path:
        oos_rank = json.loads(oos_rank_path.read_text(encoding="utf-8"))
    else:
        oos_rank = rank_oos_strategies(
            data_dir=data_dir,
            experiment_dir=experiment_dir,
            limit=candidate_pool,
            candidate_pool=candidate_pool,
            portfolio_size=portfolio_size,
            min_holdings=min_holdings,
            max_turnover_rate=max_turnover_rate,
            min_trade_volume=min_trade_volume,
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
            universe_path=universe_path,
            exclude_factors=exclude_factors,
            include_fingerprints=include_fingerprints,
            score_normalization=score_normalization,
        )
    data = load_daily_data(data_dir)
    if universe_path:
        allowed = set(load_universe_symbols(universe_path))
        data = {symbol: bars for symbol, bars in data.items() if symbol in allowed}
    benchmark = load_daily_csv(benchmark_path) if benchmark_path else None
    benchmarks = {path.stem: load_daily_csv(path) for path in (benchmark_paths or [])}
    if oos_rank_path and include_fingerprints:
        store = ExperimentStore(experiment_dir)
        rows = list(read_jsonl(store.results_path))
        rows_by_fingerprint = {row.get("fingerprint"): row for row in rows if row.get("fingerprint")}
        ranked_by_fingerprint = {row.get("fingerprint"): row for row in oos_rank.get("ranked", [])}
        excluded = set(oos_rank.get("excluded_factors") or exclude_factors or [])
        included = list(oos_rank.get("included_fingerprints") or [])
        missing_included = list(oos_rank.get("missing_included_fingerprints") or [])
        splits = _date_splits(data)
        cache_dir = _evaluation_cache_dir(store)
        for fingerprint in include_fingerprints:
            if fingerprint in ranked_by_fingerprint:
                if fingerprint not in included:
                    included.append(fingerprint)
                continue
            row = rows_by_fingerprint.get(fingerprint)
            if row is None or _uses_excluded_factor(row, excluded):
                if fingerprint not in missing_included:
                    missing_included.append(fingerprint)
                continue
            spec = StrategySpec(
                kind=row["kind"],
                params=row["params"],
                thesis=row["thesis"],
                fingerprint=row["fingerprint"],
            )
            split_summaries = _summarize_strategy_splits(
                spec,
                data,
                splits,
                portfolio_size,
                min_holdings,
                max_turnover_rate,
                min_trade_volume,
                rebalance_frequency,
                commission_rate,
                stamp_tax_rate,
                slippage_rate,
                volume_participation,
                impact_rate,
                limit_up_threshold,
                limit_down_threshold,
                benchmark,
                benchmarks,
                score_normalization,
                cache_dir,
            )
            split_by_name = {split["name"]: split for split in split_summaries}
            validation = split_by_name["validation"]
            test = split_by_name["test"]
            train = split_by_name["train"]
            appended = {
                "fingerprint": spec.fingerprint,
                "kind": spec.kind,
                "params": spec.params,
                "thesis": spec.thesis,
                "oos_score": round(_oos_score(validation, test), 6),
                "full_sample_quality": round(quality_score(row), 6),
                "full_sample_annualized_return": row.get("annualized_return"),
                "train": _compact_split(train),
                "validation": _compact_split(validation),
                "test": _compact_split(test),
            }
            oos_rank.setdefault("ranked", []).append(appended)
            ranked_by_fingerprint[fingerprint] = appended
            if fingerprint not in included:
                included.append(fingerprint)
        oos_rank["included_fingerprints"] = included
        oos_rank["missing_included_fingerprints"] = missing_included

    ranked = []
    for row in oos_rank["ranked"]:
        spec = StrategySpec(
            kind=row["kind"],
            params=row["params"],
            thesis=row["thesis"],
            fingerprint=row["fingerprint"],
        )
        stress = _summarize_split(
            "stress",
            stress_start_date,
            stress_end_date,
            spec,
            data,
            portfolio_size,
            min_holdings,
            max_turnover_rate,
            min_trade_volume,
            rebalance_frequency,
            commission_rate,
            stamp_tax_rate,
            slippage_rate,
            volume_participation,
            impact_rate,
            limit_up_threshold,
            limit_down_threshold,
            benchmark,
            benchmarks,
            score_normalization,
        )
        score = _stress_score(row["test"], stress)
        ranked.append({**row, "stress_score": round(score, 6), "stress": _compact_split(stress)})

    ranked.sort(key=lambda row: row["stress_score"], reverse=True)
    return {
        "candidate_pool": oos_rank["candidate_pool"],
        "limit": limit,
        "excluded_factors": oos_rank["excluded_factors"],
        "included_fingerprints": oos_rank["included_fingerprints"],
        "missing_included_fingerprints": oos_rank["missing_included_fingerprints"],
        "stress_start_date": stress_start_date,
        "stress_end_date": stress_end_date,
        "oos_rank_path": str(oos_rank_path) if oos_rank_path else None,
        "ranked": ranked[:limit],
    }


def rank_walk_forward_strategies(
    data_dir: Path,
    experiment_dir: Path,
    limit: int = 10,
    candidate_pool: int = 50,
    portfolio_size: int = 10,
    min_holdings: int = 1,
    max_turnover_rate: float = 2.0,
    min_trade_volume: float = 0.0,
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
    universe_path: Optional[Path] = None,
    exclude_factors: Optional[List[str]] = None,
    include_fingerprints: Optional[List[str]] = None,
    score_normalization: str = "none",
    train_days: int = 504,
    validation_days: int = 252,
    test_days: int = 252,
    step_days: int = 126,
) -> Dict[str, object]:
    """Rank candidates over rolling train/validation/test windows."""
    store = ExperimentStore(experiment_dir)
    rows = list(read_jsonl(store.results_path))
    if not rows:
        raise ValueError(f"No result records found in {store.results_path}")

    excluded = set(exclude_factors or [])
    rows_by_fingerprint = {row.get("fingerprint"): row for row in rows if row.get("fingerprint")}
    candidate_rows = [
        row for row in sorted(rows, key=quality_score, reverse=True)
        if not _uses_excluded_factor(row, excluded)
    ][:candidate_pool]
    included = []
    missing_included = []
    seen = {row.get("fingerprint") for row in candidate_rows}
    for fingerprint in include_fingerprints or []:
        row = rows_by_fingerprint.get(fingerprint)
        if row is None or _uses_excluded_factor(row, excluded):
            missing_included.append(fingerprint)
            continue
        if fingerprint not in seen:
            candidate_rows.append(row)
            seen.add(fingerprint)
        included.append(fingerprint)

    data = load_daily_data(data_dir)
    if universe_path:
        allowed = set(load_universe_symbols(universe_path))
        data = {symbol: bars for symbol, bars in data.items() if symbol in allowed}
    benchmark = load_daily_csv(benchmark_path) if benchmark_path else None
    benchmarks = {path.stem: load_daily_csv(path) for path in (benchmark_paths or [])}
    windows = _rolling_date_splits(data, train_days, validation_days, test_days, step_days)

    ranked = []
    for row in candidate_rows:
        spec = StrategySpec(
            kind=row["kind"],
            params=row["params"],
            thesis=row["thesis"],
            fingerprint=row["fingerprint"],
        )
        window_rows = []
        scores = []
        positive_test_excess = 0
        min_test_return = None
        for window in windows:
            train = _summarize_split(
                "train",
                window["train_start"],
                window["train_end"],
                spec,
                data,
                portfolio_size,
                min_holdings,
                max_turnover_rate,
                min_trade_volume,
                rebalance_frequency,
                commission_rate,
                stamp_tax_rate,
                slippage_rate,
                volume_participation,
                impact_rate,
                limit_up_threshold,
                limit_down_threshold,
                benchmark,
                benchmarks,
                score_normalization,
            )
            validation = _summarize_split(
                "validation",
                window["validation_start"],
                window["validation_end"],
                spec,
                data,
                portfolio_size,
                min_holdings,
                max_turnover_rate,
                min_trade_volume,
                rebalance_frequency,
                commission_rate,
                stamp_tax_rate,
                slippage_rate,
                volume_participation,
                impact_rate,
                limit_up_threshold,
                limit_down_threshold,
                benchmark,
                benchmarks,
                score_normalization,
            )
            test = _summarize_split(
                "test",
                window["test_start"],
                window["test_end"],
                spec,
                data,
                portfolio_size,
                min_holdings,
                max_turnover_rate,
                min_trade_volume,
                rebalance_frequency,
                commission_rate,
                stamp_tax_rate,
                slippage_rate,
                volume_participation,
                impact_rate,
                limit_up_threshold,
                limit_down_threshold,
                benchmark,
                benchmarks,
                score_normalization,
            )
            score = _oos_score(validation, test)
            scores.append(score)
            if float(test.get("excess_annualized_return") or 0.0) > 0:
                positive_test_excess += 1
            test_return = float(test.get("annualized_return") or 0.0)
            min_test_return = test_return if min_test_return is None else min(min_test_return, test_return)
            window_rows.append({
                "window": window["name"],
                "oos_score": round(score, 6),
                "train": _compact_split(train),
                "validation": _compact_split(validation),
                "test": _compact_split(test),
            })
        average_score = sum(scores) / len(scores) if scores else -999.0
        stability_bonus = positive_test_excess / len(windows) if windows else 0.0
        ranked.append({
            "fingerprint": spec.fingerprint,
            "kind": spec.kind,
            "params": spec.params,
            "thesis": spec.thesis,
            "walk_forward_score": round(average_score + 0.15 * stability_bonus, 6),
            "average_oos_score": round(average_score, 6),
            "positive_test_excess_ratio": round(stability_bonus, 6),
            "min_test_annualized_return": round(min_test_return or 0.0, 6),
            "full_sample_quality": round(quality_score(row), 6),
            "windows": window_rows,
        })

    ranked.sort(key=lambda row: row["walk_forward_score"], reverse=True)
    return {
        "candidate_pool": len(candidate_rows),
        "limit": limit,
        "excluded_factors": sorted(excluded),
        "included_fingerprints": included,
        "missing_included_fingerprints": missing_included,
        "score_normalization": score_normalization,
        "window_count": len(windows),
        "window_params": {
            "train_days": train_days,
            "validation_days": validation_days,
            "test_days": test_days,
            "step_days": step_days,
        },
        "windows": windows,
        "ranked": ranked[:limit],
    }


def _find_strategy(rows: List[dict], fingerprint: Optional[str]) -> dict:
    if fingerprint is None:
        return rows[0]
    for row in rows:
        if row.get("fingerprint") == fingerprint:
            return row
    raise ValueError(f"Fingerprint not found in results: {fingerprint}")


def _uses_excluded_factor(row: dict, excluded: set) -> bool:
    if not excluded:
        return False
    if row.get("kind") != "factor_combo":
        return False
    factors = row.get("params", {}).get("factors", [])
    return any(factor.get("name") in excluded for factor in factors)


def _oos_score(validation: dict, test: dict) -> float:
    validation_return = float(validation.get("annualized_return") or 0.0)
    test_return = float(test.get("annualized_return") or 0.0)
    validation_excess = float(validation.get("excess_annualized_return") or 0.0)
    test_excess = float(test.get("excess_annualized_return") or 0.0)
    validation_drawdown = abs(float(validation.get("max_drawdown") or 0.0))
    test_drawdown = abs(float(test.get("max_drawdown") or 0.0))
    validation_cash = float(validation.get("average_cash_ratio") or 0.0)
    test_cash = float(test.get("average_cash_ratio") or 0.0)
    validation_sharpe = float(validation.get("sharpe") or 0.0)
    test_sharpe = float(test.get("sharpe") or 0.0)
    consistency_penalty = abs(validation_return - test_return) * 0.2
    failed_test_excess_penalty = 0.0
    if test_excess <= 0.0:
        failed_test_excess_penalty = 1.0 + abs(test_excess) * 2.0
    return (
        0.45 * validation_return
        + 0.55 * test_return
        + 0.3 * validation_excess
        + 0.65 * test_excess
        + 0.05 * validation_sharpe
        + 0.08 * test_sharpe
        - 0.45 * validation_drawdown
        - 0.55 * test_drawdown
        - 0.15 * validation_cash
        - 0.2 * test_cash
        - consistency_penalty
        - max(-test_excess, 0.0) * 0.5
        - failed_test_excess_penalty
    )


def _stress_score(test: dict, stress: dict) -> float:
    test_return = float(test.get("annualized_return") or 0.0)
    test_excess = float(test.get("excess_annualized_return") or 0.0)
    stress_return = float(stress.get("annualized_return") or 0.0)
    stress_excess = float(stress.get("excess_annualized_return") or 0.0)
    stress_drawdown = abs(float(stress.get("max_drawdown") or 0.0))
    stress_sharpe = float(stress.get("sharpe") or 0.0)
    stress_trades = int(stress.get("trade_count") or 0)
    low_trade_penalty = 0.08 if stress_trades < 10 else 0.0
    return (
        0.35 * test_return
        + 0.35 * test_excess
        + 0.55 * stress_return
        + 0.35 * stress_excess
        + 0.05 * stress_sharpe
        - 0.25 * stress_drawdown
        - max(-stress_excess, 0.0) * 0.35
        - low_trade_penalty
    )


def _compact_split(split: dict) -> dict:
    return {
        "start_date": split["start_date"],
        "end_date": split["end_date"],
        "annualized_return": split["annualized_return"],
        "total_return": split["total_return"],
        "max_drawdown": split["max_drawdown"],
        "sharpe": split["sharpe"],
        "excess_annualized_return": split["excess_annualized_return"],
        "trade_count": split["trade_count"],
        "average_turnover": split["average_turnover"],
        "average_cash_ratio": split["average_cash_ratio"],
    }


def _date_splits(data) -> List[tuple]:
    dates = sorted({bar.date for bars in data.values() for bar in bars})
    if len(dates) < 120:
        raise ValueError("At least 120 trading dates are required for split evaluation")
    train_end_idx = max(int(len(dates) * 0.6) - 1, 0)
    validation_end_idx = max(int(len(dates) * 0.8) - 1, train_end_idx + 1)
    return [
        ("train", dates[0], dates[train_end_idx]),
        ("validation", dates[train_end_idx + 1], dates[validation_end_idx]),
        ("test", dates[validation_end_idx + 1], dates[-1]),
    ]


def _rolling_date_splits(
    data,
    train_days: int,
    validation_days: int,
    test_days: int,
    step_days: int,
) -> List[dict]:
    if min(train_days, validation_days, test_days, step_days) <= 0:
        raise ValueError("train_days, validation_days, test_days, and step_days must be positive")
    dates = sorted({bar.date for bars in data.values() for bar in bars})
    total = train_days + validation_days + test_days
    if len(dates) < total:
        raise ValueError(
            f"At least {total} trading dates are required for walk-forward evaluation; got {len(dates)}"
        )
    windows = []
    start = 0
    while start + total <= len(dates):
        train_start = start
        train_end = start + train_days - 1
        validation_start = train_end + 1
        validation_end = validation_start + validation_days - 1
        test_start = validation_end + 1
        test_end = test_start + test_days - 1
        windows.append({
            "name": f"wf_{len(windows) + 1}",
            "train_start": dates[train_start],
            "train_end": dates[train_end],
            "validation_start": dates[validation_start],
            "validation_end": dates[validation_end],
            "test_start": dates[test_start],
            "test_end": dates[test_end],
        })
        start += step_days
    return windows


def _evaluation_cache_dir(store: ExperimentStore) -> Path:
    return store.root / "evaluations" / "split_cache"


def _summarize_strategy_splits(
    spec,
    data,
    splits: List[Tuple[str, str, str]],
    portfolio_size,
    min_holdings,
    max_turnover_rate,
    min_trade_volume,
    rebalance_frequency,
    commission_rate,
    stamp_tax_rate,
    slippage_rate,
    volume_participation,
    impact_rate,
    limit_up_threshold,
    limit_down_threshold,
    benchmark,
    benchmarks,
    score_normalization,
    cache_dir: Optional[Path] = None,
) -> List[dict]:
    cache_key = _split_cache_key(
        spec,
        data,
        splits,
        portfolio_size,
        min_holdings,
        max_turnover_rate,
        min_trade_volume,
        rebalance_frequency,
        commission_rate,
        stamp_tax_rate,
        slippage_rate,
        volume_participation,
        impact_rate,
        limit_up_threshold,
        limit_down_threshold,
        benchmark,
        benchmarks,
        score_normalization,
    )
    cached = _read_split_cache(cache_dir, spec.fingerprint, cache_key) if cache_dir else None
    if cached is not None:
        return cached

    split_summaries = [
        _summarize_split(
            name,
            start,
            end,
            spec,
            data,
            portfolio_size,
            min_holdings,
            max_turnover_rate,
            min_trade_volume,
            rebalance_frequency,
            commission_rate,
            stamp_tax_rate,
            slippage_rate,
            volume_participation,
            impact_rate,
            limit_up_threshold,
            limit_down_threshold,
            benchmark,
            benchmarks,
            score_normalization,
        )
        for name, start, end in splits
    ]
    if cache_dir:
        _write_split_cache(cache_dir, spec.fingerprint, cache_key, split_summaries)
    return split_summaries


def _split_cache_key(
    spec,
    data,
    splits,
    portfolio_size,
    min_holdings,
    max_turnover_rate,
    min_trade_volume,
    rebalance_frequency,
    commission_rate,
    stamp_tax_rate,
    slippage_rate,
    volume_participation,
    impact_rate,
    limit_up_threshold,
    limit_down_threshold,
    benchmark,
    benchmarks,
    score_normalization,
) -> str:
    payload = {
        "fingerprint": spec.fingerprint,
        "kind": spec.kind,
        "params": spec.params,
        "splits": splits,
        "data": _data_signature(data),
        "benchmark": _series_signature(benchmark) if benchmark else None,
        "benchmarks": {name: _series_signature(bars) for name, bars in sorted(benchmarks.items())},
        "portfolio_size": portfolio_size,
        "min_holdings": min_holdings,
        "max_turnover_rate": max_turnover_rate,
        "min_trade_volume": min_trade_volume,
        "rebalance_frequency": rebalance_frequency,
        "commission_rate": commission_rate,
        "stamp_tax_rate": stamp_tax_rate,
        "slippage_rate": slippage_rate,
        "volume_participation": volume_participation,
        "impact_rate": impact_rate,
        "limit_up_threshold": limit_up_threshold,
        "limit_down_threshold": limit_down_threshold,
        "score_normalization": score_normalization,
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _evaluation_config(
    data,
    benchmark,
    benchmarks,
    splits,
    portfolio_size,
    min_holdings,
    max_turnover_rate,
    min_trade_volume,
    rebalance_frequency,
    commission_rate,
    stamp_tax_rate,
    slippage_rate,
    volume_participation,
    impact_rate,
    limit_up_threshold,
    limit_down_threshold,
    score_normalization,
) -> dict:
    return {
        "splits": [list(split) for split in splits],
        "data": _data_signature(data),
        "benchmark": _series_signature(benchmark) if benchmark else None,
        "benchmarks": {name: _series_signature(bars) for name, bars in sorted(benchmarks.items())},
        "portfolio_size": portfolio_size,
        "min_holdings": min_holdings,
        "max_turnover_rate": max_turnover_rate,
        "min_trade_volume": min_trade_volume,
        "rebalance_frequency": rebalance_frequency,
        "commission_rate": commission_rate,
        "stamp_tax_rate": stamp_tax_rate,
        "slippage_rate": slippage_rate,
        "volume_participation": volume_participation,
        "impact_rate": impact_rate,
        "limit_up_threshold": limit_up_threshold,
        "limit_down_threshold": limit_down_threshold,
        "score_normalization": score_normalization,
    }


def _data_signature(data) -> dict:
    if not data:
        return {"symbols": 0, "rows": 0, "start_date": None, "end_date": None}
    cache_key = id(data)
    cached = _DATA_SIGNATURE_CACHE.get(cache_key)
    if cached is not None:
        return cached
    starts = [bars[0].date for bars in data.values() if bars]
    ends = [bars[-1].date for bars in data.values() if bars]
    digest = hashlib.sha256()
    for symbol, bars in sorted(data.items()):
        digest.update(symbol.encode("utf-8"))
        for bar in bars:
            digest.update(_bar_digest_payload(bar))
    signature = {
        "symbols": len(data),
        "rows": sum(len(bars) for bars in data.values()),
        "start_date": min(starts) if starts else None,
        "end_date": max(ends) if ends else None,
        "content_hash": digest.hexdigest(),
    }
    _DATA_SIGNATURE_CACHE[cache_key] = signature
    return signature


def _series_signature(bars) -> dict:
    if not bars:
        return {"rows": 0, "start_date": None, "end_date": None}
    cache_key = id(bars)
    cached = _SERIES_SIGNATURE_CACHE.get(cache_key)
    if cached is not None:
        return cached
    digest = hashlib.sha256()
    for bar in bars:
        digest.update(_bar_digest_payload(bar))
    signature = {
        "rows": len(bars),
        "start_date": bars[0].date,
        "end_date": bars[-1].date,
        "content_hash": digest.hexdigest(),
    }
    _SERIES_SIGNATURE_CACHE[cache_key] = signature
    return signature


def _bar_digest_payload(bar) -> bytes:
    values = getattr(bar, "__dict__", {})
    payload = json.dumps(values, sort_keys=True, default=str, ensure_ascii=True, separators=(",", ":"))
    return payload.encode("utf-8")


def _read_split_cache(cache_dir: Optional[Path], fingerprint: str, cache_key: str) -> Optional[List[dict]]:
    if not cache_dir:
        return None
    path = cache_dir / f"{fingerprint}.json"
    if not path.exists():
        return None
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if cached.get("cache_key") != cache_key:
        return None
    splits = cached.get("splits")
    return splits if isinstance(splits, list) else None


def _write_split_cache(cache_dir: Path, fingerprint: str, cache_key: str, splits: List[dict]) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"{fingerprint}.json"
    path.write_text(
        json.dumps({"cache_key": cache_key, "fingerprint": fingerprint, "splits": splits}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _summarize_split(
    name,
    start,
    end,
    spec,
    data,
    portfolio_size,
    min_holdings,
    max_turnover_rate,
    min_trade_volume,
    rebalance_frequency,
    commission_rate,
    stamp_tax_rate,
    slippage_rate,
    volume_participation,
    impact_rate,
    limit_up_threshold,
    limit_down_threshold,
    benchmark,
    benchmarks,
    score_normalization="none",
):
    result = run_backtest(
        spec,
        data,
        portfolio_size=portfolio_size,
        min_holdings=min_holdings,
        max_turnover_rate=max_turnover_rate,
        min_trade_volume=min_trade_volume,
        start_date=start,
        end_date=end,
        rebalance_frequency=rebalance_frequency,
        commission_rate=commission_rate,
        stamp_tax_rate=stamp_tax_rate,
        slippage_rate=slippage_rate,
        volume_participation=volume_participation,
        impact_rate=impact_rate,
        limit_up_threshold=limit_up_threshold,
        limit_down_threshold=limit_down_threshold,
        benchmark=benchmark,
        benchmarks=benchmarks,
        score_normalization=score_normalization,
    )
    return {
        "name": name,
        "start_date": start,
        "end_date": end,
        "annualized_return": round(result.annualized_return, 6),
        "total_return": round(result.total_return, 6),
        "max_drawdown": round(result.max_drawdown, 6),
        "sharpe": round(result.sharpe, 6),
        "win_rate": round(result.win_rate, 6),
        "trade_count": result.trade_count,
        "average_turnover": round(result.average_turnover, 6),
        "average_cash_ratio": round(result.average_cash_ratio, 6),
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
        "example_trades": [trade.__dict__ for trade in result.examples[:5]],
    }


def _round_optional(value: Optional[float]) -> Optional[float]:
    return round(value, 6) if value is not None else None


def _round_benchmarks(benchmarks: Dict[str, Dict[str, Optional[float]]]) -> Dict[str, Dict[str, Optional[float]]]:
    return {
        name: {key: _round_optional(value) for key, value in metrics.items()}
        for name, metrics in benchmarks.items()
    }
