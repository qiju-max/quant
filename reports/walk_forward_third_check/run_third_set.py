"""Third independent evaluation for 7 rsi_reversion strategies.

Runs each fingerprint as a full-sample backtest on the with-delisted universe
(``data/universe_with_delisted.csv`` + ``data/enriched/daily_qfq_ext_with_delisted``)
to test whether the strategies survive survivor-bias correction. Results are
written to ``reports/walk_forward_third_check/``.
"""

from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path
from typing import Dict, List

ROOT = Path("/Users/jorben/Documents/Quant")
sys.path.insert(0, str(ROOT))

from quant_agent.backtest import run_backtest
from quant_agent.data import load_daily_data
from quant_agent.models import StrategySpec
from quant_agent.universe import load_universe_symbols

REPORT_DIR = ROOT / "reports" / "walk_forward_third_check"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

DATA_DIR = ROOT / "data" / "enriched" / "daily_qfq_ext_with_delisted"
UNIVERSE = ROOT / "data" / "universe_with_delisted.csv"

V2_JSONL = ROOT / "experiments" / "enriched_factor_v2" / "best_strategies.jsonl"
TRAINVAL_JSONL = ROOT / "experiments" / "enriched_factor_rebuild_trainval_v1" / "best_strategies.jsonl"

PREFIXES = [
    "4bf3a4c6e4",
    "f3201b92b7",
    "56aa7b33bc",
    "569b42098b",
    "20f161c352",
    "98aff76f42",
    "f8c98eaffe",
]

# Same v2 backtest cost/market-impact settings
COMMON_KWARGS = dict(
    portfolio_size=10,
    min_holdings=5,
    max_turnover_rate=0.5,
    min_trade_volume=100_000.0,
    rebalance_frequency="weekly",
    commission_rate=0.0003,
    stamp_tax_rate=0.0005,
    slippage_rate=0.0005,
    volume_participation=0.1,
    impact_rate=0.03,
)


def _load_indexed(path: Path) -> Dict[str, dict]:
    out: Dict[str, dict] = {}
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            fp = row.get("fingerprint")
            if fp:
                out[fp] = row
    return out


def _resolve(prefix: str, v2: Dict[str, dict], trainval: Dict[str, dict]) -> str:
    for fp, row in {**v2, **trainval}.items():
        if fp.startswith(prefix):
            return fp
    raise KeyError(f"no fingerprint starts with {prefix}")


