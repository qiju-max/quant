import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path


def main() -> None:
    out_dir = Path("data/daily")
    out_dir.mkdir(parents=True, exist_ok=True)
    symbols = ["000001", "000002", "600000", "600519", "300750"]
    start = date(2021, 1, 4)
    days = _trading_days(start, 680)
    rng = random.Random(42)

    for idx, symbol in enumerate(symbols):
        price = 12.0 + idx * 8.0
        rows = []
        for i, day in enumerate(days):
            drift = 0.00025 + idx * 0.00003
            cycle = math.sin(i / (24.0 + idx * 3.0)) * 0.006
            shock = rng.gauss(0.0, 0.018 + idx * 0.001)
            close = max(1.0, price * (1.0 + drift + cycle + shock))
            open_ = price * (1.0 + rng.gauss(0.0, 0.006))
            high = max(open_, close) * (1.0 + abs(rng.gauss(0.006, 0.004)))
            low = min(open_, close) * (1.0 - abs(rng.gauss(0.006, 0.004)))
            volume = 10_000_000 * (1.0 + abs(shock) * 18.0 + rng.random())
            rows.append([day.isoformat(), round(open_, 3), round(high, 3), round(low, 3), round(close, 3), int(volume)])
            price = close

        with (out_dir / f"{symbol}.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["date", "open", "high", "low", "close", "volume"])
            writer.writerows(rows)
    print(f"wrote sample daily data to {out_dir}")


def _trading_days(start: date, count: int):
    days = []
    current = start
    while len(days) < count:
        if current.weekday() < 5:
            days.append(current)
        current += timedelta(days=1)
    return days


if __name__ == "__main__":
    main()
