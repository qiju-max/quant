import hashlib
import json
import math
import random
from typing import Dict, List, Optional

from .indicators import rate_of_change, rolling_high, rolling_low, rolling_std, rsi, sma
from .models import DailyBar, StrategySpec
from .scoring import quality_score


CORE_FACTORS = [
    "momentum", "reversal", "low_volatility", "volume_ratio", "ma_gap", "rsi_low",
    "breakout_strength", "range_contraction", "turnover_low", "value_pe", "value_pb", "value_ps",
    "cashflow_value", "quality_roe", "profit_margin", "gross_margin", "growth_yoy_ni",
    "low_leverage", "cashflow_quality", "asset_turnover",
]

EXTENDED_FACTORS = [
    "amount_liquidity", "illiquidity_low", "turnover_stability", "turnover_cooling",
    "near_high", "drawdown_low", "downside_volatility_low", "positive_skew",
    "roe_stability", "margin_stability", "profitability_composite", "quality_growth_combo",
]

INDEX_FACTORS = ["index_hs300", "index_zz500", "index_zz1000"]

FACTOR_UNIVERSE = CORE_FACTORS + EXTENDED_FACTORS
ENRICHED_FACTORS = [
    "turnover_low", "value_pe", "value_pb", "value_ps", "cashflow_value",
    "amount_liquidity", "illiquidity_low", "profitability_composite",
]


