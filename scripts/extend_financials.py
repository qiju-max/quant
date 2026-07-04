#!/usr/bin/env python3
"""
扩展财务数据到 2021-2026 完整季度覆盖。

当前每只股票只有 2023-2025 的 3 条年报记录。
目标：补齐 2021Q1 到 2026Q1 的完整季度数据。

用法：
  cd /Users/jorben/Documents/Quant
  .venv/bin/python scripts/extend_financials.py [--force]
"""

import sys
import time
from pathlib import Path

PROJECT = Path("/Users/jorben/Documents/Quant")
sys.path.insert(0, str(PROJECT))

from quant_agent.data_sources import (
    fetch_baostock_financials,
)


def main():
    force = "--force" in sys.argv

    # 目标：2021Q1 到 2026Q1 = 5年+1季度
    years = list(range(2021, 2027))  # 2021, 2022, 2023, 2024, 2025, 2026
    quarters = [1, 2, 3, 4]

    output_dir = PROJECT / "data" / "features" / "financial"
    universe_path = PROJECT / "data" / "universe_core.csv"

    print(f"📊 扩展财务数据")
    print(f"   年份: {years}")
    print(f"   季度: {quarters}")
    print(f"   标的: {universe_path}")
    print(f"   强制: {force}")
    print()

    t0 = time.time()

    result = fetch_baostock_financials(
        output_dir=output_dir,
        years=years,
        quarters=quarters,
        universe_path=universe_path,
        sleep_seconds=0.02,
        force=force,
    )

    elapsed = time.time() - t0

    print(f"\n{'='*60}")
    print(f"✅ 财务数据扩展完成 ({elapsed:.0f}s)")
    print(f"   请求: {result['requested']}")
    print(f"   成功: {result['succeeded']}")
    print(f"   跳过: {result['skipped']}")
    print(f"   失败: {result['failed']}")
    print(f"   输出: {result['output_dir']}")
    print(f"   清单: {result['manifest_path']}")
    print(f"   失败记录: {result['failures_path']}")


if __name__ == "__main__":
    main()
