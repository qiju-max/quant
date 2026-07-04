#!/usr/bin/env python3
"""
从 Tushare 获取 adj_factor（复权因子）全历史。

Tushare 免费 token 限制：
  - adj_factor: ~1次/分钟，约5次/天
  - 设计为可重复运行的任务，每次最多抓取 max_calls 个日期

当前状态: data/features/adj_factor/ 下有 604 个文件，但每只股票只有 2-3 条记录。
需要补齐最近 5 年的每日复权因子。

用法：
  .venv/bin/python scripts/fetch_adj_factor_tushare.py [--max-calls 5]
"""

import json
import sys
import time
from pathlib import Path

PROJECT = Path("/Users/jorben/Documents/Quant")
sys.path.insert(0, str(PROJECT))

from quant_agent.data_sources import (
    fetch_feature_data,
    _load_date_checkpoint,
    _generate_trading_dates,
)


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Fetch Tushare adj_factor data")
    parser.add_argument("--max-calls", type=int, default=5,
                        help="每天最多 API 调用次数 (default: 5)")
    parser.add_argument("--start-date", default="20210621",
                        help="起始日期 YYYYMMDD")
    parser.add_argument("--end-date", default="20260618",
                        help="结束日期 YYYYMMDD")
    parser.add_argument("--sleep-seconds", type=float, default=65.0,
                        help="API 调用间隔秒数 (default: 65)")
    parser.add_argument("--force", action="store_true",
                        help="强制重新抓取")
    args = parser.parse_args()

    output_dir = PROJECT / "data" / "features" / "adj_factor"
    output_dir.mkdir(parents=True, exist_ok=True)

    # 检查已覆盖日期
    covered = _load_date_checkpoint(output_dir) if not args.force else set()
    all_dates = _generate_trading_dates(args.start_date, args.end_date)
    remaining = [d for d in all_dates if d not in covered]

    print(f"📊 adj_factor 状态")
    print(f"   日期范围: {args.start_date} → {args.end_date}")
    print(f"   交易日总数: {len(all_dates)}")
    print(f"   已覆盖: {len(covered)}")
    print(f"   待抓取: {len(remaining)}")
    print(f"   本次最多: {args.max_calls} 天")
    print(f"   预计完成: 还需约 {len(remaining) / args.max_calls:.0f} 天")
    print()

    if len(remaining) == 0:
        print("✅ 所有日期已覆盖，无需抓取")
        return

    t0 = time.time()

    result = fetch_feature_data(
        feature_name="adj_factor",
        output_dir=output_dir,
        start_date=args.start_date,
        end_date=args.end_date,
        sleep_seconds=args.sleep_seconds,
        force=args.force,
        max_dates=args.max_calls,
    )

    elapsed = time.time() - t0

    print(f"\n{'='*60}")
    print(f"✅ adj_factor 本次完成 ({elapsed:.0f}s)")
    print(f"   本次抓取: {result.get('dates_succeeded', 0)}/{result.get('dates_to_fetch', 0)} 天")
    print(f"   失败: {result.get('dates_failed', 0)} 天")
    print(f"   落库股票: {result.get('stocks_written', 0)} 只")

    covered_after = _load_date_checkpoint(output_dir)
    print(f"   累计覆盖: {len(covered_after)}/{len(all_dates)} 天")


if __name__ == "__main__":
    main()
