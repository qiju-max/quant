#!/usr/bin/env python3
"""Industry + market-cap neutralization analysis for two candidate strategies.

Strategy A (8c248b7a8a6a527e):
    score = 1.46 * asset_turnover_norm(1) + 0.55 * turnover_low_norm(1) - 0.213

Strategy B (cba7b0470d7dbcf9):
    score = 1.39 * asset_turnover_norm(1) + 1.66 * cashflow_value_norm(1)
            + 1.66 * value_pe_norm(1) - 0.441

Re-balance weekly (every Monday) over the out-of-sample period 2025-06-19 -> 2026-06-18.
Holdings are aggregated and analyzed for industry exposure (Shenwan L1) and
market-cap (5-bucket quintile of total_mv) exposure.
"""

from __future__ import annotations

import csv
import math
import os
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path("/Users/jorben/Documents/Quant")
DATA = ROOT / "data"
ENRICHED = DATA / "enriched" / "daily_qfq_ext"
DAILY_BASIC = DATA / "features" / "daily_basic"
REPORTS = ROOT / "reports" / "neutralization"
REPORTS.mkdir(parents=True, exist_ok=True)

# --- strategies -------------------------------------------------------------

STRATEGIES = {
    "8c248b7a8a6a527e": {
        "label": "Strategy A: asset_turnover + turnover_low",
        "factors": [
            ("asset_turnover", 1.46, 1),
            ("turnover_low", 0.55, 1),
        ],
        "min_score": 0.213,
    },
    "cba7b0470d7dbcf9": {
        "label": "Strategy B: asset_turnover + cashflow_value + value_pe",
        "factors": [
            ("asset_turnover", 1.39, 1),
            ("cashflow_value", 1.66, 1),
            ("value_pe", 1.66, 1),
        ],
        "min_score": 0.441,
    },
}

# --- factor formulas (window=1 -> no rolling) --------------------------------

def higher_is_good(value, neutral):
    if value is None or neutral <= 0:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(v):
        return None
    return max(min(v / neutral, 5.0), -5.0)


def low_is_good(value, neutral):
    if value is None or value < 0 or neutral <= 0:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(v):
        return None
    return 1.0 - min(v / neutral, 5.0)


def positive_value(value, neutral):
    if value is None or value <= 0:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(v):
        return None
    return low_is_good(v, neutral)


def factor_score(name: str, row: dict) -> float | None:
    if name == "asset_turnover":
        return higher_is_good(row.get("AssetTurnRatio"), 1.0)
    if name == "cashflow_value":
        return positive_value(row.get("pcfNcfTTM"), 50.0)
    if name == "value_pe":
        return positive_value(row.get("peTTM"), 50.0)
    if name == "turnover_low":
        return low_is_good(row.get("turn"), 5.0)
    raise ValueError(f"unknown factor {name}")


# --- data loading -----------------------------------------------------------

def load_universe() -> list[str]:
    df = pd.read_csv(DATA / "universe.csv")
    return df["symbol"].astype(str).str.zfill(6).tolist()


def load_industry() -> dict[str, str]:
    df = pd.read_csv(DATA / "features" / "industry" / "industry_map_sw.csv")
    out = {}
    for _, row in df.iterrows():
        sym = str(row["symbol"]).zfill(6)
        out[sym] = str(row["industry_l1_sw"])
    return out


# --- score ------------------------------------------------------------------

def strategy_score(spec: dict, row: dict) -> float | None:
    parts = []
    for name, weight, _window in spec["factors"]:
        sub = factor_score(name, row)
        if sub is None:
            return None
        parts.append(weight * sub)
    return sum(parts) - spec["min_score"]


# --- rebalance dates --------------------------------------------------------

START = date(2025, 6, 19)
END = date(2026, 6, 18)


def rebalance_dates() -> list[date]:
    # walk forward from START to END, every Monday
    out = []
    cur = START
    # shift to next Monday at-or-after START
    while cur.weekday() != 0:
        cur += timedelta(days=1)
    while cur <= END:
        out.append(cur)
        cur += timedelta(days=7)
    return out


def latest_row_on_or_before(symbol: str, target: date) -> dict | None:
    """Return the latest enriched row with date <= target for the symbol."""
    path = ENRICHED / f"{symbol}.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path, usecols=[
        "date", "turn", "peTTM", "pbMRQ", "psTTM", "pcfNcfTTM",
        "AssetTurnRatio", "tradestatus"
    ])
    df["date"] = pd.to_datetime(df["date"]).dt.date
    df = df[df["date"] <= target]
    if df.empty:
        return None
    df = df.sort_values("date")
    last = df.iloc[-1]
    if int(last.get("tradestatus", 1)) != 1:
        # fall back: look for most recent tradestatus==1 within 30 days
        recent = df[df["tradestatus"] == 1].tail(1)
        if recent.empty:
            return None
        last = recent.iloc[-1]
    return last.to_dict()


def market_cap_on(symbol: str, target: date) -> float | None:
    path = DAILY_BASIC / f"{symbol}.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path, usecols=["trade_date", "total_mv"])
    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
    df = df[df["trade_date"] <= target].sort_values("trade_date")
    if df.empty:
        return None
    v = df.iloc[-1]["total_mv"]
    try:
        v = float(v)
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        return None
    return v


