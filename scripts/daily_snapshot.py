#!/usr/bin/env python3
"""
每日自动抓取 daily_basic 和 adj_factor 最新交易日快照。

Tushare 免费 token 限制:
  - daily_basic: 5次/天, 1次/分钟
  - adj_factor:  5次/天, 1次/分钟

用法: 每天跑一次即可，会自动跳过已覆盖的日期。
"""
import subprocess, sys, time
from datetime import date, timedelta
from pathlib import Path

PROJECT = Path("/Users/jorben/Documents/Quant")
PYTHON = str(PROJECT / ".venv/bin/python")
CLI = ["-m", "quant_agent.cli"]

# 找最近交易日（排除周末）
today = date.today()
trade_date = today
while trade_date.weekday() >= 5:  # Sat=5, Sun=6
    trade_date -= timedelta(days=1)
# 再多留一天余量
trade_date -= timedelta(days=1)
while trade_date.weekday() >= 5:
    trade_date -= timedelta(days=1)

LATEST = trade_date.strftime("%Y%m%d")

def run(cmd, desc, pre_sleep=0):
    if pre_sleep > 0:
        print(f"\n等待 {pre_sleep}s ({desc} 限频冷却)...")
        time.sleep(pre_sleep)
    print(f"\n{'='*50}")
    print(f"  {desc}")
    print(f"{'='*50}")
    result = subprocess.run([PYTHON] + CLI + cmd, cwd=str(PROJECT),
                          capture_output=True, text=True, timeout=120)
    out = result.stdout[-800:] if len(result.stdout) > 800 else result.stdout
    print(out)
    if result.returncode != 0 and result.stderr:
        print(f"STDERR: {result.stderr[:200]}")
    return result.returncode == 0

print(f"📅 最近交易日: {LATEST}")

# 1. daily_basic — 1次/分钟限频，先等一下确保冷却
ok = run(["fetch-daily-basic", "--start-date", LATEST, "--end-date", LATEST,
          "--max-dates", "1", "--sleep-seconds", "5"],
         f"daily_basic 快照 ({LATEST})",
         pre_sleep=70)  # 确保 1 分钟冷却

# 2. adj_factor — 同样有限频
run(["fetch-adj-factor", "--start-date", LATEST, "--end-date", LATEST,
     "--max-dates", "1", "--sleep-seconds", "5"],
    f"adj_factor 快照 ({LATEST})",
    pre_sleep=70 if not ok else 5)

print(f"\n✅ 每日快照完成 ({LATEST})")
