from typing import List, Optional
import math


def sma(values: List[float], window: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    running = 0.0
    for i, value in enumerate(values):
        running += value
        if i >= window:
            running -= values[i - window]
        out.append(running / window if i >= window - 1 else None)
    return out


def rolling_high(values: List[float], window: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for i in range(len(values)):
        if i < window - 1:
            out.append(None)
        else:
            out.append(max(values[i - window + 1 : i + 1]))
    return out


def rolling_low(values: List[float], window: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for i in range(len(values)):
        if i < window - 1:
            out.append(None)
        else:
            out.append(min(values[i - window + 1 : i + 1]))
    return out


def rate_of_change(values: List[float], window: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for i, value in enumerate(values):
        if i < window or values[i - window] == 0:
            out.append(None)
        else:
            out.append(value / values[i - window] - 1.0)
    return out


def rolling_std(values: List[float], window: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    for i in range(len(values)):
        if i < window - 1:
            out.append(None)
            continue
        sample = values[i - window + 1 : i + 1]
        mean = sum(sample) / window
        variance = sum((value - mean) ** 2 for value in sample) / window
        out.append(math.sqrt(variance))
    return out


def rsi(values: List[float], window: int) -> List[Optional[float]]:
    out: List[Optional[float]] = [None]
    gains: List[float] = []
    losses: List[float] = []
    for i in range(1, len(values)):
        change = values[i] - values[i - 1]
        gains.append(max(change, 0.0))
        losses.append(abs(min(change, 0.0)))
        if i < window:
            out.append(None)
            continue
        recent_gains = gains[-window:]
        recent_losses = losses[-window:]
        avg_gain = sum(recent_gains) / window
        avg_loss = sum(recent_losses) / window
        if avg_loss == 0:
            out.append(100.0)
        else:
            rs = avg_gain / avg_loss
            out.append(100.0 - (100.0 / (1.0 + rs)))
    return out