# --- main analysis ----------------------------------------------------------

def run():
    universe = set(load_universe())
    industry = load_industry()
    dates = rebalance_dates()
    print(f"Universe size: {len(universe)}")
    print(f"Rebalance dates: {len(dates)} ({dates[0]} -> {dates[-1]})")

    # gather universe market caps at a representative date to build quintile bins
    ref_date = dates[-1]
    ref_caps = []
    for sym in universe:
        mv = market_cap_on(sym, ref_date)
        if mv is not None and mv > 0:
            ref_caps.append((sym, mv))
    ref_caps.sort(key=lambda x: x[1])
    n = len(ref_caps)
    # quintile cut points based on universal distribution on ref_date
    quintile_cuts = []
    for q in (0.2, 0.4, 0.6, 0.8):
        idx = min(n - 1, int(q * n))
        quintile_cuts.append(ref_caps[idx][1])
    print("Quintile cuts (mini/small/mid/large/mega):", [f"{c/1e8:.0f}亿" for c in quintile_cuts])


    def bucket(mv: float | None) -> str:
        if mv is None:
            return "unknown"
        if mv < quintile_cuts[0]:
            return "mini"
        if mv < quintile_cuts[1]:
            return "small"
        if mv < quintile_cuts[2]:
            return "mid"
        if mv < quintile_cuts[3]:
            return "large"
        return "mega"

    results = {}
    for sid, spec in STRATEGIES.items():
        all_holdings = []  # list of (date, symbol, industry, bucket)
        for d in dates:
            scored = []
            for sym in universe:
                row = latest_row_on_or_before(sym, d)
                if row is None:
                    continue
                s = strategy_score(spec, row)
                if s is None:
                    continue
                scored.append((sym, s))
            scored.sort(key=lambda x: x[1], reverse=True)
            top10 = scored[:10]
            for sym, _s in top10:
                ind = industry.get(sym, "Unknown")
                mv = market_cap_on(sym, d)
                all_holdings.append((d.isoformat(), sym, ind, bucket(mv)))
        results[sid] = all_holdings
        print(f"{sid}: total slot fills = {len(all_holdings)} across {len(dates)} weeks")

    # ---- industry breakdown ------------------------------------------------
    industry_rows = []
    for sid, holdings in results.items():
        counter = Counter(h[2] for h in holdings)
        total = sum(counter.values())
        # entropy / HHI
        props = [c / total for c in counter.values()]
        hhi = sum(p * p for p in props)
        entropy = -sum(p * math.log(p) for p in props if p > 0)
        sorted_industries = counter.most_common()
        top_industry, top_count = sorted_industries[0]
        concentration_flag = "RED" if (top_count / total) > 0.30 else "OK"
        industry_rows.append({
            "strategy": sid,
            "label": STRATEGIES[sid]["label"],
            "total_slots": total,
            "industry_count": len(counter),
            "top_industry": top_industry,
            "top_industry_share": round(top_count / total, 4),
            "hhi": round(hhi, 4),
            "entropy": round(entropy, 4),
            "industry_concentration_flag": concentration_flag,
            "industry_breakdown": "; ".join(f"{k}:{v}" for k, v in sorted_industries),
        })

    # ---- market cap breakdown ---------------------------------------------
    mc_rows = []
    for sid, holdings in results.items():
        counter = Counter(h[3] for h in holdings)
        total = sum(counter.values())
        share = {b: counter.get(b, 0) / total for b in
                 ["mini", "small", "mid", "large", "mega"]}
        mini_share = share["mini"]
        mc_flag = "RED" if mini_share > 0.40 else "OK"
        mc_rows.append({
            "strategy": sid,
            "label": STRATEGIES[sid]["label"],
            "total_slots": total,
            **{b: counter.get(b, 0) for b in ["mini", "small", "mid", "large", "mega"]},
            **{f"{b}_share": round(share[b], 4) for b in ["mini", "small", "mid", "large", "mega"]},
            "mini_share": round(mini_share, 4),
            "small_caps_share": round(share["mini"] + share["small"], 4),
            "market_cap_concentration_flag": mc_flag,
        })

    # ---- write CSVs --------------------------------------------------------
    pd.DataFrame(industry_rows).to_csv(REPORTS / "industry_breakdown.csv", index=False)
    pd.DataFrame(mc_rows).to_csv(REPORTS / "market_cap_breakdown.csv", index=False)

    # ---- per-strategy detailed CSVs (date, symbol, industry, bucket) -------
    for sid, holdings in results.items():
        pd.DataFrame(holdings, columns=["rebalance_date", "symbol", "industry", "mc_bucket"]).to_csv(
            REPORTS / f"holdings_{sid}.csv", index=False
        )

    # ---- print summary -----------------------------------------------------
    print("\n=== Industry breakdown ===")
    for r in industry_rows:
        print(r)
    print("\n=== Market cap breakdown ===")
    for r in mc_rows:
        print(r)


if __name__ == "__main__":
    run()