def main() -> None:
    v2_idx = _load_indexed(V2_JSONL)
    tv_idx = _load_indexed(TRAINVAL_JSONL)

    print(f"loading universe from {UNIVERSE.name}")
    allowed = set(load_universe_symbols(UNIVERSE))
    print(f"  universe size = {len(allowed)}")

    print(f"loading daily bars from {DATA_DIR.name}")
    t0 = time.time()
    data = load_daily_data(DATA_DIR)
    print(f"  raw symbols = {len(data)}  ({time.time() - t0:.1f}s)")

    # Apply universe filter
    data = {sym: bars for sym, bars in data.items() if sym in allowed}
    print(f"  symbols after universe filter = {len(data)}")

    # Diagnostics
    delisted_path = UNIVERSE
    delisted_syms: List[str] = []
    with delisted_path.open("r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            if row.get("is_delisted") == "1":
                delisted_syms.append(row["symbol"])
    print(f"  delisted symbols in universe = {len(delisted_syms)}")
    delisted_present = [s for s in delisted_syms if s in data]
    print(f"    with daily bars available    = {len(delisted_present)}")

    benchmark_path = ROOT / "data" / "benchmarks" / "000300.SH.csv"
    if not benchmark_path.exists():
        # Try common variants
        candidates = sorted((ROOT / "data" / "benchmarks").glob("*.csv"))
        print(f"  benchmark 000300.SH not found; available: {[c.name for c in candidates]}")
        benchmark_path = None
    print(f"  benchmark = {benchmark_path}")

    rows = []
    per_fp_results = {}
    for prefix in PREFIXES:
        fp = _resolve(prefix, v2_idx, tv_idx)
        spec_row = v2_idx.get(fp) or tv_idx.get(fp)
        spec = StrategySpec(
            kind=spec_row["kind"],
            params=spec_row["params"],
            thesis=spec_row["thesis"],
            fingerprint=fp,
        )
        print(f"\n>>> {fp[:8]}  kind={spec.kind}  params={spec.params}")
        t0 = time.time()
        try:
            result = run_backtest(
                spec,
                data,
                **COMMON_KWARGS,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"  FAILED: {exc}")
            per_fp_results[fp] = {"error": str(exc)}
            continue
        print(
            f"  ann={result.annualized_return:.4f}  sharpe={result.sharpe:.3f}  "
            f"mdd={result.max_drawdown:.4f}  trades={result.trade_count}  "
            f"({time.time() - t0:.1f}s)"
        )
        per_fp_results[fp] = {
            "annualized_return": result.annualized_return,
            "total_return": result.total_return,
            "sharpe": result.sharpe,
            "max_drawdown": result.max_drawdown,
            "win_rate": result.win_rate,
            "trade_count": result.trade_count,
            "average_turnover": result.average_turnover,
            "average_cash_ratio": result.average_cash_ratio,
            "blocked_buys": result.blocked_buys,
            "blocked_sells": result.blocked_sells,
            "blocked_liquidity": result.blocked_liquidity,
            "suspended_days": result.suspended_days,
            "cash_days": result.cash_days,
            "start_date": result.start_date,
            "end_date": result.end_date,
            "symbols_count": len(result.symbols),
            "excess_annualized_return": result.excess_annualized_return,
        }
        rows.append((prefix, fp, spec.kind, spec.params))

    # Persist raw results
    raw_path = REPORT_DIR / "raw_results.json"
    raw_path.write_text(json.dumps(per_fp_results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nraw results -> {raw_path}")

    # Build summary.csv comparing v2 / trainval / third_set
    csv_path = REPORT_DIR / "summary.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow([
            "fingerprint_prefix",
            "fingerprint",
            "kind",
            "params",
            "v2_annualized_return",
            "v2_sharpe",
            "v2_max_drawdown",
            "v2_trade_count",
            "trainval_annualized_return",
            "trainval_sharpe",
            "trainval_max_drawdown",
            "trainval_trade_count",
            "third_annualized_return",
            "third_sharpe",
            "third_max_drawdown",
            "third_trade_count",
            "third_excess_vs_csi300",
            "verdict",
        ])
        for prefix in PREFIXES:
            fp = _resolve(prefix, v2_idx, tv_idx)
            v2 = v2_idx.get(fp)
            tv = tv_idx.get(fp)
            tr = per_fp_results.get(fp, {})

            def g(d, k):
                if not d or k not in d or d[k] is None:
                    return ""
                return d[k]

            ann = tr.get("annualized_return")
            verdict = ""
            if ann is not None and v2 and tv:
                if ann >= 0.10 and tr["sharpe"] >= 0.6:
                    verdict = "robust"
                elif ann >= 0.05:
                    verdict = "weaker"
                else:
                    verdict = "fails"
            writer.writerow([
                prefix,
                fp,
                v2["kind"] if v2 else "?",
                json.dumps(v2["params"], ensure_ascii=False) if v2 else "",
                g(v2, "annualized_return"),
                g(v2, "sharpe"),
                g(v2, "max_drawdown"),
                g(v2, "trade_count"),
                g(tv, "annualized_return"),
                g(tv, "sharpe"),
                g(tv, "max_drawdown"),
                g(tv, "trade_count"),
                g(tr, "annualized_return"),
                g(tr, "sharpe"),
                g(tr, "max_drawdown"),
                g(tr, "trade_count"),
                g(tr, "excess_annualized_return"),
                verdict,
            ])
    print(f"summary csv -> {csv_path}")


if __name__ == "__main__":
    main()