def fingerprint(kind: str, params: Dict[str, object]) -> str:
    raw = json.dumps({"kind": kind, "params": params}, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def make_strategy(kind: str, params: Dict[str, object]) -> StrategySpec:
    fp = fingerprint(kind, params)
    thesis = _describe(kind, params)
    return StrategySpec(kind=kind, params=params, thesis=thesis, fingerprint=fp)


def propose_strategy(rng: random.Random, tried: set, history: Optional[List[dict]] = None) -> StrategySpec:
    history = history or []
    for _ in range(1000):
        if history and rng.random() < 0.35:
            spec = _mutate_from_history(rng, history)
        else:
            spec = _weighted_random_strategy(rng, history)
        if spec.fingerprint not in tried:
            return spec
    raise RuntimeError("Unable to find an untried strategy after 1000 proposals")


def generate_signals(spec: StrategySpec, bars: List[DailyBar]) -> List[int]:
    return [1 if score is not None and score > 0 else 0 for score in generate_scores(spec, bars)]


def generate_scores(spec: StrategySpec, bars: List[DailyBar]) -> List[Optional[float]]:
    closes = [bar.close for bar in bars]
    highs = [bar.high for bar in bars]
    lows = [bar.low for bar in bars]
    volumes = [bar.volume for bar in bars]

    if spec.kind == "ma_cross":
        fast = sma(closes, int(spec.params["fast"]))
        slow = sma(closes, int(spec.params["slow"]))
        return [f / s - 1.0 if f is not None and s is not None and s > 0 else None for f, s in zip(fast, slow)]

    if spec.kind == "rsi_reversion":
        values = rsi(closes, int(spec.params["window"]))
        buy_below = float(spec.params["buy_below"])
        return [buy_below - value if value is not None else None for value in values]

    if spec.kind == "breakout":
        window = int(spec.params["window"])
        highs_roll = rolling_high(highs, window)
        scores: List[Optional[float]] = []
        for i, close in enumerate(closes):
            prev_high = highs_roll[i - 1] if i > 0 else None
            scores.append(close / prev_high - 1.0 if prev_high is not None and prev_high > 0 else None)
        return scores

    if spec.kind == "volume_momentum":
        price_roc = rate_of_change(closes, int(spec.params["price_window"]))
        vol_ma = sma(volumes, int(spec.params["volume_window"]))
        threshold = float(spec.params["min_price_roc"])
        scores = []
        for roc, avg_vol, bar in zip(price_roc, vol_ma, bars):
            if roc is None or avg_vol is None or avg_vol <= 0:
                scores.append(None)
            else:
                volume_ratio = bar.volume / avg_vol
                scores.append((roc - threshold) * volume_ratio)
        return scores

    if spec.kind == "factor_combo":
        factor_scores = [_compute_factor_score(factor, bars) for factor in spec.params["factors"]]
        scores = []
        min_score = float(spec.params.get("min_score", 0.0))
        for values in zip(*factor_scores):
            if any(value is None for value in values):
                scores.append(None)
            else:
                total = sum(float(factor["weight"]) * float(value) for factor, value in zip(spec.params["factors"], values))
                scores.append(total - min_score)
        return scores

    raise ValueError(f"Unknown strategy kind: {spec.kind}")


def _ma_cross(rng: random.Random) -> StrategySpec:
    fast = rng.randint(3, 30)
    slow = rng.randint(fast + 10, 180)
    return make_strategy("ma_cross", {"fast": fast, "slow": slow})


def _rsi_reversion(rng: random.Random) -> StrategySpec:
    buy = rng.randint(15, 40)
    sell = rng.randint(max(50, buy + 15), 85)
    return make_strategy("rsi_reversion", {"window": rng.randint(4, 30), "buy_below": buy, "sell_above": sell})


def _breakout(rng: random.Random) -> StrategySpec:
    return make_strategy("breakout", {"window": rng.randint(10, 240)})


def _volume_momentum(rng: random.Random) -> StrategySpec:
    return make_strategy(
        "volume_momentum",
        {
            "price_window": rng.randint(3, 80),
            "volume_window": rng.randint(5, 120),
            "min_price_roc": round(rng.uniform(0.01, 0.20), 3),
        },
    )


def _factor_combo(rng: random.Random) -> StrategySpec:
    factor_count = rng.randint(2, 4)
    if rng.random() < 0.7:
        factor_names = [rng.choice(ENRICHED_FACTORS)]
        candidates = [name for name in FACTOR_UNIVERSE if name not in factor_names]
        factor_names.extend(rng.sample(candidates, factor_count - 1))
    else:
        factor_names = rng.sample(FACTOR_UNIVERSE, factor_count)
    factors = []
    for name in factor_names:
        factors.append(
            {
                "name": name,
                "window": _factor_window(name, rng),
                "weight": round(rng.uniform(0.4, 2.0), 2),
            }
        )
    factors.sort(key=lambda item: (item["name"], item["window"], item["weight"]))
    return make_strategy("factor_combo", {"factors": factors, "min_score": round(rng.uniform(-0.1, 0.5), 3)})


def _weighted_random_strategy(rng: random.Random, history: List[dict]) -> StrategySpec:
    factories = {
        "ma_cross": _ma_cross,
        "rsi_reversion": _rsi_reversion,
        "breakout": _breakout,
        "volume_momentum": _volume_momentum,
        "factor_combo": _factor_combo,
    }
    weights = {
        "ma_cross": 0.2,
        "rsi_reversion": 1.2,
        "breakout": 0.2,
        "volume_momentum": 0.1,
        "factor_combo": 5.0,
    }
    by_kind: Dict[str, List[float]] = {}
    for row in history[-200:]:
        by_kind.setdefault(row.get("kind", ""), []).append(quality_score(row))
    for kind, scores in by_kind.items():
        if kind in weights and scores:
            avg = sum(scores) / len(scores)
            weights[kind] += max(avg, 0.0) * 3.0
    total = sum(weights.values())
    pick = rng.random() * total
    running = 0.0
    for kind, weight in weights.items():
        running += weight
        if pick <= running:
            return factories[kind](rng)
    return _factor_combo(rng)


def _mutate_from_history(rng: random.Random, history: List[dict]) -> StrategySpec:
    ranked = sorted(history, key=quality_score, reverse=True)
    parent = rng.choice(ranked[: min(len(ranked), 10)])
    kind = parent["kind"]
    params = json.loads(json.dumps(parent["params"], ensure_ascii=True))
    if kind == "ma_cross":
        params["fast"] = _bounded_int(int(params["fast"]) + rng.randint(-3, 3), 3, 60)
        params["slow"] = _bounded_int(int(params["slow"]) + rng.randint(-15, 15), params["fast"] + 5, 240)
    elif kind == "rsi_reversion":
        params["window"] = _bounded_int(int(params["window"]) + rng.randint(-3, 3), 4, 40)
        params["buy_below"] = _bounded_int(int(params["buy_below"]) + rng.randint(-5, 5), 10, 45)
        params["sell_above"] = _bounded_int(int(params["sell_above"]) + rng.randint(-5, 5), params["buy_below"] + 10, 90)
    elif kind == "breakout":
        params["window"] = _bounded_int(int(params["window"]) + rng.randint(-20, 20), 5, 260)
    elif kind == "volume_momentum":
        params["price_window"] = _bounded_int(int(params["price_window"]) + rng.randint(-8, 8), 3, 120)
        params["volume_window"] = _bounded_int(int(params["volume_window"]) + rng.randint(-12, 12), 5, 160)
        params["min_price_roc"] = round(max(0.0, float(params["min_price_roc"]) + rng.uniform(-0.02, 0.02)), 3)
    elif kind == "factor_combo":
        params = _mutate_factor_combo(rng, params)
    else:
        return _weighted_random_strategy(rng, history)
    return make_strategy(kind, params)


def _mutate_factor_combo(rng: random.Random, params: Dict[str, object]) -> Dict[str, object]:
    factors = list(params.get("factors", []))
    if factors:
        factor = rng.choice(factors)
        factor["window"] = _bounded_int(int(factor["window"]) + rng.randint(-10, 10), 3, 260)
        factor["weight"] = round(max(0.1, float(factor["weight"]) + rng.uniform(-0.3, 0.3)), 2)
    if len(factors) < 4 and rng.random() < 0.4:
        existing = {factor["name"] for factor in factors}
        candidates = [name for name in FACTOR_UNIVERSE if name not in existing]
        if candidates:
            enriched_candidates = [name for name in candidates if name in set(ENRICHED_FACTORS)]
            name = rng.choice(enriched_candidates if enriched_candidates and rng.random() < 0.7 else candidates)
            factors.append({"name": name, "window": _factor_window(name, rng), "weight": round(rng.uniform(0.4, 2.0), 2)})
    if len(factors) > 2 and rng.random() < 0.15:
        factors.pop(rng.randrange(len(factors)))
    factors.sort(key=lambda item: (item["name"], item["window"], item["weight"]))
    return {"factors": factors, "min_score": round(float(params.get("min_score", 0.0)) + rng.uniform(-0.05, 0.05), 3)}


def _bounded_int(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _factor_window(name: str, rng: random.Random) -> int:
    if name in {"momentum", "reversal", "volume_ratio", "ma_gap", "low_volatility"}:
        return rng.randint(5, 120)
    if name in {
        "amount_liquidity", "illiquidity_low", "turnover_stability", "turnover_cooling",
        "near_high", "drawdown_low", "downside_volatility_low", "positive_skew",
    }:
        return rng.randint(10, 120)
    if name in {"roe_stability", "margin_stability"}:
        return rng.randint(60, 260)
    if name in {
        "turnover_low", "value_pe", "value_pb", "value_ps", "cashflow_value",
        "index_hs300", "index_zz500", "index_zz1000",
        "quality_roe", "profit_margin", "gross_margin", "growth_yoy_ni",
        "low_leverage", "cashflow_quality", "asset_turnover",
        "profitability_composite", "quality_growth_combo",
    }:
        return 1
    if name == "rsi_low":
        return rng.randint(4, 30)
    if name == "breakout_strength":
        return rng.randint(10, 240)
    if name == "range_contraction":
        return rng.randint(10, 160)
    return rng.randint(5, 60)


def _compute_factor_score(factor: Dict[str, object], bars: List[DailyBar]) -> List[Optional[float]]:
    name = str(factor["name"])
    window = int(factor["window"])
    closes = [bar.close for bar in bars]
    highs = [bar.high for bar in bars]
    lows = [bar.low for bar in bars]
    volumes = [bar.volume for bar in bars]

    if name == "momentum":
        return rate_of_change(closes, window)
    if name == "reversal":
        return _scale(rate_of_change(closes, window), -1.0)
    if name == "low_volatility":
        returns = [0.0]
        for i in range(1, len(closes)):
            returns.append(closes[i] / closes[i - 1] - 1.0 if closes[i - 1] else 0.0)
        return _scale(rolling_std(returns, window), -1.0)
    if name == "volume_ratio":
        vol_ma = sma(volumes, window)
        return [bar.volume / avg - 1.0 if avg is not None and avg > 0 else None for bar, avg in zip(bars, vol_ma)]
    if name == "ma_gap":
        avg = sma(closes, window)
        return [close / value - 1.0 if value is not None and value > 0 else None for close, value in zip(closes, avg)]
    if name == "rsi_low":
        values = rsi(closes, window)
        return [(50.0 - value) / 50.0 if value is not None else None for value in values]
    if name == "breakout_strength":
        highs_roll = rolling_high(highs, window)
        return [
            closes[i] / highs_roll[i - 1] - 1.0 if i > 0 and highs_roll[i - 1] is not None and highs_roll[i - 1] > 0 else None
            for i in range(len(closes))
        ]
    if name == "turnover_low":
        return [_low_is_good_score(bar.turnover, 5.0) for bar in bars]
    if name == "value_pe":
        return [_positive_value_score(bar.pe_ttm, 50.0) for bar in bars]
    if name == "value_pb":
        return [_positive_value_score(bar.pb_mrq, 10.0) for bar in bars]
    if name == "value_ps":
        return [_positive_value_score(bar.ps_ttm, 20.0) for bar in bars]
    if name == "cashflow_value":
        return [_positive_value_score(bar.pcf_ncf_ttm, 50.0) for bar in bars]
    if name == "index_hs300":
        return [_index_member_score(bar.is_hs300) for bar in bars]
    if name == "index_zz500":
        return [_index_member_score(bar.is_zz500) for bar in bars]
    if name == "index_zz1000":
        return [_index_member_score(bar.is_zz1000) for bar in bars]
    if name == "quality_roe":
        return [_higher_is_good_score(bar.roe_avg, 0.15) for bar in bars]
    if name == "profit_margin":
        return [_higher_is_good_score(bar.np_margin, 0.15) for bar in bars]
    if name == "gross_margin":
        return [_higher_is_good_score(bar.gp_margin, 0.30) for bar in bars]
    if name == "growth_yoy_ni":
        return [_higher_is_good_score(bar.yoy_ni, 0.30) for bar in bars]
    if name == "low_leverage":
        return [_low_is_good_score(bar.liability_to_asset, 0.60) for bar in bars]
    if name == "cashflow_quality":
        return [_higher_is_good_score(bar.cfo_to_np, 1.0) for bar in bars]
    if name == "asset_turnover":
        return [_higher_is_good_score(bar.asset_turn_ratio, 1.0) for bar in bars]
    if name == "range_contraction":
        highs_roll = rolling_high(highs, window)
        lows_roll = rolling_low(lows, window)
        return [
            -((high - low) / close) if high is not None and low is not None and close > 0 else None
            for high, low, close in zip(highs_roll, lows_roll, closes)
        ]
    if name == "amount_liquidity":
        amount_ma = _rolling_mean([bar.amount for bar in bars], window)
        return [_log_liquidity_score(value) for value in amount_ma]
    if name == "illiquidity_low":
        raw = []
        for i, bar in enumerate(bars):
            if bar.amount is None or bar.amount <= 0:
                raw.append(None)
                continue
            ret = abs(bar.pct_chg / 100.0) if bar.pct_chg is not None else abs(closes[i] / closes[i - 1] - 1.0) if i > 0 and closes[i - 1] else None
            raw.append(ret / bar.amount if ret is not None else None)
        return _scale(_rolling_mean(raw, window), -1.0)
    if name == "turnover_stability":
        turnover_values = [bar.turnover for bar in bars]
        return _scale(_rolling_std_optional(turnover_values, window), -1.0)
    if name == "turnover_cooling":
        turnover_values = [bar.turnover for bar in bars]
        return _scale(_rate_of_change_optional(turnover_values, window), -1.0)
    if name == "near_high":
        highs_roll = rolling_high(highs, window)
        return [close / high - 1.0 if high is not None and high > 0 else None for close, high in zip(closes, highs_roll)]
    if name == "drawdown_low":
        highs_roll = rolling_high(highs, window)
        return [close / high if high is not None and high > 0 else None for close, high in zip(closes, highs_roll)]
    if name == "downside_volatility_low":
        returns = _daily_returns(closes)
        downside = [min(value, 0.0) if value is not None else None for value in returns]
        return _scale(_rolling_std_optional(downside, window), -1.0)
    if name == "positive_skew":
        return _rolling_skew(_daily_returns(closes), window)
    if name == "roe_stability":
        return _scale(_rolling_std_optional([bar.roe_avg for bar in bars], window), -1.0)
    if name == "margin_stability":
        return _scale(_rolling_std_optional([bar.np_margin for bar in bars], window), -1.0)
    if name == "profitability_composite":
        scores = [
            [_higher_is_good_score(bar.roe_avg, 0.15), _higher_is_good_score(bar.np_margin, 0.15), _higher_is_good_score(bar.gp_margin, 0.30)]
            for bar in bars
        ]
        return [_mean_optional(values) for values in scores]
    if name == "quality_growth_combo":
        scores = [
            [_higher_is_good_score(bar.roe_avg, 0.15), _higher_is_good_score(bar.yoy_ni, 0.30), _higher_is_good_score(bar.cfo_to_np, 1.0)]
            for bar in bars
        ]
        return [_mean_optional(values) for values in scores]
    raise ValueError(f"Unknown factor name: {name}")


def _scale(values: List[Optional[float]], multiplier: float) -> List[Optional[float]]:
    return [value * multiplier if value is not None else None for value in values]


def _daily_returns(closes: List[float]) -> List[Optional[float]]:
    returns: List[Optional[float]] = [None]
    for i in range(1, len(closes)):
        returns.append(closes[i] / closes[i - 1] - 1.0 if closes[i - 1] else None)
    return returns


def _rolling_mean(values: List[Optional[float]], window: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for i in range(len(values)):
        if i + 1 < window:
            out.append(None)
            continue
        chunk = values[i + 1 - window:i + 1]
        if any(value is None for value in chunk):
            out.append(None)
        else:
            out.append(sum(float(value) for value in chunk) / window)
    return out


def _rolling_std_optional(values: List[Optional[float]], window: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for i in range(len(values)):
        if i + 1 < window:
            out.append(None)
            continue
        chunk = values[i + 1 - window:i + 1]
        if any(value is None for value in chunk):
            out.append(None)
            continue
        mean = sum(float(value) for value in chunk) / window
        variance = sum((float(value) - mean) ** 2 for value in chunk) / window
        out.append(math.sqrt(variance))
    return out


def _rate_of_change_optional(values: List[Optional[float]], window: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for i, value in enumerate(values):
        base = values[i - window] if i >= window else None
        if value is None or base is None or base == 0:
            out.append(None)
        else:
            out.append(float(value) / float(base) - 1.0)
    return out


def _rolling_skew(values: List[Optional[float]], window: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for i in range(len(values)):
        if i + 1 < window:
            out.append(None)
            continue
        chunk = values[i + 1 - window:i + 1]
        if any(value is None for value in chunk):
            out.append(None)
            continue
        mean = sum(float(value) for value in chunk) / window
        variance = sum((float(value) - mean) ** 2 for value in chunk) / window
        if variance <= 0:
            out.append(0.0)
            continue
        std = math.sqrt(variance)
        out.append(sum(((float(value) - mean) / std) ** 3 for value in chunk) / window)
    return out


def _mean_optional(values: List[Optional[float]]) -> Optional[float]:
    present = [value for value in values if value is not None]
    if not present:
        return None
    return sum(present) / len(present)


def _log_liquidity_score(value: Optional[float]) -> Optional[float]:
    if value is None or value <= 0:
        return None
    return _higher_is_good_score(math.log1p(value), math.log1p(1_000_000_000.0))


def _positive_value_score(value: Optional[float], scale: float) -> Optional[float]:
    if value is None or value <= 0:
        return None
    return _low_is_good_score(value, scale)


def _low_is_good_score(value: Optional[float], neutral: float) -> Optional[float]:
    if value is None or value < 0 or neutral <= 0:
        return None
    return 1.0 - min(value / neutral, 5.0)


def _higher_is_good_score(value: Optional[float], neutral: float) -> Optional[float]:
    if value is None or neutral <= 0:
        return None
    return max(min(value / neutral, 5.0), -5.0)


def _index_member_score(value: Optional[int]) -> Optional[float]:
    if value is None:
        return None
    return 1.0 if int(value) == 1 else 0.0


def _describe(kind: str, params: Dict[str, object]) -> str:
    if kind == "ma_cross":
        return f"趋势跟随：{params['fast']}日均线高于{params['slow']}日均线时持有，反之空仓。"
    if kind == "rsi_reversion":
        return f"均值回归：RSI({params['window']})低于{params['buy_below']}买入，高于{params['sell_above']}卖出。"
    if kind == "breakout":
        return f"突破策略：收盘价突破过去{params['window']}日高点买入，跌破过去{params['window']}日低点卖出。"
    if kind == "volume_momentum":
        return f"量价动量：{params['price_window']}日涨幅超过{params['min_price_roc']}且成交量高于{params['volume_window']}日均量时持有。"
    if kind == "factor_combo":
        parts = [
            f"{factor['weight']}*{factor['name']}({factor['window']})"
            for factor in params["factors"]
        ]
        return f"组合因子：按 {' + '.join(parts)} - min_score({params.get('min_score', 0)}) 计算分数，选择分数靠前股票。"
    return kind
